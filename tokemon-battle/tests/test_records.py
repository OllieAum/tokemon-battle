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
    pa = c.post(
        "/api/join", json={"code": code, "name": "에이", "team": [_mon("A", list(a_moves))] * 3}, headers=_as(a)
    )
    pb = c.post("/api/join", json={"code": code, "name": "비", "team": [_mon("B", list(b_moves))] * 3}, headers=_as(b))
    pa, pb = pa.json()["pid"], pb.json()["pid"]
    for pid, u in ((pa, a), (pb, b)):  # 팀 공개 후 3마리 고르기
        c.post("/api/choose", json={"code": code, "pid": pid, "picks": [0, 1, 2]}, headers=_as(u))
    return code, pa, pb


def _play_out(c, code, pids, users):
    for _ in range(200):
        st = c.get("/api/state", params={"code": code, "pid": pids[0]}, headers=_as(users[0])).json()
        if st["phase"] == "ended":
            return st
        for pid, u in zip(pids, users, strict=True):
            s = c.get("/api/state", params={"code": code, "pid": pid}, headers=_as(u)).json()
            if s.get("need") == "move":
                c.post("/api/action", json={"code": code, "pid": pid, "kind": "move", "index": 0}, headers=_as(u))
            elif s.get("need") == "switch":  # 기절하면 남은 포켓몬으로 교체
                t = s["you"]["team"]
                i = next(j for j, m in enumerate(t) if m["hp"] > 0 and j != s["you"]["active"])
                c.post("/api/action", json={"code": code, "pid": pid, "kind": "switch", "index": i}, headers=_as(u))
    raise AssertionError("대전이 끝나지 않았어요")


def test_finished_match_is_recorded(client):
    c = client
    code, pa, pb = _start(c)
    h = c.get("/api/h2h", params={"code": code, "pid": pa}, headers=_as("a@x.net")).json()
    assert (h["ok"], h["name"], h["w"], h["l"], h["d"]) == (True, "비", 0, 0, 0)
    st = _play_out(c, code, (pa, pb), ("a@x.net", "b@x.net"))
    h = c.get("/api/h2h", params={"code": code, "pid": pa}, headers=_as("a@x.net")).json()
    expect = {"you": 16, "opp": -16, "draw": 0}[st["winner"]]
    assert h["last"]["delta"] == expect and h["last"]["rating"] == 1000 + expect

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


def test_elo_math(app_main: ModuleType):
    rec = importlib.import_module(app_main.__name__.rsplit(".", 1)[0] + ".records")
    assert rec.elo_delta(1000, 1000, 1.0) == 16  # 같은 점수끼리 이기면 +16
    assert rec.elo_delta(1000, 1000, 0.5) == 0
    assert rec.elo_delta(1200, 1000, 1.0) == 8  # 강한 쪽이 이기면 조금
    assert rec.elo_delta(1000, 1200, 1.0) == 24  # 약한 쪽이 이기면 많이


def test_rating_moves_after_match(client):
    c = client
    code, pa, pb = _start(c, a_moves=("splash",), b_moves=("splash",))
    h = c.get("/api/h2h", params={"code": code, "pid": pa}, headers=_as("a@x.net")).json()
    assert (h["rating"], h["opp_rating"], h["if"]) == (1000, 1000, {"w": 16, "d": 0, "l": -16})
    assert "last" not in h
    c.post("/api/leave", json={"code": code, "pid": pa}, headers=_as("a@x.net"))  # a 기권패

    a = c.get("/api/profile", headers=_as("a@x.net")).json()
    b = c.get("/api/profile", headers=_as("b@x.net")).json()
    assert (a["rating"], b["rating"]) == (984, 1016)
    assert (a["rank"], b["rank"], a["players"]) == (2, 1, 2)
    assert [r["rating"] for r in a["ranking"]] == [1016, 984]

    # 다음 판: 점수 차이가 있으니 a 가 이기면 16 보다 많이 오른다
    code, pa, pb = _start(c, a_moves=("splash",), b_moves=("splash",))
    h = c.get("/api/h2h", params={"code": code, "pid": pa}, headers=_as("a@x.net")).json()
    assert h["if"]["w"] == 17 and h["last"]["delta"] == -16 and h["last"]["rating"] == 984
    c.post("/api/leave", json={"code": code, "pid": pb}, headers=_as("b@x.net"))  # b 기권패
    h = c.get("/api/profile", headers=_as("a@x.net")).json()
    assert h["rating"] == 1001


def test_new_player_starts_at_1000(client):
    p = client.get("/api/profile", headers=_as("new@x.net")).json()
    assert p["rating"] == 1000 and p["rank"] is None
