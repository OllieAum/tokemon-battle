"""전적 저장 - 사내 로그인 이메일을 고정 아이디로 쓰고, 끝난 대전을 한 줄씩 남긴다.

저장소
- playdb(PLAYDB_DATABASE_ID·PLAYDB_TOKEN 설정 시): 재배포해도 남는 MySQL. 정식 저장소.
- 그 외: store 의 Redis(로컬은 메모리). playdb 를 붙이기 전까지 쓰는 임시 저장소.

playdb 테이블 (테이블 생성 API 로 한 번 만든다. README 참고)
- players(id, uid UNIQUE, name, updated_at)            uid = 로그인 이메일, name = 트레이너 이름
- matches(id, created_at, p1, p2, winner, size, turns, reason)   winner 가 NULL 이면 무승부

승패·상대전적·순위는 matches 만 보고 계산한다. 따로 세는 숫자가 없어서 어긋날 일이 없다.
"""

from __future__ import annotations

import json
import threading
import time

from loguru import logger
from modules.config import get_settings

from . import store

KV_TTL = 10 * 365 * 24 * 3600
CACHE_SEC = 5.0


def _use_playdb() -> bool:
    s = get_settings()
    return bool(s.playdb_database_id and s.playdb_token)


# ----------------------------------------------------------------------------
# 저장소 두 가지
# ----------------------------------------------------------------------------
class PlaydbRecords:
    def _client(self):
        from modules.clients.playdb import create_playdb_client

        return create_playdb_client()

    def add_match(self, m: dict) -> None:
        with self._client() as pdb:
            pdb.insert_row("matches", m)

    def matches(self) -> list[dict]:
        out, last = [], 0
        with self._client() as pdb:
            while True:  # 한 번에 1,000행까지라 id 순서로 나눠 받는다
                res = pdb.query(
                    "SELECT id, p1, p2, winner, created_at FROM matches WHERE id > %s ORDER BY id LIMIT 1000", [last]
                )
                rows = res.records
                out.extend(rows)
                if not res.truncated or not rows:
                    return out
                last = rows[-1]["id"]

    def names(self) -> dict[str, str]:
        with self._client() as pdb:
            return {r["uid"]: r["name"] for r in pdb.query("SELECT uid, name FROM players LIMIT 1000").records}

    def set_name(self, uid: str, name: str) -> None:
        with self._client() as pdb:
            n = pdb.query("UPDATE players SET name = %s, updated_at = NOW() WHERE uid = %s", [name, uid])
            if not n.affected_rows:  # 바뀐 행이 없으면 (처음이거나 같은 이름) 있는지 보고 없으면 넣는다
                exists = pdb.query("SELECT id FROM players WHERE uid = %s", [uid]).records
                if not exists:
                    pdb.insert_row("players", {"uid": uid, "name": name})


class KVRecords:
    """playdb 를 붙이기 전 임시 저장소. 대전 기록 전체를 JSON 하나로 둔다."""

    M_KEY = store.PREFIX + "rec:matches"
    N_KEY = store.PREFIX + "rec:names"

    def _get(self, key, default):
        raw = store.backend().get(key)
        return json.loads(raw) if raw else default

    def add_match(self, m: dict) -> None:
        with store.backend().lock(store.PREFIX + "lock:rec"):
            rows = self._get(self.M_KEY, [])
            rows.append(dict(m, id=len(rows) + 1, created_at=time.strftime("%Y-%m-%d %H:%M:%S")))
            store.backend().set(self.M_KEY, json.dumps(rows, ensure_ascii=False).encode(), KV_TTL)

    def matches(self) -> list[dict]:
        return self._get(self.M_KEY, [])

    def names(self) -> dict[str, str]:
        return self._get(self.N_KEY, {})

    def set_name(self, uid: str, name: str) -> None:
        with store.backend().lock(store.PREFIX + "lock:rec"):
            names = self._get(self.N_KEY, {})
            names[uid] = name
            store.backend().set(self.N_KEY, json.dumps(names, ensure_ascii=False).encode(), KV_TTL)


