"""The same sprite image is stored once, no matter how many joins send it.

2026-12-02 incident: every join stored each mon's front/back image under a new random key
(6h TTL), so 17K copies of the same few images filled the shared Valkey node to 93%.
"""

from __future__ import annotations

import base64
import importlib
from types import ModuleType

from fastapi.testclient import TestClient

# 1x1 transparent GIF
GIF = base64.b64encode(
    b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!\xf9\x04\x01\x00\x00\x00\x00,"
    b"\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;"
).decode()


def _mon(name):
    return {
        "name": name,
        "id": 25,
        "level": 50,
        "baseStats": {"hp": 35, "atk": 55, "def": 40, "spa": 50, "spd": 50, "spe": 90},
        "types": ["electric"],
        "moves": [{"slug": "tackle", "name": "tackle"}],
        "frontData": GIF,
        "backData": GIF,
    }


def test_same_image_is_stored_once(app_main: ModuleType) -> None:
    store = importlib.import_module("tokemon_battle_pkg.store")
    c = TestClient(app_main.app, raise_server_exceptions=True)

    def sprite_keys():
        return set(store.backend().keys(store.PREFIX + "sp:"))

    before = sprite_keys()
    urls = set()
    for _ in range(3):
        code = c.post("/api/create", json={"size": 1}).json()["code"]
        for name in ("A", "B"):
            r = c.post("/api/join", json={"code": code, "name": name, "team": [_mon(name)] * 3})
            assert r.status_code == 200, r.text
        room = store.load(code)
        urls |= {m[side] for p in room.players for m in p["roster"] for side in ("front", "back")}

    assert len(urls) == 1  # one GIF used 36 times across 3 rooms -> one URL
    url = urls.pop()
    assert c.get(url).headers["content-type"] == "image/gif"
    assert sprite_keys() - before <= {store.PREFIX + "sp:" + url.rsplit("/", 1)[1]}
