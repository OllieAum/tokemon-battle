"""방 만들기 -> 두 명 입장 -> 대전 진행 -> 나가기 까지 API 로 한 번 돌려 본다."""

from __future__ import annotations

import base64
from types import ModuleType

from fastapi.testclient import TestClient

# 1x1 투명 GIF
GIF = base64.b64encode(
    b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!\xf9\x04\x01\x00\x00\x00\x00,"
    b"\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;"
).decode()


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
        "frontData": GIF,
        "backData": GIF,
    }


def test_full_battle(app_main: ModuleType) -> None:
    c = TestClient(app_main.app, raise_server_exceptions=True)
    assert c.get("/api/me").status_code == 200

    code = c.post("/api/create", json={"size": 1}).json()["code"]
    assert any(r["code"] == code for r in c.get("/api/rooms").json()["rooms"]) is False  # 아직 아무도 없음

    a = c.post("/api/join", json={"code": code, "name": "A", "team": [_mon("A", ["thunderbolt"])] * 3}).json()["pid"]
    assert any(r["code"] == code for r in c.get("/api/rooms").json()["rooms"])
    b = c.post("/api/join", json={"code": code, "name": "B", "team": [_mon("B", ["tackle"])] * 3}).json()["pid"]
    for pid in (a, b):  # 팀 공개 후 3마리 고르기
        assert c.post("/api/choose", json={"code": code, "pid": pid, "picks": [0, 1, 2]}).status_code == 200

    st = c.get("/api/state", params={"code": code, "pid": a}).json()
    assert st["phase"] == "battle" and st["need"] == "move"
    sprite = st["snap"][0]["front"]
    assert sprite.startswith("/rs/")
    assert c.get(sprite).headers["content-type"] == "image/gif"

    for _ in range(200):
        st = c.get("/api/state", params={"code": code, "pid": a}).json()
        if st["phase"] == "ended":
            break
        for pid in (a, b):
            s = c.get("/api/state", params={"code": code, "pid": pid}).json()
            if s.get("need") == "move":
                assert (
                    c.post("/api/action", json={"code": code, "pid": pid, "kind": "move", "index": 0}).status_code
                    == 200
                )
            elif s.get("need") == "switch":  # 기절하면 남은 포켓몬으로 교체
                t = s["you"]["team"]
                i = next(j for j, m in enumerate(t) if m["hp"] > 0 and j != s["you"]["active"])
                c.post("/api/action", json={"code": code, "pid": pid, "kind": "switch", "index": i})
    assert st["phase"] == "ended" and st["winner"] in ("you", "opp", "draw")

    # 바뀐 게 없으면 가벼운 응답
    same = c.get("/api/state", params={"code": code, "pid": a, "v": st["v"]}).json()
    assert same.get("same") is True

    assert c.post("/api/leave", json={"code": code, "pid": a}).json()["ok"]
    assert c.get("/api/state", params={"code": code, "pid": b}).json().get("gone") is True


def test_bad_inputs(app_main: ModuleType) -> None:
    c = TestClient(app_main.app, raise_server_exceptions=True)
    assert c.get("/api/room", params={"code": "zz"}).status_code == 400
    assert c.get("/api/room", params={"code": "ZZZZ"}).status_code == 404
    code = c.post("/api/create", json={"size": 2}).json()["code"]
    r = c.post("/api/join", json={"code": code, "name": "A", "team": [_mon("A", ["tackle"])]})
    assert r.status_code == 400 and "3~6마리" in r.json()["error"]
    r = c.post("/api/join", json={"code": code, "name": "A", "team": [_mon("A", ["tackle"])] * 7})
    assert r.status_code == 400
