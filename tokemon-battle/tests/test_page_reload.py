"""page.html 만 바뀐 배포에도 새 화면이 나간다 (프로세스를 다시 띄우지 않아도)."""

from __future__ import annotations

import os

from fastapi.testclient import TestClient


def test_page_rereads_when_file_changes(app_main, tmp_path, monkeypatch):
    page = tmp_path / "page.html"
    page.write_text("<p>old</p><script>/*__GAME_DATA__*/null</script>", encoding="utf-8")
    monkeypatch.setattr(app_main, "PAGE_PATH", page)
    monkeypatch.setattr(app_main, "_page_cache", (-1.0, ""))
    c = TestClient(app_main.app)
    first = c.get("/").text
    assert "old" in first and '"emotes"' in first  # 게임 데이터가 들어간다
    page.write_text("<p>new</p>", encoding="utf-8")
    st = page.stat()
    os.utime(page, (st.st_atime, st.st_mtime + 5))
    assert "new" in c.get("/").text
