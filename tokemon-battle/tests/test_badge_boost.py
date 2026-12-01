"""뱃지를 얻으면 그 체육관 타입 기술 위력이 1.1배."""

from __future__ import annotations

import importlib
from types import ModuleType

import pytest
from fastapi.testclient import TestClient

U = {"x-user": "me@x"}


def _mon(name, moves, types=("grass",)):
    return {
        "name": name,
        "id": 1,
        "level": 50,
        "nature": "hardy",
        "ivs": {},
        "baseStats": {"hp": 80, "atk": 80, "def": 80, "spa": 80, "spd": 80, "spe": 80},
        "types": list(types),
        "moves": [{"slug": m, "name": m} for m in moves],
    }


@pytest.fixture()
def env(app_main: ModuleType, monkeypatch):
    pkg = app_main.__name__.rsplit(".", 1)[0]
    monkeypatch.setattr(importlib.import_module(pkg + ".store"), "_backend", None)
    monkeypatch.setattr(app_main, "_uid", lambda req: req.headers.get("x-user", ""))
    rec = importlib.import_module(pkg + ".records")
    rec._invalidate()
    return TestClient(app_main.app, raise_server_exceptions=True), rec, importlib.import_module(pkg + ".engine")


def test_damage_is_boosted_only_for_badge_types(env, monkeypatch):
    _, _, engine = env
    monkeypatch.setattr(engine.random, "uniform", lambda a, b: 1.0)
    monkeypatch.setattr(engine.random, "random", lambda: 0.99)  # 급소 없음
    u = engine.build_mon(_mon("U", ["razor-leaf"]), lambda x: None)
    t = engine.build_mon(_mon("T", ["tackle"], ("normal",)), lambda x: None)
    d = engine.move_data("razor-leaf")
    plain, _ = engine.Room()._damage(u, t, d, 55, "grass", 1.0)
    u["boost"] = ["grass"]
    boosted, _ = engine.Room()._damage(u, t, d, 55, "grass", 1.0)
    other, _ = engine.Room()._damage(u, t, engine.move_data("tackle"), 40, "normal", 1.0)
    u["boost"] = []
    other_plain, _ = engine.Room()._damage(u, t, engine.move_data("tackle"), 40, "normal", 1.0)
    assert boosted == int(plain * 1.1) or abs(boosted - plain * 1.1) <= 1
    assert other == other_plain  # 다른 타입은 그대로


def test_boost_follows_stored_badges(env):
    c, rec, _ = env
    assert c.get("/api/gyms", headers=U).json()["boost"] == []
    rec.add_badge("me@x", 1)
    rec.add_badge("me@x", 5)
    g = c.get("/api/gyms", headers=U).json()
    assert g["boost"] == ["grass", "ground", "rock"] and g["boostRate"] == 1.1
    assert g["gyms"][4]["types"] == ["rock", "ground"]
    # 대전에 들어가면 내 기술 중 강해진 타입이 표시된다 (상대에게는 없음)
    code = c.post("/api/create", json={}, headers=U).json()["code"]
    team = [_mon("풀" + str(i), ["razor-leaf", "tackle"]) for i in range(3)]
    pa = c.post("/api/join", json={"code": code, "name": "나", "team": team}, headers=U).json()["pid"]
    pb = c.post("/api/join", json={"code": code, "name": "너", "team": team}, headers={"x-user": "you@x"}).json()["pid"]
    for pid, h in ((pa, U), (pb, {"x-user": "you@x"})):
        c.post("/api/choose", json={"code": code, "pid": pid, "picks": [0, 1, 2]}, headers=h)
    mine = c.get("/api/state", params={"code": code, "pid": pa}, headers=U).json()["you"]["team"][0]["moves"]
    theirs = c.get("/api/state", params={"code": code, "pid": pb}, headers={"x-user": "you@x"}).json()["you"]["team"][
        0
    ]["moves"]
    assert [m["boost"] for m in mine] == [True, False]
    assert [m["boost"] for m in theirs] == [False, False]


def test_client_cannot_claim_boost(env):
    """화면에서 boost 를 보내도 무시하고 서버가 저장된 뱃지로 정한다 (이 사용자는 뱃지 없음)."""
    c, _, _ = env
    you = {"x-user": "you@x"}
    code = c.post("/api/create", json={}, headers=U).json()["code"]
    team = [dict(_mon("풀" + str(i), ["razor-leaf"]), boost=["grass"]) for i in range(3)]
    join = {"code": code, "name": "나", "team": team, "boost": ["grass"]}
    pa = c.post("/api/join", json=join, headers=U).json()["pid"]
    pb = c.post("/api/join", json={"code": code, "name": "너", "team": team}, headers=you).json()["pid"]
    c.post("/api/choose", json={"code": code, "pid": pa, "picks": [0, 1, 2]}, headers=U)
    c.post("/api/choose", json={"code": code, "pid": pb, "picks": [0, 1, 2]}, headers=you)
    s = c.get("/api/state", params={"code": code, "pid": pa}, headers=U).json()
    assert s["phase"] == "battle"
    assert all(mv["boost"] is False for m in s["you"]["team"] for mv in m["moves"])
