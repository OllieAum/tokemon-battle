"""자주 쓰는 포켓몬: 함께 나간 대전 수를 서버가 세고, 많이 나간 포켓몬은 아주 드물게 HP 1 로 버틴다."""

from __future__ import annotations

import importlib
from types import ModuleType

import pytest
from fastapi.testclient import TestClient


def _mon(name, bond=None):
    m = {
        "name": name,
        "id": 25,
        "level": 50,
        "nature": "hardy",
        "types": ["electric"],
        "moves": [{"slug": "tackle", "name": "몸통박치기"}, {"slug": "thunderbolt", "name": "10만볼트"}],
        "uid": "uid-" + name,
    }
    if bond is not None:
        m["bond"] = bond
    return m


@pytest.fixture()
def env(app_main: ModuleType, monkeypatch):
    pkg = app_main.__name__.rsplit(".", 1)[0]
    store = importlib.import_module(pkg + ".store")
    engine = importlib.import_module(pkg + ".engine")
    records = importlib.import_module(pkg + ".records")
    monkeypatch.setattr(store, "_backend", None)
    monkeypatch.setattr(app_main, "_uid", lambda req: req.headers.get("x-user", ""))
    records._invalidate()
    return TestClient(app_main.app, raise_server_exceptions=True), store, engine, records


def _battle(c, bond=None):
    code = c.post("/api/create", json={}).json()["code"]
    team = lambda p: [_mon(p + str(i), bond) for i in range(3)]  # noqa: E731
    pa = c.post("/api/join", json={"code": code, "name": "에이", "team": team("A")}, headers={"x-user": "a@x"})
    pb = c.post("/api/join", json={"code": code, "name": "비", "team": team("B")}, headers={"x-user": "b@x"})
    pa, pb = pa.json()["pid"], pb.json()["pid"]
    for pid in (pa, pb):
        assert c.post("/api/choose", json={"code": code, "pid": pid, "picks": [0, 1, 2]}).status_code == 200
    return code, pa, pb


def test_hurt_endures_only_for_bonded_mon(env, monkeypatch):
    _, _, engine, _ = env
    monkeypatch.setattr(engine, "BOND_CHANCE", 1.0)
    bonded = {"hp": 10, "bond": engine.BOND_MIN}
    assert engine.Room._hurt(bonded, 50) is True and bonded["hp"] == 1
    stranger = {"hp": 10, "bond": engine.BOND_MIN - 1}
    assert engine.Room._hurt(stranger, 50) is False and stranger["hp"] == 0
    light = {"hp": 10, "bond": engine.BOND_MIN}
    assert engine.Room._hurt(light, 3) is False and light["hp"] == 7  # 쓰러지지 않는 피해는 그대로


def test_hurt_is_rare(env, monkeypatch):
    _, _, engine, _ = env
    assert engine.BOND_CHANCE == 0.001
    monkeypatch.setattr(engine.random, "random", lambda: 0.0011)
    m = {"hp": 10, "bond": 999}
    assert engine.Room._hurt(m, 50) is False and m["hp"] == 0


def test_bond_comes_from_server_not_client(env):
    c, store, _, records = env
    records.add_bonds("a@x", ["uid-A0", "uid-A0x"])
    code, _, _ = _battle(c, bond=999)
    a, b = store.load(code).players
    assert a["roster"][0]["bond"] == 1 and a["roster"][1]["bond"] == 0
    assert b["roster"][0]["bond"] == 0


def test_finished_battle_counts_mons_that_went(env):
    c, _, _, records = env
    code, pa, _ = _battle(c)
    c.post("/api/leave", json={"code": code, "pid": pa})  # 기권패로 끝나도 센다
    assert records.bonds("a@x") == {"uid-A0": 1}  # 선봉만 나갔다
    assert records.bonds("b@x") == {"uid-B0": 1}


def test_endure_in_battle_leaves_one_hp_and_says_so(env, monkeypatch):
    c, store, engine, _ = env
    monkeypatch.setattr(engine, "BOND_CHANCE", 1.0)
    code, _, _ = _battle(c)
    room = store.load(code)
    t = room.act(1)
    t["hp"], t["bond"] = 1, engine.BOND_MIN
    room._use_move(0, 1)  # 10만볼트 (명중 100)
    assert t["hp"] == 1
    said = [e for e in room.log if "트레이너를 실망시키지 않기 위해 버텼다" in e["t"]]
    assert len(said) == 1 and said[0]["fx"] == {"k": "endure", "s": 1}
