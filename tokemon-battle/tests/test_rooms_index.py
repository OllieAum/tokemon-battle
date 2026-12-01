"""방 목록은 목록용 hash 하나만 읽는다 (공용 Redis 전체 SCAN 금지)."""

from __future__ import annotations

import importlib
import json
import time
from types import ModuleType

import pytest
from fastapi.testclient import TestClient


def _mon():
    return {
        "name": "A",
        "id": 25,
        "level": 50,
        "nature": "hardy",
        "ivs": {},
        "baseStats": {},
        "types": ["electric"],
        "moves": [{"slug": "tackle", "name": "몸통박치기"}],
    }


@pytest.fixture()
def env(app_main: ModuleType, monkeypatch):
    store = importlib.import_module(app_main.__name__.rsplit(".", 1)[0] + ".store")
    monkeypatch.setattr(store, "_backend", None)
    return TestClient(app_main.app, raise_server_exceptions=True), store


def test_list_does_not_scan(env, monkeypatch):
    c, store = env
    c.get("/api/rooms")  # 처음 한 번은 예전 방을 옮기려고 훑는다
    calls = []
    b = store.backend()
    orig = b.keys
    monkeypatch.setattr(b, "keys", lambda prefix: calls.append(prefix) or orig(prefix))
    code = c.post("/api/create", json={"size": 1}).json()["code"]
    c.post("/api/join", json={"code": code, "name": "세진", "team": [_mon()] * 3})
    rooms = c.get("/api/rooms").json()["rooms"]
    assert [r["code"] for r in rooms] == [code] and rooms[0]["host"] == "세진"
    assert calls == []  # 그 뒤로는 SCAN 없음


def test_closed_and_expired_rooms_leave_list(env):
    c, store = env
    code = c.post("/api/create", json={"size": 1}).json()["code"]
    pid = c.post("/api/join", json={"code": code, "name": "A", "team": [_mon()] * 3}).json()["pid"]
    c.post("/api/leave", json={"code": code, "pid": pid})
    assert c.get("/api/rooms").json()["rooms"] == []
    # 만료된 항목은 목록을 읽을 때 정리된다
    old = {"code": "OLDX", "phase": "waiting", "size": 1, "names": ["x"], "ts": time.time() - store.ROOM_TTL - 10}
    store.backend().hset(store.INDEX_KEY, "OLDX", json.dumps(old).encode())
    assert c.get("/api/rooms").json()["rooms"] == []
    assert "OLDX" not in store.backend().hgetall(store.INDEX_KEY)


def test_rooms_made_before_index_still_listed(env):
    """이 변경을 배포하기 전에 만든 방(예전 meta 키만 있음)도 첫 조회 때 목록에 들어온다."""
    c, store = env
    b = store.backend()
    meta = {"code": "PREV", "phase": "waiting", "size": 2, "names": ["예전"], "ts": time.time()}
    b.set(store._meta_key("PREV"), json.dumps(meta).encode(), 600)
    assert [r["code"] for r in c.get("/api/rooms").json()["rooms"]] == ["PREV"]
