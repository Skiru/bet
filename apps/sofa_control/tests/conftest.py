"""Shared fixtures. Data under tests/fixtures is cut from real 2026-12-06 output
unless a file says it is test data."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from sofa_control.app import create_app
from sofa_control.config import Settings

FIXTURES = Path(__file__).resolve().parent / "fixtures"
ORIGIN = "http://127.0.0.1:8790"
HOST = "127.0.0.1:8790"


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    repo = tmp_path / "repo"
    (repo / "runs" / "sofa").mkdir(parents=True)
    return Settings(repo_root=repo, state_dir=tmp_path / "state")


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    app = create_app(settings)
    with TestClient(app, base_url=f"http://{HOST}") as c:
        yield c


def fixture_text(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")
