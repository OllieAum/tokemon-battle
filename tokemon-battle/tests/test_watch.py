"""관전: 공개 정보만, 관전 인원, 목록, 방이 닫히면 끝."""

from __future__ import annotations

import importlib
from types import ModuleType

import pytest
from fastapi.testclient import TestClient

W1, W2 = "0123456789abcdef", "fedcba9876543210"


def _mon(name):
    return {
        "name": name,
        "id": 25,
        "level": 50,
        "nature": "hardy",
        "ivs": {k: 31 for k in ["hp", "atk", "def", "spa", "spd", "spe"]},
        "baseStats": {"hp": 35, "atk": 55, "def": 40, "spa": 50, "spd": 50, "spe": 90},
        "types": ["electric"],
        "moves": [{"slug": "tackle", "name": "몸통박치기"}],
    }


@pytest.fixture()
def c(app_main: ModuleType, monkeypatch):
    store = importlib.import_module(app_main.__name__.rsplit(".", 1)[0] + ".store")
    monkeypatch.setattr(store, "_backend", None)
    return TestClient(app_main.app, raise_server_exceptions=True)


def _battle(c):
    code = c.post("/api/create", json={"size": 1}).json()["code"]
    pa = c.post("/api/join", json={"code": code, "name": "에이", "team": [_mon("A")] * 3}).json()["pid"]
    pb = c.post("/api/join", json={"code": code, "name": "비", "team": [_mon("B")] * 3}).json()["pid"]
    for pid in (pa, pb):
        c.post("/api/choose", json={"code": code, "pid": pid, "picks": [0, 1, 2]})
    return code, pa, pb


def test_spectator_sees_only_public_info(c):
    code, pa, pb = _battle(c)
    w = c.get("/api/watch", params={"code": code, "w": W1}).json()
    assert w["phase"] == "battle" and w["need"] == "watch" and w["names"] == ["에이", "비"]
    assert "you" not in w and "opp" not in w  # 기술·PP·교체 대기 포켓몬 없음
    for m in w["snap"]:
        assert "hp" not in m and "max" not in m and "pct" in m  # 체력은 % 만
    for e in w["log"]:
        for m in e["snap"] or []:
            assert "hp" not in m
    # 선수 화면은 그대로 자기 체력 숫자를 본다
    p = c.get("/api/state", params={"code": code, "pid": pa}).json()
    assert "hp" in p["snap"][0] and p["you"]["team"]


def test_watchers_count_and_list(c):
    code, pa, pb = _battle(c)
    assert any(b["code"] == code and b["names"] == ["에이", "비"] for b in c.get("/api/rooms").json()["battles"])
    c.get("/api/watch", params={"code": code, "w": W1})
    c.get("/api/watch", params={"code": code, "w": W1})  # 같은 사람은 한 번만
    c.get("/api/watch", params={"code": code, "w": W2})
    assert c.get("/api/state", params={"code": code, "pid": pa}).json()["watchers"] == 2
    v = c.get("/api/state", params={"code": code, "pid": pa}).json()["v"]
    assert c.get("/api/state", params={"code": code, "pid": pa, "v": v}).json()["watchers"] == 2  # 바뀐 게 없어도


def test_spectator_follows_battle_and_room_close(c):
    code, pa, pb = _battle(c)
    w = c.get("/api/watch", params={"code": code}).json()
    for pid in (pa, pb):
        c.post("/api/action", json={"code": code, "pid": pid, "kind": "move", "index": 0})
    w2 = c.get("/api/watch", params={"code": code, "v": w["v"], "l": w["log"][-1]["i"]}).json()
    assert w2["v"] > w["v"] and any("몸통박치기" in e["t"] for e in w2["log"])
    c.post("/api/leave", json={"code": code, "pid": pa})  # 대전 중 나가기 = 기권
    assert c.get("/api/watch", params={"code": code}).json() == {"gone": True}


def test_watch_rejects_bad_code(c):
    assert c.get("/api/watch", params={"code": "zz"}).status_code == 400
    assert c.get("/api/watch", params={"code": "ZZZZ"}).json() == {"gone": True}


def test_spectator_does_not_advance_timeouts(c, app_main: ModuleType):
    """선수가 자리를 비웠을 때 관전자의 조회만으로 대전이 자동 진행되면 안 된다."""
    store = importlib.import_module(app_main.__name__.rsplit(".", 1)[0] + ".store")
    code, pa, pb = _battle(c)
    with store.lock(code):
        room = store.load(code)
        room.deadline = 1.0  # 제한 시간이 이미 지난 상태
        store.save(room)
    before = store.load(code).v
    for _ in range(3):
        w = c.get("/api/watch", params={"code": code}).json()
    assert store.load(code).v == before  # 관전자는 아무것도 바꾸지 않는다
    assert not any("시간 초과" in e["t"] for e in w["log"])
    # 선수가 돌아와 조회하면 그때 자동 선택이 일어난다
    p = c.get("/api/state", params={"code": code, "pid": pa}).json()
    assert any("시간 초과" in e["t"] for e in p["log"])
