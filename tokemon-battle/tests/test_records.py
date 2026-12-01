"""전적: 고정 아이디(로그인 이메일)로 승패·상대전적·순위가 남는지."""

from __future__ import annotations

import importlib
from types import ModuleType

import pytest
from fastapi.testclient import TestClient


def _mon(name, moves):
    return {
        "name": name,
        "id": 25,
        "level": 50,
        "nature": "hardy",
        "ivs": {k: 31 for k in ["hp", "atk", "def", "spa", "spd", "spe"]},
        "baseStats": {"hp": 35, "atk": 55, "def": 40, "spa": 50, "spd": 50, "spe": 90},
        "types": ["electric"],
        "moves": [{"slug": m, "name": m} for m in moves],
    }


@pytest.fixture()
def client(app_main: ModuleType, monkeypatch):
    pkg = app_main.__name__.rsplit(".", 1)[0]
    store = importlib.import_module(pkg + ".store")
    monkeypatch.setattr(store, "_backend", None)  # 테스트마다 빈 저장소
    importlib.import_module(pkg + ".records")._invalidate()
    # 로컬 테스트에는 로그인이 없으니 헤더로 사람을 바꾼다
    monkeypatch.setattr(app_main, "_uid", lambda req: req.headers.get("x-user", ""))
    monkeypatch.setattr(app_main, "_login_name", lambda req: req.headers.get("x-user", "").split("@")[0])
    return TestClient(app_main.app, raise_server_exceptions=True)


def _as(uid):
    return {"x-user": uid}


def _start(c, a="a@x.net", b="b@x.net", a_moves=("thunderbolt",), b_moves=("tackle",)):
    code = c.post("/api/create", json={"size": 1}, headers=_as(a)).json()["code"]
    pa = c.post("/api/join", json={"code": code, "name": "에이", "team": [_mon("A", list(a_moves))]}, headers=_as(a))
    pb = c.post("/api/join", json={"code": code, "name": "비", "team": [_mon("B", list(b_moves))]}, headers=_as(b))
    return code, pa.json()["pid"], pb.json()["pid"]


def _play_out(c, code, pids, users):
    for _ in range(80):
        st = c.get("/api/state", params={"code": code, "pid": pids[0]}, headers=_as(users[0])).json()
        if st["phase"] == "ended":
            return st
        for pid, u in zip(pids, users, strict=True):
            s = c.get("/api/state", params={"code": code, "pid": pid}, headers=_as(u)).json()
            if s.get("need") == "move":
                c.post("/api/action", json={"code": code, "pid": pid, "kind": "move", "index": 0}, headers=_as(u))
    raise AssertionError("대전이 끝나지 않았어요")


def test_finished_match_is_recorded(client):
    c = client
    code, pa, pb = _start(c)
    assert c.get("/api/h2h", params={"code": code, "pid": pa}, headers=_as("a@x.net")).json() == {
        "ok": True,
        "name": "비",
        "w": 0,
        "l": 0,
        "d": 0,
    }
    st = _play_out(c, code, (pa, pb), ("a@x.net", "b@x.net"))

    a = c.get("/api/profile", headers=_as("a@x.net")).json()
    b = c.get("/api/profile", headers=_as("b@x.net")).json()
    assert a["record"]["w"] + a["record"]["l"] + a["record"]["d"] == 1
    if st["winner"] == "you":
        assert a["record"]["w"] == 1 and b["record"]["l"] == 1
    assert a["rivals"][0]["name"] == "비" and b["rivals"][0]["name"] == "에이"
    assert [r["name"] for r in a["ranking"]].count("에이") == 1

    # 끝난 방을 몇 번 더 조회해도 한 번만 기록된다
    for _ in range(3):
        c.get("/api/state", params={"code": code, "pid": pa}, headers=_as("a@x.net"))
    c.post("/api/leave", json={"code": code, "pid": pa}, headers=_as("a@x.net"))
    a = c.get("/api/profile", headers=_as("a@x.net")).json()
    assert sum(a["record"].values()) == 1


def test_leaving_mid_battle_is_forfeit(client):
    c = client
    code, pa, pb = _start(c, a_moves=("splash",), b_moves=("splash",))
    c.post("/api/leave", json={"code": code, "pid": pa}, headers=_as("a@x.net"))
    assert c.get("/api/profile", headers=_as("a@x.net")).json()["record"] == {"w": 0, "l": 1, "d": 0}
    assert c.get("/api/profile", headers=_as("b@x.net")).json()["record"] == {"w": 1, "l": 0, "d": 0}

    # 두 번째 판도 같은 상대면 상대전적에 쌓인다
    code, pa, pb = _start(c, a_moves=("splash",), b_moves=("splash",))
    h = c.get("/api/h2h", params={"code": code, "pid": pb}, headers=_as("b@x.net")).json()
    assert (h["w"], h["l"]) == (1, 0)


def test_same_account_not_recorded(client):
    c = client
    code, pa, pb = _start(c, a="same@x.net", b="same@x.net")
    assert c.get("/api/h2h", params={"code": code, "pid": pa}, headers=_as("same@x.net")).json()["same"] is True
    c.post("/api/leave", json={"code": code, "pid": pa}, headers=_as("same@x.net"))
    assert sum(c.get("/api/profile", headers=_as("same@x.net")).json()["record"].values()) == 0


def test_h2h_needs_own_seat(client):
    c = client
    code, pa, _ = _start(c)
    # 다른 사람이 남의 pid 로 물어보면 알려 주지 않는다
    assert c.get("/api/h2h", params={"code": code, "pid": pa}, headers=_as("z@x.net")).json()["ok"] is False


def test_name_is_kept(client):
    c = client
    _start(c)
    assert c.get("/api/me", headers=_as("a@x.net")).json()["trainer"] == "에이"
