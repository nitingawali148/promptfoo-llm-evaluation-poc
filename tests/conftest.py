"""Shared fixtures. Unit tests never call an LLM provider and never touch the real database."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ASSERTIONS = ROOT / "evaluation" / "assertions"
for p in (ROOT, ASSERTIONS):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))


@pytest.fixture()
def temp_db(tmp_path, monkeypatch):
    """Point the framework at an empty SQLite database for the duration of a test."""
    from qa_framework import config

    path = tmp_path / "test.db"
    monkeypatch.setattr(config, "DB_PATH", path)
    return path


def ctx(agent_id: str, **vars_):
    """A Promptfoo-like assertion context."""
    metadata = vars_.pop("_metadata", None)
    c = {"vars": {"agent_id": agent_id, **vars_}}
    if metadata is not None:
        c["metadata"] = metadata
    return c
