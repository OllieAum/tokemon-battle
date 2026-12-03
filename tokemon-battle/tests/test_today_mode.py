"""오늘 잡은 포켓몬 모드: 오늘 잡은 포켓몬을 모두 공개하고, 3마리(둘 중 적은 쪽이 3마리보다 적으면 그 수)로 싸운다."""

from __future__ import annotations

import importlib
from types import ModuleType

import pytest
from fastapi.testclient import TestClient


def _mon(name):
    return {"name": name, "id": 25, "level": 50, "types": ["electric"], "moves": [{"slug": "tackle", "name": "x"}]}


@pytest.fixture()
def env(app_main: ModuleType, monkeypatch):
    pkg = app_main.__name__.rsplit(".", 1)[0]
    store = importlib.import_module(pkg + ".store")
    monkeypatch.setattr(store, "_backend", None)
    monkeypatch.setattr(app_main, "_uid", lambda req: req.headers.get("x-user", ""))
    importlib.import_module(pkg + ".records")._invalidate()
    return TestClient(app_main.app, raise_server_exceptions=True), store


def _room(c, mode, n_a, n_b):
    code = c.post("/api/create", json={"mode": mode}).json()["code"]
    ra = c.post(
        "/api/join",
        json={"code": code, "name": "에이", "team": [_mon("A%d" % i) for i in range(n_a)]},
        headers={"x-user": "a@x"},
    )
    if ra.status_code != 200:
        return code, ra, None
    rb = c.post(
        "/api/join",
        json={"code": code, "name": "비", "team": [_mon("B%d" % i) for i in range(n_b)]},
        headers={"x-user": "b@x"},
    )
    return code, ra, rb


def test_mode_shown_in_room_info_and_list(env):
    c, _ = env
    code = c.post("/api/create", json={"mode": "today"}).json()["code"]
    c.post("/api/join", json={"code": code, "name": "에이", "team": [_mon("A")]}, headers={"x-user": "a@x"})
    assert c.get("/api/room", params={"code": code}).json()["mode"] == "today"
    assert [r["mode"] for r in c.get("/api/rooms").json()["rooms"] if r["code"] == code] == ["today"]
    code2 = c.post("/api/create", json={"mode": "weird"}).json()["code"]
    assert c.get("/api/room", params={"code": code2}).json()["mode"] == ""


@pytest.mark.parametrize(("n_a", "n_b", "n"), [(5, 4, 3), (2, 7, 2), (1, 3, 1), (3, 3, 3)])
def test_battle_size_matches_smaller_side(env, n_a, n_b, n):
    c, store = env
    code, ra, rb = _room(c, "today", n_a, n_b)
    pa, pb = ra.json()["pid"], rb.json()["pid"]
    s = c.get("/api/state", params={"code": code, "pid": pb}).json()
    assert s["select"]["battleSize"] == n and s["select"]["mode"] == "today"
    assert len(s["select"]["players"][0]["roster"]) == n_a  # 상대가 오늘 잡은 포켓몬 모두 공개
    assert c.post("/api/choose", json={"code": code, "pid": pa, "picks": list(range(n + 1))}).status_code == 400
    assert c.post("/api/choose", json={"code": code, "pid": pa, "picks": list(range(n))}).status_code == 200
    assert c.post("/api/choose", json={"code": code, "pid": pb, "picks": list(range(n))[::-1]}).status_code == 200
    room = store.load(code)
    assert room.phase == "battle" and all(len(p["team"]) == n for p in room.players)


def test_today_limits(env):
    c, _ = env
    _, ra, _ = _room(c, "today", 13, 1)
    assert ra.status_code == 400
    _, ra, _ = _room(c, "today", 0, 1)
    assert ra.status_code == 400
    _, ra, _ = _room(c, "", 2, 3)  # 기본 방은 그대로 3~6마리
    assert ra.status_code == 400


def test_today_timeout_picks_same_count(env, monkeypatch):
    c, store = env
    code, ra, rb = _room(c, "today", 5, 2)
    with store.lock(code):
        room = store.load(code)
        room.deadline = 1
        room.tick()
        store.save(room)
    room = store.load(code)
    assert [len(p["team"]) for p in room.players] == [2, 2]
