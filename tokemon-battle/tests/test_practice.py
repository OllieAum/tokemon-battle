"""연습 모드: 오리지널 관장 AI 와 Lv.50 대전, 이기면 뱃지 (전적·레이팅에는 안 남음)."""

from __future__ import annotations

import importlib
from types import ModuleType

import pytest
from fastapi.testclient import TestClient

U = {"x-user": "me@x"}


def _strong(name, level=100):
    return {
        "name": name,
        "id": 25,
        "level": level,
        "nature": "modest",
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
    importlib.import_module(pkg + ".records")._invalidate()
    return TestClient(app_main.app, raise_server_exceptions=True)


def _play(c, code, pid):
    for _ in range(200):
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


def test_gyms_and_lock(env):
    c = env
    g = c.get("/api/gyms", headers=U).json()
    assert len(g["gyms"]) == 8 and g["level"] == 50
    assert g["gyms"][0]["unlocked"] and not g["gyms"][1]["unlocked"]
    r = c.post("/api/practice", json={"gym": 2, "team": [_strong(f"용{i}") for i in range(6)]}, headers=U)
    assert r.status_code == 400 and "앞 체육관" in r.json()["error"]


def test_win_gives_badge_not_rating(env):
    c = env
    r = c.post(
        "/api/practice", json={"gym": 1, "name": "나", "team": [_strong(f"용{i}") for i in range(6)]}, headers=U
    ).json()
    code, pid = r["code"], r["pid"]
    s = c.get("/api/state", params={"code": code, "pid": pid}, headers=U).json()
    assert s["phase"] == "select" and s["need"] == "pick" and s["left"] is None  # 제한 시간 없음
    me, bot = s["select"]["players"]
    assert bot["chosen"] is True and bot["name"] == "솔잎"  # 관장은 바로 골랐다
    assert all(m["level"] == 50 for m in me["roster"])  # 내 포켓몬도 Lv.50
    assert s["practice"]["badge"] == "새싹 배지"
    # 연습 방은 공개 목록에 안 나온다
    rooms = c.get("/api/rooms", headers=U).json()
    assert all(x["code"] != code for x in rooms["rooms"] + rooms["battles"])
    c.post("/api/choose", json={"code": code, "pid": pid, "picks": [0, 1, 2]}, headers=U)
    end = _play(c, code, pid)
    assert end["winner"] == "you" and end["practice"]["won"] is True
    assert any(
        "솔잎:" in e["t"]
        for e in c.get("/api/state", params={"code": code, "pid": pid, "l": -1}, headers=U).json()["log"]
    )
    g = c.get("/api/gyms", headers=U).json()["gyms"]
    assert g[0]["earned"] and g[1]["unlocked"] and not g[2]["unlocked"]
    p = c.get("/api/profile", headers=U).json()
    assert p["badges"] == [1] and p["gymCount"] == 8
    assert p["record"] == {"w": 0, "l": 0, "d": 0} and p["rating"] == 1000  # 전적·레이팅 그대로


def test_leaving_practice_is_not_forfeit(env):
    c = env
    r = c.post("/api/practice", json={"gym": 1, "team": [_strong(f"용{i}") for i in range(6)]}, headers=U).json()
    c.post("/api/choose", json={"code": r["code"], "pid": r["pid"], "picks": [0, 1, 2]}, headers=U)
    c.post("/api/leave", json={"code": r["code"], "pid": r["pid"]}, headers=U)
    p = c.get("/api/profile", headers=U).json()
    assert p["record"] == {"w": 0, "l": 0, "d": 0} and p["badges"] == []


def test_bot_acts_every_turn(env):
    """관장은 내가 고르면 바로 따라 고른다 (기다림 없음)."""
    c = env
    r = c.post("/api/practice", json={"gym": 1, "team": [_strong(f"용{i}") for i in range(6)]}, headers=U).json()
    code, pid = r["code"], r["pid"]
    c.post("/api/choose", json={"code": code, "pid": pid, "picks": [0, 1, 2]}, headers=U)
    s = c.get("/api/state", params={"code": code, "pid": pid}, headers=U).json()
    assert s["phase"] == "battle" and s["need"] == "move" and s["left"] is None
    c.post("/api/action", json={"code": code, "pid": pid, "kind": "move", "index": 0}, headers=U)
    s2 = c.get("/api/state", params={"code": code, "pid": pid}, headers=U).json()
    assert s2["turn"] >= 2 or s2["phase"] == "ended" or s2["need"] in ("move", "switch")
    assert any("솔잎의" in e["t"] for e in s2["log"])  # 관장이 기술을 썼다
