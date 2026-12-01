"""Page route smoke tests (CLAUDE.md Rule 0 / 0a).

An import-only test misses template errors: a missing Jinja partial is loaded only
when a request renders the page. Each page route is fetched for real with
``raise_server_exceptions=True`` so the root cause reaches the test output.
``dataplay publish --as app`` also requires at least one tests/test_*.py file.

Add every new HTMLResponse page route to ``PAGE_ROUTES`` (and to the README Pages table).
"""

from __future__ import annotations

from types import ModuleType

import pytest
from fastapi.testclient import TestClient

PAGE_ROUTES = ["/"]


@pytest.mark.parametrize("path", PAGE_ROUTES)
def test_page_route_renders(app_main: ModuleType, path: str) -> None:
    client = TestClient(app_main.app, raise_server_exceptions=True)
    resp = client.get(path)
    assert resp.status_code == 200, f"GET {path} -> {resp.status_code}\n{resp.text[:500]}"
