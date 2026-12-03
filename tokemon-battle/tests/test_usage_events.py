"""사용량 기록: 하루 한 번 방문, 대전 시작(일반·체육관·트레이닝)."""

from __future__ import annotations

import importlib
from types import ModuleType

import pytest
from fastapi.testclient import TestClient


def _mon(i):
    return {"name": "A%d" % i, "id": 25, "level": 50, "types": ["electric"], "moves": [{"slug": "tackle", "name": "x"}]}


@pytest.fixture()
def env(app_main: ModuleType, monkeypatch):
    pkg = app_main.__name__.rsplit(".", 1)[0]
    store = importlib.import_module(pkg + ".store")
    rec = importlib.import_module(pkg + ".records")
    monkeypatch.setattr(store, "_backend", None)
    monkeypatch.setattr(app_main, "_uid", lambda req: req.headers.get("x-user", ""))
    rec._invalidate()
    rows = []
    monkeypatch.setattr(rec.KVRecords, "add_event", lambda self, row: rows.append(row))
    return TestClient(app_main.app, raise_server_exceptions=True), rows


def test_visit_once_per_day(env):
    c, rows = env
    for _ in range(3):
        c.get("/api/me", headers={"x-user": "a@x"})
    c.get("/api/me", headers={"x-user": "b@x"})
    assert [(r["uid"], r["kind"]) for r in rows] == [("a@x", "visit"), ("b@x", "visit")]
    assert len(rows[0]["created_at"]) == 19


def test_battle_starts(env):
    c, rows = env
    code = c.post("/api/create", json={}).json()["code"]
    team = [_mon(i) for i in range(3)]
    c.post("/api/join", json={"code": code, "name": "a", "team": team}, headers={"x-user": "a@x"})
    assert not [r for r in rows if r["kind"] == "pvp"]  # 한 명만 들어오면 아직
    c.post("/api/join", json={"code": code, "name": "b", "team": team}, headers={"x-user": "b@x"})
    c.post("/api/training", json={"name": "a", "team": team}, headers={"x-user": "a@x"})
    c.post("/api/practice", json={"gym": 1, "name": "a", "team": team}, headers={"x-user": "a@x"})
    got = sorted((r["uid"], r["kind"]) for r in rows if r["kind"] != "visit")
    assert got == [("a@x", "gym"), ("a@x", "pvp"), ("a@x", "training"), ("b@x", "pvp")]
    assert all(r["ref"] for r in rows if r["kind"] != "visit")


def test_logging_failure_is_ignored(env, monkeypatch, app_main):
    c, _ = env
    rec = importlib.import_module(app_main.__name__.rsplit(".", 1)[0] + ".records")

    def boom(self, row):
        raise RuntimeError("playdb down")

    monkeypatch.setattr(rec.KVRecords, "add_event", boom)
    assert c.get("/api/me", headers={"x-user": "z@x"}).status_code == 200
