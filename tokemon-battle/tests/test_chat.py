"""관전 채팅: 관전자만 쓰고, 선수·관전자 모두 받는다."""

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
    monkeypatch.setattr(app_main, "_login_name", lambda req: req.headers.get("x-user", "").split("@")[0])
    importlib.import_module(pkg + ".records")._invalidate()
    c = TestClient(app_main.app, raise_server_exceptions=True)
    code = c.post("/api/create", json={}, headers=A).json()["code"]
    pa = c.post(
        "/api/join", json={"code": code, "name": "에이", "team": [_mon(i) for i in range(3)]}, headers=A
    ).json()["pid"]
    pb = c.post("/api/join", json={"code": code, "name": "비", "team": [_mon(i) for i in range(3)]}, headers=B).json()[
        "pid"
    ]
    return c, code, pa, pb, store


def test_spectator_chat_reaches_everyone(env, monkeypatch):
    c, code, pa, pb, store = env
    r = c.post("/api/chat", json={"code": code, "text": "  화이팅\x07!  "}, headers=W)
    assert r.status_code == 200 and r.json()["i"] == 1
    w = c.get("/api/watch", params={"code": code, "c": 0}, headers=W).json()
    assert [(m["name"], m["text"]) for m in w["chat"]] == [("w", "화이팅 !")]
    v = w["v"]
    monkeypatch.setattr(store, "rate_ok", lambda *a: True)  # 연타 제한은 따로 확인
    c.post("/api/chat", json={"code": code, "text": "둘째"}, headers=W)
    # 바뀐 게 없는 응답(same)에도 새 채팅이 붙는다
    w2 = c.get("/api/watch", params={"code": code, "v": v, "c": 1}, headers=W).json()
    assert w2.get("same") is True and [m["text"] for m in w2["chat"]] == ["둘째"]
    p = c.get("/api/state", params={"code": code, "pid": pa, "c": 0}, headers=A).json()
    assert [m["text"] for m in p["chat"]] == ["화이팅 !", "둘째"]
    assert "chat" not in c.get("/api/state", params={"code": code, "pid": pa, "c": 2}, headers=A).json()


def test_players_cannot_chat_and_limits(env):
    c, code, pa, pb, _ = env
    r = c.post("/api/chat", json={"code": code, "text": "몰래 훈수"}, headers=A)
    assert r.status_code == 400 and "선수" in r.json()["error"]
    assert c.post("/api/chat", json={"code": code, "text": "   "}, headers=W).status_code == 400
    assert c.post("/api/chat", json={"code": code, "text": "가" * 300}, headers=W).status_code == 200
    assert c.post("/api/chat", json={"code": code, "text": "연타"}, headers=W).status_code == 429
    w = c.get("/api/watch", params={"code": code, "c": 0}, headers=W).json()
    assert len(w["chat"]) == 1 and len(w["chat"][0]["text"]) == 120


def test_chat_closes_with_room(env):
    c, code, pa, pb, store = env
    c.post("/api/chat", json={"code": code, "text": "안녕"}, headers=W)
    c.post("/api/leave", json={"code": code, "pid": pa}, headers=A)
    assert store.feed_since(code, "chat", 0) == []
    assert c.post("/api/chat", json={"code": code, "text": "있어요?"}, headers={"x-user": "z@x"}).status_code == 404
