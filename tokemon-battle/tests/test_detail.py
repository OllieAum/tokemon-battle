"""준비 화면 포켓몬 상세: 기술 정보 API 와 화면에 넣는 상성표."""

from __future__ import annotations

import json
import re
from types import ModuleType

from fastapi.testclient import TestClient


def test_moves_api(app_main: ModuleType) -> None:
    c = TestClient(app_main.app, raise_server_exceptions=True)
    r = c.get("/api/moves", params={"s": "thunderbolt,swords-dance,not-a-move,BAD!"}).json()["moves"]
    assert r["thunderbolt"]["type"] == "electric" and r["thunderbolt"]["power"] == 90
    assert r["swords-dance"]["sc"] == [["atk", 2]]
    assert r["not-a-move"] is None  # 데이터 없는 기술
    assert "BAD!" not in r  # 형식이 틀린 이름은 무시


def test_page_has_engine_chart(app_main: ModuleType) -> None:
    html = TestClient(app_main.app).get("/").text
    assert "/*__GAME_DATA__*/" not in html
    data = json.loads(re.search(r"const GAME = (\{.*?\});", html).group(1))
    engine = app_main.engine
    assert data["chart"] == json.loads(json.dumps(engine.CHART))
    assert data["natures"]["adamant"] == ["atk", "spa"]
