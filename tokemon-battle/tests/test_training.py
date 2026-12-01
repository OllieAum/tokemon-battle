"""트레이닝: 무작위 타입 야생 포켓몬, 이기면 나간 포켓몬이 노력값을 얻는다. 노력값은 모든 대전 능력치에 반영."""

from __future__ import annotations

import importlib
from types import ModuleType

import pytest
from fastapi.testclient import TestClient

U = {"x-user": "me@x"}


def _strong(i):
    return {
        "uid": f"dex-{i}",
        "name": f"용{i}",
        "id": 149,
        "level": 100,
        "nature": "hardy",
        "ivs": {k: 31 for k in ["hp", "atk", "def", "spa", "spd", "spe"]},
        "baseStats": {"hp": 200, "atk": 200, "def": 200, "spa": 200, "spd": 200, "spe": 200},
        "types": ["dragon"],
        "moves": [{"slug": "dragon-pulse", "name": "용의파동"}],
    }


@pytest.fixture()
def env(app_main: ModuleType, monkeypatch):
    pkg = app_main.__name__.rsplit(".", 1)[0]
    monkeypatch.setattr(importlib.import_module(pkg + ".store"), "_backend", None)
    monkeypatch.setattr(app_main, "_uid", lambda req: req.headers.get("x-user", ""))
    rec = importlib.import_module(pkg + ".records")
    rec._invalidate()
    return TestClient(app_main.app, raise_server_exceptions=True), rec, importlib.import_module(pkg + ".practice")


def _play(c, code, pid):
    for _ in range(300):
        s = c.get("/api/state", params={"code": code, "pid": pid}, headers=U).json()
        if s["phase"] == "ended":
            return s
        if s.get("need") == "move":
            c.post("/api/action", json={"code": code, "pid": pid, "kind": "move", "index": 0}, headers=U)
        elif s.get("need") == "switch":
            t = s["you"]["team"]
            i = next(j for j, m in enumerate(t) if m["hp"] > 0 and j != s["you"]["active"])
            c.post("/api/action", json={"code": code, "pid": pid, "kind": "switch", "index": i}, headers=U)
    raise AssertionError("대전이 끝나지 않았어요")


def test_cap(env):
    _, rec, _ = env
    assert rec.cap_evs({"atk": 250}, {"atk": 8}) == (
        {"hp": 0, "atk": 252, "def": 0, "spa": 0, "spd": 0, "spe": 0},
        {"atk": 2},
    )
    full = {"hp": 252, "atk": 252, "def": 4}
    new, applied = rec.cap_evs(full, {"spe": 12})
    assert sum(new.values()) == 510 and applied == {"spe": 2}


def test_training_room(env):
    c, _, practice = env
    r = c.post("/api/training", json={"name": "나", "team": [_strong(i) for i in range(6)]}, headers=U).json()
    s = c.get("/api/state", params={"code": r["code"], "pid": r["pid"]}, headers=U).json()
    assert s["phase"] == "select" and s["practice"]["kind"] == "training"
    t = s["practice"]["type"]
    wild = s["select"]["players"][1]
    assert wild["name"] == "야생 포켓몬" and wild["chosen"] is True and len(wild["roster"]) == 4
    assert all(t in m["types"] for m in wild["roster"]) and all(m["level"] == 50 for m in wild["roster"])
    rooms = c.get("/api/rooms").json()
    assert all(x["code"] != r["code"] for x in rooms["rooms"] + rooms["battles"])


def test_win_gives_evs_to_participants_only(env, monkeypatch):
    c, rec, practice = env
    # 예측 가능하게: 피카츄(스피드 2) 4마리
    pika = next(m for m in practice.SPECIES if m["name"] == "피카츄")
    monkeypatch.setattr(
        practice,
        "training_team",
        lambda rng=None: (
            "electric",
            [dict(m, level=50, ivs={}, nature="hardy", ability="", abilityName="") for m in [pika] * 4],
        ),
    )
    r = c.post("/api/training", json={"name": "나", "team": [_strong(i) for i in range(6)]}, headers=U).json()
    code, pid = r["code"], r["pid"]
    c.post("/api/choose", json={"code": code, "pid": pid, "picks": [0, 1, 2]}, headers=U)
    end = _play(c, code, pid)
    assert end["winner"] == "you"
    res = end["practice"]["evResult"]
    # 내 선발 한 마리만 싸웠다 (교체 없이 이김) -> 쓰러뜨린 3마리 × 스피드 2 × 4 = 24
    assert res == [
        {"name": "용0", "gained": {"spe": 24}, "evs": {"hp": 0, "atk": 0, "def": 0, "spa": 0, "spd": 0, "spe": 24}}
    ]
    assert c.get("/api/evs", headers=U).json()["evs"] == {
        "dex-0": {"hp": 0, "atk": 0, "def": 0, "spa": 0, "spd": 0, "spe": 24}
    }
    p = c.get("/api/profile", headers=U).json()
    assert p["record"] == {"w": 0, "l": 0, "d": 0} and p["rating"] == 1000  # 전적·레이팅 그대로


def test_evs_apply_in_pvp_and_client_values_ignored(env):
    c, rec, _ = env
    rec.add_evs("me@x", "dex-0", {"hp": 252})
    code = c.post("/api/create", json={}, headers=U).json()["code"]
    mine = [dict(_strong(i), level=50) for i in range(3)]
    mine[1]["evs"] = {"hp": 252}  # 화면에서 보낸 값은 무시
    pa = c.post("/api/join", json={"code": code, "name": "나", "team": mine}, headers=U).json()["pid"]
    pb = c.post("/api/join", json={"code": code, "name": "너", "team": mine}, headers={"x-user": "you@x"}).json()["pid"]
    for pid, h in ((pa, U), (pb, {"x-user": "you@x"})):
        c.post("/api/choose", json={"code": code, "pid": pid, "picks": [0, 1, 2]}, headers=h)
    me = c.get("/api/state", params={"code": code, "pid": pa}, headers=U).json()["you"]["team"]
    other = c.get("/api/state", params={"code": code, "pid": pb}, headers={"x-user": "you@x"}).json()["you"]["team"]
    # Lv.50, 종족값 200, 개체값 31: HP = (400+31+ev/4)*50//100 + 60
    assert me[0]["maxhp"] == (400 + 31 + 63) * 50 // 100 + 60  # 저장된 노력값 252 반영
    assert me[1]["maxhp"] == (400 + 31) * 50 // 100 + 60  # 보낸 값 무시
    assert other[0]["maxhp"] == (400 + 31) * 50 // 100 + 60  # 다른 사람은 내 노력값 없음
