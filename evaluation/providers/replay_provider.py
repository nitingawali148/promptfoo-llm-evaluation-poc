"""Promptfoo custom provider for post-execution evaluation.

Returns the exact output an agent produced during a workflow run, loaded from SQLite
by ``vars.execution_id``. This lets Promptfoo evaluate real workflow outputs without
re-executing (and possibly changing) them.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from qa_framework.storage import db  # noqa: E402


def call_api(prompt, options, context):
    vars_ = (context or {}).get("vars", {}) or {}
    execution_id = vars_.get("execution_id")
    row = db.query_one("SELECT * FROM agent_executions WHERE execution_id = ?", [execution_id])
    if not row:
        return {"error": f"execution {execution_id} not found"}
    if row.get("status") == "failed":
        return {"error": f"execution {execution_id} failed: {row.get('error')}"}
    output = db.loads(row.get("output_json"))
    return {
        "output": json.dumps(output, ensure_ascii=False),
        "tokenUsage": {"total": (row.get("tokens_in") or 0) + (row.get("tokens_out") or 0), "prompt": row.get("tokens_in") or 0, "completion": row.get("tokens_out") or 0},
        "metadata": {
            "execution_id": execution_id,
            "agent_id": row.get("agent_id"),
            "agent_version": row.get("agent_version"),
            "spec_version": row.get("spec_version"),
            "spec_hash": row.get("spec_hash"),
            "llm_provider": row.get("llm_provider"),
            "model": row.get("model"),
            "attempts": row.get("attempts"),
            "schema_valid": bool(row.get("schema_valid")),
            "duration_ms": row.get("duration_ms"),
            "replayed": True,
        },
    }
