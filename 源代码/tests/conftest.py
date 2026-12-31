import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.store import Store  # noqa: E402


@pytest.fixture(scope="session")
def qapp():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from app.main import build_app

    app = build_app(["pytest"])
    yield app


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "data")