def backend():
    return PlaydbRecords() if _use_playdb() else KVRecords()


def storage_name() -> str:
    return "playdb" if _use_playdb() else "임시(Redis)"


# ----------------------------------------------------------------------------
# 읽기 (짧게 캐시)
# ----------------------------------------------------------------------------
_cache: dict[str, tuple[float, object]] = {}
_cache_lock = threading.Lock()


def _cached(key, fn):
    now = time.time()
    with _cache_lock:
        hit = _cache.get(key)
        if hit and now - hit[0] < CACHE_SEC:
            return hit[1]
    val = fn()
    with _cache_lock:
        _cache[key] = (now, val)
    return val


def _invalidate():
    with _cache_lock:
        _cache.clear()


def all_matches() -> list[dict]:
    return _cached("matches", lambda: backend().matches())


def all_names() -> dict[str, str]:
    return _cached("names", lambda: backend().names())


def name_of(uid: str, fallback: str = "") -> str:
    return all_names().get(uid) or fallback or uid.split("@")[0]


# ----------------------------------------------------------------------------
# 쓰기
# ----------------------------------------------------------------------------
def set_name(uid: str, name: str) -> None:
    name = (name or "").strip()[:12]
    if not uid or not name or all_names().get(uid) == name:
        return
    backend().set_name(uid, name)
    _invalidate()


def record_match(p1: str, p2: str, winner: str | None, size: int, turns: int, reason: str) -> bool:
    """끝난 대전 한 판을 남긴다. 같은 계정끼리 한 대전은 남기지 않는다."""
    if not p1 or not p2 or p1 == p2:
        return False
    backend().add_match(
        {"p1": p1, "p2": p2, "winner": winner, "size": int(size), "turns": int(turns), "reason": reason[:12]}
    )
    _invalidate()
    logger.info("tokemon-battle: 전적 기록 {} vs {} -> {}", p1, p2, winner or "draw")
    return True


# ----------------------------------------------------------------------------
# 계산
# ----------------------------------------------------------------------------
def _wld(rows, uid):
    w = l = d = 0  # noqa: E741
    for m in rows:
        if m.get("winner") is None:
            d += 1
        elif m["winner"] == uid:
            w += 1
        else:
            l += 1  # noqa: E741
    return {"w": w, "l": l, "d": d}


def head_to_head(uid: str, other: str) -> dict:
    rows = [m for m in all_matches() if {m["p1"], m["p2"]} == {uid, other}]
    return _wld(rows, uid)


def profile(uid: str) -> dict:
    matches = all_matches()
    mine = [m for m in matches if uid in (m["p1"], m["p2"])]
    rivals: dict[str, list] = {}
    for m in mine:
        rivals.setdefault(m["p2"] if m["p1"] == uid else m["p1"], []).append(m)
    rival_list = [
        dict(name=name_of(o), games=len(rs), last=max(r["id"] for r in rs), **_wld(rs, uid)) for o, rs in rivals.items()
    ]
    rival_list.sort(key=lambda r: -r["last"])

    players: dict[str, list] = {}
    for m in matches:
        players.setdefault(m["p1"], []).append(m)
        players.setdefault(m["p2"], []).append(m)
    ranking = []
    for p, rs in players.items():
        s = _wld(rs, p)
        games = s["w"] + s["l"] + s["d"]
        ranking.append(dict(name=name_of(p), me=p == uid, games=games, rate=round(s["w"] * 100 / games), **s))
    ranking.sort(key=lambda r: (-r["w"], -r["rate"], r["l"]))
    for i, r in enumerate(ranking):
        r["rank"] = i + 1
    my_rank = next((r for r in ranking if r["me"]), None)
    top = [r for r in ranking[:10]]
    if my_rank and my_rank not in top:
        top.append(my_rank)
    for r in rival_list:
        r.pop("last", None)
    return {"record": _wld(mine, uid), "rivals": rival_list[:20], "ranking": top, "storage": storage_name()}
