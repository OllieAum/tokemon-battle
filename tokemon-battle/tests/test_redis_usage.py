"""공용 Redis 사용량: 같은 그림은 한 번만, 끝난 방은 짧게."""

from __future__ import annotations

import base64
import importlib
import json
import time
from types import ModuleType

import pytest
from fastapi.testclient import TestClient

PNG = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"x" * 200).decode()


def _mon(i):
    return {
        "name": "A%d" % i,
        "id": 25,
        "level": 50,
        "types": ["electric"],
        "moves": [{"slug": "tackle", "name": "몸통박치기"}],
        "frontData": PNG,
        "backData": PNG,
    }


@pytest.fixture()
def env(app_main: ModuleType, monkeypatch):
    pkg = app_main.__name__.rsplit(".", 1)[0]
    store = importlib.import_module(pkg + ".store")
    monkeypatch.setattr(store, "_backend", None)
    monkeypatch.setattr(app_main, "_uid", lambda req: req.headers.get("x-user", ""))
    importlib.import_module(pkg + ".records")._invalidate()
    return TestClient(app_main.app, raise_server_exceptions=True), store


def _sprite_keys(store):
    return [k for k in store.backend()._data if k.startswith(store.PREFIX + "sp:")]


def test_same_sprite_stored_once_across_rooms(env):
    c, store = env
    for _ in range(3):
        r = c.post("/api/training", json={"name": "a", "team": [_mon(i) for i in range(3)]}, headers={"x-user": "a@x"})
        assert r.status_code == 200, r.text
    assert len(_sprite_keys(store)) == 1
    key = _sprite_keys(store)[0].rsplit(":", 1)[1]
    assert c.get("/rs/" + key).status_code == 200


def test_ended_room_expires_soon(env):
    c, store = env
    code = c.post("/api/create", json={}).json()["code"]
    pa = c.post(
        "/api/join", json={"code": code, "name": "에이", "team": [_mon(i) for i in range(3)]}, headers={"x-user": "a@x"}
    )
    c.post(
        "/api/join", json={"code": code, "name": "비", "team": [_mon(i) for i in range(3)]}, headers={"x-user": "b@x"}
    )
    room = store.load(code)
    room.phase = "ended"
    store.save(room)
    exp = store.backend()._data[store.PREFIX + "room:" + code][0]
    assert exp - time.time() <= store.ENDED_TTL + 1
    assert pa.status_code == 200
    # 목록에서도 끝난 지 ENDED_TTL 이 지나면 정리
    b = store.backend()
    store.list_rooms()  # 처음 한 번 하는 예전 방 옮기기를 먼저 끝낸다
    meta = b.hgetall(store.INDEX_KEY)[code]
    m = json.loads(meta)
    m["ts"] -= store.ENDED_TTL + 5
    b.hset(store.INDEX_KEY, code, json.dumps(m).encode())
    assert all(x["code"] != code for x in store.list_rooms())
