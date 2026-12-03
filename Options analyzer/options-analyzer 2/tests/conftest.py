"""Shared test setup.  Every test runs OFFLINE on the demo data source and an in-memory database,
so the suite is fast, repeatable and never depends on Yahoo being up."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from abg_options.config import Settings  # noqa: E402
from abg_options.data.demo import DemoSource  # noqa: E402
from abg_options.data.store import Store  # noqa: E402
from abg_options.engine import OptionsEngine  # noqa: E402


@pytest.fixture
def engine(tmp_path):
    s = Settings.load(demo=True, data_dir=tmp_path)
    e = OptionsEngine(s, source=DemoSource(), store=Store(":memory:"))
    yield e
    e.close()


@pytest.fixture
def client(engine):
    from fastapi.testclient import TestClient
    from abg_options.api.server import app
    app.state.engine = engine
    with TestClient(app) as c:
        yield c
