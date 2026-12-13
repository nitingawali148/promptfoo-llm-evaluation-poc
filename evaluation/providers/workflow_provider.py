"""Promptfoo custom provider for end-to-end evaluation of the LangGraph workflow.

Runs the complete workflow for ``vars.input`` and returns the final state
(statuses, skip reasons, outputs, execution IDs, recorded events) as JSON.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from qa_framework.workflow.events import events_for_run  # noqa: E402
from qa_framework.workflow.runner import run_workflow  # noqa: E402


def call_api(prompt, options, context):
    cfg = (options or {}).get("config", {}) or {}
    vars_ = (context or {}).get("vars", {}) or {}
    payload = vars_.get("input")
    if isinstance(payload, str):
        payload = json.loads(payload)
    payload = dict(payload or {})
    results_file = payload.pop("execution_results_file", None)
    if results_file:
        payload["execution_results"] = json.loads((ROOT / results_file).read_text(encoding="utf-8"))
    try:
        state = run_workflow(
            payload,
            selected_agents=vars_.get("selected_agents") or None,
            llm_provider=cfg.get("llm_provider") or os.environ.get("QA_LLM_PROVIDER"),
            model=cfg.get("model") or os.environ.get("QA_LLM_MODEL") or None,
            evaluate_after_each=False,
            source="promptfoo-workflow",
        )
    except Exception as exc:
        return {"error": f"workflow failed: {type(exc).__name__}: {exc}"}
    events = [
        {"agent_id": e["agent_id"], "event_type": e["event_type"], "status": e["status"]}
        for e in events_for_run(state["run_id"])
        if e["event_type"] != "langgraph_update"
    ]
    out = {
        "run_id": state["run_id"],
        "status": state.get("status"),
        "requirement_id": state.get("requirement_id"),
        "execution_results_supplied": bool(payload.get("execution_results")),
        "statuses": state.get("statuses", {}),
        "skip_reasons": state.get("skip_reasons", {}),
        "errors": state.get("errors", []),
        "execution_ids": state.get("execution_ids", {}),
        "outputs": state.get("outputs", {}),
        "events": events,
    }
    return {
        "output": json.dumps(out, ensure_ascii=False),
        "metadata": {"workflow_run_id": state["run_id"], "duration_ms": state.get("duration_ms"), "status": state.get("status")},
    }
