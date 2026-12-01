"""방 저장소 - 운영은 Redis, 로컬(dataplay preview)은 프로세스 메모리.

운영 앱은 gunicorn 워커 여러 개 x Pod 여러 개로 뜬다. 같은 방 요청이 어느 프로세스로
가도 같은 상태를 보도록 방을 통째로 pickle 해서 Redis 에 넣고, 바꿀 때는 Redis 락을 건다.
스프라이트(이미지)는 방과 따로 저장해 상태 조회 때마다 큰 데이터를 옮기지 않는다.
"""

from __future__ import annotations

import contextlib
import json
import pickle
import threading
import time

from loguru import logger
from modules.config import get_settings

ROOM_TTL = 6 * 3600  # 마지막 변경 후 이만큼 지나면 방이 사라진다
PREFIX = "tbb:"


class MemoryBackend:
    def __init__(self):
        self._data: dict[str, tuple[float, bytes]] = {}
        self._locks: dict[str, threading.Lock] = {}
        self._guard = threading.Lock()

    def get(self, key):
        item = self._data.get(key)
        if not item or item[0] < time.time():
            return None
        return item[1]

    def set(self, key, value, ttl):
        self._data[key] = (time.time() + ttl, value)

    def delete(self, key):
        self._data.pop(key, None)

    def set_nx(self, key, value, ttl):
        with self._guard:
            if self.get(key) is not None:
                return False
            self.set(key, value, ttl)
            return True

    def keys(self, prefix):
        now = time.time()
        return [k for k, (exp, _) in list(self._data.items()) if k.startswith(prefix) and exp >= now]

    @contextlib.contextmanager
    def lock(self, name):
        with self._guard:
            lk = self._locks.setdefault(name, threading.Lock())
        with lk:
            yield


class RedisBackend:
    def __init__(self, url):
        import redis

        self.r = redis.Redis.from_url(url, socket_connect_timeout=2, socket_timeout=3)

    def get(self, key):
        return self.r.get(key)

    def set(self, key, value, ttl):
        self.r.set(key, value, ex=ttl)

    def delete(self, key):
        self.r.delete(key)

    def set_nx(self, key, value, ttl):
        return bool(self.r.set(key, value, ex=ttl, nx=True))

    def keys(self, prefix):
        return [k.decode() if isinstance(k, bytes) else k for k in self.r.scan_iter(match=prefix + "*", count=200)]

    @contextlib.contextmanager
    def lock(self, name):
        lk = self.r.lock(name, timeout=15, blocking_timeout=8)
        if not lk.acquire():
            raise ValueError("방이 바빠요. 잠시 후 다시 시도해 주세요.")
        try:
            yield
        finally:
            with contextlib.suppress(Exception):
                lk.release()


_backend = None


def backend():
    global _backend
    if _backend is None:
        url = get_settings().redis_url
        if url:
            _backend = RedisBackend(url)
            logger.info("tokemon-battle: Redis 저장소 사용")
        else:
            _backend = MemoryBackend()
            logger.info("tokemon-battle: 메모리 저장소 사용 (로컬)")
    return _backend


def _room_key(code):
    return PREFIX + "room:" + code


def _meta_key(code):
    return PREFIX + "meta:" + code


def _ver_key(code):
    return PREFIX + "v:" + code


def _sprite_key(key):
    return PREFIX + "sp:" + key


def load(code):
    raw = backend().get(_room_key(code))
    return pickle.loads(raw) if raw else None


def save(room):
    b = backend()
    for key, item in room.sprites.items():
        b.set(_sprite_key(key), pickle.dumps(item), ROOM_TTL)
    room.sprites = {}
    b.set(_room_key(room.code), pickle.dumps(room), ROOM_TTL)
    b.set(_ver_key(room.code), json.dumps({"v": room.v, "deadline": room.deadline}).encode(), ROOM_TTL)
    meta = {
        "code": room.code,
        "phase": room.phase,
        "size": room.size,
        "turn": room.turn,
        "names": [p["name"] for p in room.players],
        "ts": time.time(),
    }
    b.set(_meta_key(room.code), json.dumps(meta, ensure_ascii=False).encode(), ROOM_TTL)


def reserve(code):
    """새 방 코드를 차지한다. 이미 쓰는 코드면 False."""
    return backend().set_nx(_room_key(code), pickle.dumps(None), ROOM_TTL)


def delete(code):
    b = backend()
    b.delete(_room_key(code))
    b.delete(_meta_key(code))
    b.delete(_ver_key(code))
    b.delete(_watch_key(code))


def version(code):
    """방 전체를 꺼내지 않고 버전과 제한 시각만 본다 (0.7초마다 오는 조회를 가볍게)."""
    raw = backend().get(_ver_key(code))
    try:
        return json.loads(raw) if raw else None
    except Exception:
        return None


def _watch_key(code):
    return PREFIX + "w:" + code


WATCH_ALIVE = 15  # 이 시간 안에 신호를 보낸 관전자만 센다


def watch_ping(code, wid):
    """관전자가 몇 초마다 보내는 신호. 정확할 필요는 없어 락 없이 덮어쓴다."""
    b = backend()
    raw = b.get(_watch_key(code))
    now = time.time()
    try:
        seen = json.loads(raw) if raw else {}
    except Exception:
        seen = {}
    seen = {k: t for k, t in seen.items() if now - t < WATCH_ALIVE}
    seen[wid] = now
    b.set(_watch_key(code), json.dumps(seen).encode(), ROOM_TTL)


def watchers(code):
    raw = backend().get(_watch_key(code))
    if not raw:
        return 0
    try:
        now = time.time()
        return sum(1 for t in json.loads(raw).values() if now - t < WATCH_ALIVE)
    except Exception:
        return 0


def sprite(key):
    raw = backend().get(_sprite_key(key))
    return pickle.loads(raw) if raw else None


def lock(code):
    return backend().lock(PREFIX + "lock:" + code)


def list_rooms():
    b = backend()
    out = []
    for k in b.keys(PREFIX + "meta:"):
        raw = b.get(k)
        if raw:
            with contextlib.suppress(Exception):
                out.append(json.loads(raw))
    out.sort(key=lambda m: -m.get("ts", 0))
    return out
