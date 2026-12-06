"""Pytest fixtures providing isolated temporary SQLite DBs and FastAPI TestClient."""

import os
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

from backend.src.api.deps import reset_orchestrator
from backend.src.database.session import get_session_factory, reset_engine
from backend.src.main import create_app


@pytest.fixture()
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "test_wealthos.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("WEALTHOS_AUTO_BOOTSTRAP", "false")
    reset_engine(db_url)
    orch = reset_orchestrator()
    yield db_url, orch
    reset_engine("sqlite:///./data/wealthos.db")


@pytest.fixture()
def db_session(isolated_env):
    factory = get_session_factory()
    session = factory()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def api_client(isolated_env):
    app = create_app()
    with TestClient(app) as client:
        yield client
