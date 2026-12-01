"""선수 감정표현: 선수만, 정해진 10개 번호, 2초에 한 번, 상대·관전자에게 전달."""

from __future__ import annotations

import importlib
from types import ModuleType

import pytest
from fastapi.testclient import TestClient

A, B, W = {"x-user": "a@x"}, {"x-user": "b@x"}, {"x-user": "w@x"}


def _mon(i):
    return {
        "name": f"M{i}",
        "id": 25,
        "level": 50,
        "nature": "hardy",
        "ivs": {},
        "baseStats": {},
        "types": ["normal"],
        "moves": [{"slug": "tackle", "name": "몸통박치기"}],
    }


@pytest.fixture()
def env(app_main: ModuleType, monkeypatch):
    pkg = app_main.__name__.rsplit(".", 1)[0]
    store = importlib.import_module(pkg + ".store")
    monkeypatch.setattr(store, "_backend", None)
    monkeypatch.setattr(app_main, "_uid", lambda req: req.headers.get("x-user", ""))
    c = TestClient(app_main.app, raise_server_exceptions=True)
    code = c.post("/api/create", json={}, headers=A).json()["code"]
    pa = c.post(
        "/api/join", json={"code": code, "name": "에이", "team": [_mon(i) for i in range(3)]}, headers=A
    ).json()["pid"]
    pb = c.post("/api/join", json={"code": code, "name": "비", "team": [_mon(i) for i in range(3)]}, headers=B).json()[
        "pid"
    ]
    return c, code, pa, pb, store, app_main


def test_emote_reaches_opponent_and_spectators(env):
    c, code, pa, pb, _, main = env
    assert len(main.EMOTES) == 10 and main.EMOTES[0] == "👍" and main.EMOTES[1] == "👎"
    assert c.post("/api/emote", json={"code": code, "pid": pa, "e": 2}, headers=A).json()["ok"]
    s = c.get("/api/state", params={"code": code, "pid": pb, "em": 0}, headers=B).json()
    assert [(x["seat"], x["e"]) for x in s["emotes"]] == [(0, 2)]
    w = c.get("/api/watch", params={"code": code, "em": 0}, headers=W).json()
    assert [(x["seat"], x["e"]) for x in w["emotes"]] == [(0, 2)]
    v = s["v"]
    same = c.get("/api/state", params={"code": code, "pid": pb, "v": v, "em": 1}, headers=B).json()
    assert same.get("same") is True and "emotes" not in same


def test_only_players_valid_index_and_rate_limit(env):
    c, code, pa, pb, _, _ = env
    assert c.post("/api/emote", json={"code": code, "pid": "0" * 16, "e": 0}, headers=W).status_code == 400
    assert c.post("/api/emote", json={"code": code, "pid": pa, "e": 10}, headers=A).status_code == 400
    assert c.post("/api/emote", json={"code": code, "pid": pa, "e": "🤡"}, headers=A).status_code == 400
    assert c.post("/api/emote", json={"code": code, "pid": pa, "e": 0}, headers=A).status_code == 200
    assert c.post("/api/emote", json={"code": code, "pid": pa, "e": 1}, headers=A).status_code == 429
    assert c.post("/api/emote", json={"code": code, "pid": pb, "e": 1}, headers=B).status_code == 200  # 사람마다 따로


def test_old_emotes_not_replayed(env, monkeypatch):
    c, code, pa, pb, _, main = env
    c.post("/api/emote", json={"code": code, "pid": pa, "e": 0}, headers=A)
    real = main.time.time
    monkeypatch.setattr(main.time, "time", lambda: real() + 30)  # 30초 뒤에 새로 연 화면
    s = c.get("/api/watch", params={"code": code, "em": 0}, headers=W).json()
    assert "emotes" not in s
