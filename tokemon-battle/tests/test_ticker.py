"""전광판: 누가 누구를 이겼는지, 레이팅 변화, 기권, 연습·트레이닝 제외."""

from __future__ import annotations

import importlib
from types import ModuleType

import pytest
from fastapi.testclient import TestClient


def _mon(i):
    return {
        "name": f"M{i}",
        "id": 25,
        "level": 50,
        "nature": "hardy",
        "ivs": {},
        "baseStats": {},
        "types": ["normal"],
        "moves": [{"slug": "splash", "name": "튀어오르기"}],
    }


@pytest.fixture()
def env(app_main: ModuleType, monkeypatch):
    pkg = app_main.__name__.rsplit(".", 1)[0]
    monkeypatch.setattr(importlib.import_module(pkg + ".store"), "_backend", None)
    monkeypatch.setattr(app_main, "_uid", lambda req: req.headers.get("x-user", ""))
    importlib.import_module(pkg + ".records")._invalidate()
    return TestClient(app_main.app, raise_server_exceptions=True)


IDS = {"에이": "a@x", "비": "b@x", "씨": "c@x"}  # 헤더는 ASCII 만


def _forfeit(c, a, b, leaver):
    code = c.post("/api/create", json={}).json()["code"]
    pa = c.post(
        "/api/join", json={"code": code, "name": a, "team": [_mon(i) for i in range(3)]}, headers={"x-user": IDS[a]}
    ).json()["pid"]
    pb = c.post(
        "/api/join", json={"code": code, "name": b, "team": [_mon(i) for i in range(3)]}, headers={"x-user": IDS[b]}
    ).json()["pid"]
    pid, who = (pa, a) if leaver == a else (pb, b)
    c.post("/api/leave", json={"code": code, "pid": pid}, headers={"x-user": IDS[who]})


def test_ticker_shows_latest_first(env):
    c = env
    assert c.get("/api/ticker").json() == {"results": []}
    _forfeit(c, "에이", "비", leaver="비")  # 에이 승
    _forfeit(c, "씨", "에이", leaver="에이")  # 씨 승
    r = c.get("/api/ticker").json()["results"]
    assert [(x["winner"], x["loser"], x["forfeit"], x["draw"]) for x in r] == [
        ("씨", "에이", True, False),
        ("에이", "비", True, False),
    ]
    assert r[1]["delta"] == 16 and r[1]["rating"] == 1016  # 첫 판: 1000 대 1000
    assert r[0]["delta"] > 0


def test_practice_and_training_not_shown(env):
    c = env
    strong = [dict(_mon(i), moves=[{"slug": "tackle", "name": "몸통박치기"}]) for i in range(6)]
    r = c.post("/api/training", json={"name": "나", "team": strong}, headers={"x-user": "me@x"}).json()
    c.post("/api/leave", json={"code": r["code"], "pid": r["pid"]}, headers={"x-user": "me@x"})
    assert c.get("/api/ticker").json() == {"results": []}
