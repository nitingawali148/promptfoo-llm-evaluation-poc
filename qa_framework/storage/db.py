"""SQLite storage: schema and small generic helpers.

The database is shared by the dashboard, the CLI, the LangGraph workflow and the
Promptfoo provider worker processes, so WAL mode and a busy timeout are used.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Iterator

from qa_framework import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS spec_versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    spec_id TEXT NOT NULL,
    agent_id TEXT,
    doc_path TEXT NOT NULL,
    version TEXT NOT NULL,
    status TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    content TEXT NOT NULL,
    schemas_json TEXT,
    approved_by TEXT,
    approved_at TEXT,
    change_note TEXT,
    author TEXT,
    created_at TEXT NOT NULL,
    UNIQUE (spec_id, version, content_hash, status)
);

CREATE TABLE IF NOT EXISTS workflow_runs (
    run_id TEXT PRIMARY KEY,
    requirement_id TEXT,
    input_json TEXT,
    selected_agents TEXT,
    resolved_agents TEXT,
    llm_provider TEXT,
    model TEXT,
    evaluate_after_each INTEGER,
    status TEXT,
    started_at TEXT,
    completed_at TEXT,
    duration_ms INTEGER,
    error TEXT,
    final_state_json TEXT,
    source TEXT
);

CREATE TABLE IF NOT EXISTS agent_executions (
    execution_id TEXT PRIMARY KEY,
    run_id TEXT,
    eval_run_id TEXT,
    test_case_id TEXT,
    agent_id TEXT,
    agent_name TEXT,
    agent_version TEXT,
    spec_version TEXT,
    spec_hash TEXT,
    llm_provider TEXT,
    model TEXT,
    input_json TEXT,
    output_json TEXT,
    raw_response TEXT,
    status TEXT,
    error TEXT,
    schema_valid INTEGER,
    validation_errors TEXT,
    attempts INTEGER,
    tokens_in INTEGER,
    tokens_out INTEGER,
    started_at TEXT,
    completed_at TEXT,
    duration_ms INTEGER,
    source TEXT
);

CREATE TABLE IF NOT EXISTS execution_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT,
    execution_id TEXT,
    agent_id TEXT,
    event_type TEXT,
    status TEXT,
    message TEXT,
    payload_json TEXT,
    ts TEXT
);

CREATE TABLE IF NOT EXISTS evaluation_runs (
    eval_run_id TEXT PRIMARY KEY,
    eval_type TEXT,
    agent_id TEXT,
    agent_version TEXT,
    spec_version TEXT,
    spec_hash TEXT,
    targets_json TEXT,
    datasets_json TEXT,
    metrics_filter_json TEXT,
    repeat INTEGER,
    workflow_run_id TEXT,
    config_path TEXT,
    raw_result_path TEXT,
    promptfoo_eval_id TEXT,
    command TEXT,
    status TEXT,
    total_tests INTEGER,
    passed INTEGER,
    failed INTEGER,
    errors INTEGER,
    pass_rate REAL,
    avg_score REAL,
    compliance_pct REAL,
    compliant INTEGER,
    started_at TEXT,
    completed_at TEXT,
    duration_ms INTEGER,
    log_path TEXT,
    error TEXT,
    label TEXT
);

CREATE TABLE IF NOT EXISTS evaluation_results (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    eval_run_id TEXT,
    execution_id TEXT,
    agent_id TEXT,
    agent_name TEXT,
    spec_version TEXT,
    agent_version TEXT,
    llm_provider TEXT,
    model TEXT,
    provider_label TEXT,
    test_case_id TEXT,
    description TEXT,
    category TEXT,
    input_json TEXT,
    expected_json TEXT,
    actual_output TEXT,
    accuracy_score REAL,
    completeness_score REAL,
    compliance_score REAL,
    overall_score REAL,
    dimension_scores_json TEXT,
    assertion_results_json TEXT,
    response_time_ms INTEGER,
    overall_status TEXT,
    failure_details TEXT,
    tokens_total INTEGER,
    repeat_index INTEGER,
    raw_json TEXT,
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS ac_results (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    eval_run_id TEXT,
    agent_id TEXT,
    provider_label TEXT,
    ac_id TEXT,
    description TEXT,
    dimension TEXT,
    critical INTEGER,
    assertions_total INTEGER,
    assertions_passed INTEGER,
    pass_rate REAL,
    status TEXT,
    failing_tests TEXT,
    reasons TEXT
);

CREATE INDEX IF NOT EXISTS ix_exec_run ON agent_executions(run_id);
CREATE INDEX IF NOT EXISTS ix_exec_agent ON agent_executions(agent_id);
CREATE INDEX IF NOT EXISTS ix_events_run ON execution_events(run_id);
CREATE INDEX IF NOT EXISTS ix_evalres_run ON evaluation_results(eval_run_id);
CREATE INDEX IF NOT EXISTS ix_evalruns_agent ON evaluation_runs(agent_id);
CREATE INDEX IF NOT EXISTS ix_ac_run ON ac_results(eval_run_id);
"""

_init_lock = threading.Lock()
_initialised: set[str] = set()


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=30, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 30000")
    return conn


def init_db(path: Path | None = None) -> None:
    path = Path(path or config.DB_PATH)
    key = str(path.resolve())
    with _init_lock:
        if key in _initialised:
            return
        conn = _connect(path)
        try:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.executescript(SCHEMA)
            conn.commit()
        finally:
            conn.close()
        _initialised.add(key)


@contextmanager
def connect(path: Path | None = None) -> Iterator[sqlite3.Connection]:
    path = Path(path or config.DB_PATH)
    init_db(path)
    conn = _connect(path)
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def _encode(value: Any) -> Any:
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, default=str)
    if isinstance(value, bool):
        return int(value)
    return value


def insert(table: str, row: dict[str, Any]) -> int:
    cols = list(row.keys())
    sql = f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})"
    with connect() as conn:
        cur = conn.execute(sql, [_encode(row[c]) for c in cols])
        return int(cur.lastrowid or 0)


def insert_many(table: str, rows: Iterable[dict[str, Any]]) -> int:
    rows = list(rows)
    if not rows:
        return 0
    cols = list(rows[0].keys())
    sql = f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})"
    with connect() as conn:
        conn.executemany(sql, [[_encode(r.get(c)) for c in cols] for r in rows])
    return len(rows)


def update(table: str, key_col: str, key: Any, fields: dict[str, Any]) -> None:
    if not fields:
        return
    sets = ", ".join(f"{c} = ?" for c in fields)
    sql = f"UPDATE {table} SET {sets} WHERE {key_col} = ?"
    with connect() as conn:
        conn.execute(sql, [_encode(v) for v in fields.values()] + [key])


def query(sql: str, params: Iterable[Any] = ()) -> list[dict[str, Any]]:
    with connect() as conn:
        return [dict(r) for r in conn.execute(sql, list(params)).fetchall()]


def query_one(sql: str, params: Iterable[Any] = ()) -> dict[str, Any] | None:
    rows = query(sql, params)
    return rows[0] if rows else None


def execute(sql: str, params: Iterable[Any] = ()) -> None:
    with connect() as conn:
        conn.execute(sql, list(params))


def loads(value: Any, default: Any = None) -> Any:
    """Decode a JSON column, returning ``default`` for empty values."""
    if value in (None, ""):
        return default
    if isinstance(value, (dict, list)):
        return value
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return default
