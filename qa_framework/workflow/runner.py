"""Run the LangGraph workflow (synchronously or in a background thread)."""

from __future__ import annotations

import threading
import time
import uuid
from typing import Any

from qa_framework.agents.base import SpecificationNotApprovedError
from qa_framework.llm.providers import resolve_model
from qa_framework.sdd.spec_loader import load_workflow_spec
from qa_framework.sdd.spec_registry import approval_state
from qa_framework.storage import db
from qa_framework.workflow.events import emit
from qa_framework.workflow.graph import build_graph, resolve_selection

_threads: dict[str, threading.Thread] = {}


def new_run_id() -> str:
    return f"RUN-{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"


def run_workflow(
    payload: dict[str, Any],
    *,
    selected_agents: list[str] | None = None,
    llm_provider: str | None = None,
    model: str | None = None,
    evaluate_after_each: bool = False,
    source: str = "cli",
    run_id: str | None = None,
) -> dict[str, Any]:
    """Execute the workflow and return the final state.

    Like every agent, the workflow runs only while its own specification
    (specs/architecture/agent_workflow.md) is approved and unmodified.
    """
    ok, reason = approval_state(load_workflow_spec())
    if not ok:
        raise SpecificationNotApprovedError(f"workflow: {reason}")
    run_id = run_id or new_run_id()
    provider, model_name = resolve_model(llm_provider, model)
    resolved = resolve_selection(selected_agents)
    requirement_text = payload.get("requirement_text", "")
    requirement_id = payload.get("requirement_id") or "REQ-UNSPECIFIED"
    started = time.perf_counter()
    db.insert(
        "workflow_runs",
        {
            "run_id": run_id,
            "requirement_id": requirement_id,
            "input_json": payload,
            "selected_agents": selected_agents or [],
            "resolved_agents": resolved,
            "llm_provider": provider,
            "model": model_name,
            "evaluate_after_each": evaluate_after_each,
            "status": "running",
            "started_at": db.now_iso(),
            "source": source,
        },
    )
    emit(run_id, "workflow_started", status="running", message=f"workflow started ({len(resolved)} agents)",
         payload={"selected": selected_agents or [], "resolved": resolved, "provider": provider, "model": model_name})

    initial = {
        "run_id": run_id,
        "requirement_id": requirement_id,
        "requirement_text": requirement_text,
        "execution_results": payload.get("execution_results"),
        "field_constraints": payload.get("field_constraints"),
        "selected_agents": resolved,
        "llm_provider": provider,
        "model": model_name,
        "evaluate_after_each": evaluate_after_each,
        "outputs": {},
        "statuses": {},
        "execution_ids": {},
        "skip_reasons": {},
        "evaluations": {},
        "errors": [],
    }
    final: dict[str, Any] = dict(initial)
    error = None
    try:
        # stream LangGraph updates: each chunk is a real node completion event
        for mode, chunk in build_graph().stream(initial, stream_mode=["updates", "values"]):
            if mode == "values":
                final = chunk
            elif mode == "updates":
                for node_name, update in (chunk or {}).items():
                    emit(run_id, "langgraph_update", agent_id=node_name if node_name != "finalize" else None,
                         status=(update or {}).get("statuses", {}).get(node_name) if isinstance(update, dict) else None,
                         message=f"LangGraph node '{node_name}' returned", payload={"keys": sorted((update or {}).keys()) if isinstance(update, dict) else []})
    except Exception as exc:  # unexpected orchestration failure
        error = f"{type(exc).__name__}: {exc}"
    duration = int((time.perf_counter() - started) * 1000)
    statuses = final.get("statuses") or {}
    if error:
        status = "failed"
    elif any(s in ("failed", "blocked") for s in statuses.values()):
        status = "completed_with_errors"
    else:
        status = "completed"
    db.update(
        "workflow_runs",
        "run_id",
        run_id,
        {
            "status": status,
            "completed_at": db.now_iso(),
            "duration_ms": duration,
            "error": error,
            "final_state_json": {k: final.get(k) for k in ("statuses", "skip_reasons", "execution_ids", "errors", "evaluations", "outputs")},
        },
    )
    emit(run_id, "workflow_completed", status=status, message=f"workflow {status} in {duration} ms", payload={"statuses": statuses, "error": error})
    final["run_id"] = run_id
    final["status"] = status
    final["duration_ms"] = duration
    return final


def start_workflow_thread(payload: dict[str, Any], **kwargs: Any) -> str:
    """Start the workflow in a background thread; returns the run_id immediately."""
    run_id = kwargs.pop("run_id", None) or new_run_id()

    def target() -> None:
        try:
            run_workflow(payload, run_id=run_id, **kwargs)
        except Exception as exc:  # recorded for the monitor
            emit(run_id, "workflow_completed", status="failed", message=str(exc)[:500])

    t = threading.Thread(target=target, name=f"workflow-{run_id}", daemon=True)
    _threads[run_id] = t
    t.start()
    return run_id


def is_running(run_id: str) -> bool:
    t = _threads.get(run_id)
    return bool(t and t.is_alive())
