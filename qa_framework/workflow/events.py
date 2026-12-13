"""Workflow execution events, persisted in real time for the Live Monitoring dashboard."""

from __future__ import annotations

import logging
import threading
from typing import Any, Callable

from qa_framework.storage import db

log = logging.getLogger("qa_framework.workflow")

_listeners: list[Callable[[dict[str, Any]], None]] = []
_lock = threading.Lock()


def add_listener(fn: Callable[[dict[str, Any]], None]) -> None:
    with _lock:
        _listeners.append(fn)


def remove_listener(fn: Callable[[dict[str, Any]], None]) -> None:
    with _lock:
        if fn in _listeners:
            _listeners.remove(fn)


def emit(
    run_id: str,
    event_type: str,
    *,
    agent_id: str | None = None,
    status: str | None = None,
    message: str | None = None,
    payload: dict[str, Any] | None = None,
    execution_id: str | None = None,
) -> dict[str, Any]:
    event = {
        "run_id": run_id,
        "execution_id": execution_id,
        "agent_id": agent_id,
        "event_type": event_type,
        "status": status,
        "message": message,
        "payload_json": payload,
        "ts": db.now_iso(),
    }
    try:
        db.insert("execution_events", event)
    except Exception as exc:  # never break the workflow because of monitoring
        log.warning("event not stored: %s", exc)
    with _lock:
        listeners = list(_listeners)
    for fn in listeners:
        try:
            fn(event)
        except Exception:
            pass
    return event


def events_for_run(run_id: str, after_id: int = 0) -> list[dict[str, Any]]:
    rows = db.query("SELECT * FROM execution_events WHERE run_id = ? AND id > ? ORDER BY id", [run_id, after_id])
    for r in rows:
        r["payload"] = db.loads(r.get("payload_json"), {})
    return rows
