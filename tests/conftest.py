"""Shared pytest fixtures for isolated SQLite apps and test clients."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def make_settings(tmp_path: Path, **overrides: Any) -> Settings:
    """Create isolated Settings pointing at a temporary SQLite DB (never touches Supabase/Gemini)."""
    params: dict[str, Any] = {
        "db_path": str(tmp_path / "test_twiggy.db"),
        "database_url": "",
        "gemini_api_key": "",
    }
    params.update(overrides)
    return Settings(**params)


def make_app(tmp_path: Path, **overrides: Any) -> FastAPI:
    """Build a fresh FastAPI + FastMCP app with an isolated SQLite DB."""
    return create_app(make_settings(tmp_path, **overrides))


def issue_token(client: TestClient, **profile_overrides: Any) -> str:
    """Issue a bearer token via POST /api/eval/token with sensible Bengaluru veg defaults."""
    payload: dict[str, Any] = {
        "city": "Bengaluru",
        "diet": "veg",
        "allergens": ["peanut"],
        "budget": 500,
    }
    payload.update(profile_overrides)
    resp = client.post("/api/eval/token", json=payload)
    assert resp.status_code == 200, resp.text
    return resp.json()["token"]


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def app(tmp_path: Path) -> FastAPI:
    return make_app(tmp_path)


@pytest.fixture
def client(app: FastAPI):
    with TestClient(app, base_url="http://127.0.0.1:8000") as test_client:
        yield test_client
