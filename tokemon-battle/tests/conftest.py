"""Load this app's ``app`` package under a unique name for tests.

Every app in data-square ships a top-level package named ``app``. Importing it as
``app`` in tests (``from app.main import app``) collides with other apps whenever
several apps are collected in one pytest process, so the fixture below loads
``app/`` as ``tokemon_battle_pkg`` instead and nothing lands under the shared ``app.*``
names. See .claude/rules/python-app-route-smoke-tests.md "App-package test isolation".

To test a submodule, request ``app_main`` first and then
``importlib.import_module("tokemon_battle_pkg.<submodule>")``. Inside ``app/`` use
relative imports (``from .services import x``) so the package loads under any name.
"""

from __future__ import annotations

import importlib
import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

_APP_DIR = Path(__file__).resolve().parent.parent / "app"
_PKG = "tokemon_battle_pkg"


@pytest.fixture(scope="session")
def app_main() -> ModuleType:
    """This app's ``app/main.py`` module, loaded as ``tokemon_battle_pkg.main``."""
    if _PKG not in sys.modules:
        init = _APP_DIR / "__init__.py"
        if init.is_file():
            spec = importlib.util.spec_from_file_location(_PKG, init, submodule_search_locations=[str(_APP_DIR)])
            assert spec is not None and spec.loader is not None
            package = importlib.util.module_from_spec(spec)
            sys.modules[_PKG] = package
            spec.loader.exec_module(package)
        else:  # no app/__init__.py: a bare package object pointing at app/ is enough
            package = ModuleType(_PKG)
            package.__path__ = [str(_APP_DIR)]
            sys.modules[_PKG] = package
    return importlib.import_module(f"{_PKG}.main")


@pytest.fixture(autouse=True)
def _never_touch_playdb(app_main: ModuleType, monkeypatch) -> None:
    """앱 폴더 .env 에 운영 playdb 토큰이 있어도 테스트는 메모리 저장소만 쓴다."""
    records = importlib.import_module(f"{_PKG}.records")
    monkeypatch.setattr(records, "_use_playdb", lambda: False)
    records._invalidate()
