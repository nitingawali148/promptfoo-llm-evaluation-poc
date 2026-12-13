"""LangGraph multi-agent workflow (spec: specs/architecture/agent_workflow.md).

Nodes call the same agent classes used for standalone execution. Routing:

  START -> requirement_analysis -> test_planning -> test_case_generation
        -> security_testing -> test_data_generation
        -> [execution results supplied?] execution_analysis | report_generation
  execution_analysis -> [failures found?] defect_analysis | report_generation
  defect_analysis -> report_generation -> finalize -> END
"""

from __future__ import annotations

import logging
import re
import threading
from functools import lru_cache
from typing import Any, Callable

from langgraph.graph import END, START, StateGraph

from qa_framework import config
from qa_framework.agents.base import AgentExecutionError, SpecificationNotApprovedError
from qa_framework.agents.registry import create_agent
from qa_framework.sdd.spec_loader import agent_spec_path, load_agent_spec
from qa_framework.workflow.events import emit
from qa_framework.workflow.state import WorkflowState

log = logging.getLogger("qa_framework.workflow")

TRANSIENT_MARKERS = ("rate limit", "ratelimit", "timeout", "timed out", "connection", "overloaded")

# Report agent input key for each upstream agent output.
REPORT_KEYS = {
    "requirement_analysis": "requirement_analysis",
    "test_planning": "test_plan",
    "test_case_generation": "test_cases",
    "security_testing": "security_assessment",
    "test_data_generation": "test_data",
    "execution_analysis": "execution_analysis",
    "defect_analysis": "defect_report",
}


# ---------------------------------------------------------------------------
# dependencies
# ---------------------------------------------------------------------------
def hard_dependencies(agent_id: str) -> tuple[str, ...]:
    # Keyed on the spec file's modification time: an edited and re-approved depends_on applies without a restart.
    path = agent_spec_path(agent_id)
    return _hard_dependencies(agent_id, path.stat().st_mtime_ns if path.exists() else 0)


@lru_cache(maxsize=64)
def _hard_dependencies(agent_id: str, _mtime: int) -> tuple[str, ...]:
    return tuple(load_agent_spec(agent_id).depends_on)


def resolve_selection(selected: list[str] | None) -> list[str]:
    """Add transitive hard dependencies (from spec depends_on); keep canonical order."""
    if not selected:
        return list(config.AGENT_ORDER)
    unknown = [a for a in selected if a not in config.AGENT_ORDER]
    if unknown:
        raise ValueError(f"unknown agents: {unknown}")
    resolved: set[str] = set()

    def add(a: str) -> None:
        if a in resolved:
            return
        resolved.add(a)
        for dep in hard_dependencies(a):
            add(dep)

    for a in selected:
        add(a)
    return [a for a in config.AGENT_ORDER if a in resolved]


# ---------------------------------------------------------------------------
# input builders: workflow state -> agent input
# ---------------------------------------------------------------------------
def _ok_output(state: WorkflowState, agent_id: str) -> dict[str, Any] | None:
    if (state.get("statuses") or {}).get(agent_id) != "completed":
        return None
    out = (state.get("outputs") or {}).get(agent_id)
    if not isinstance(out, dict) or "error" in out:
        return None
    return out


def _requirement(state: WorkflowState) -> dict[str, Any]:
    return {"requirement_id": state["requirement_id"], "requirement_text": state["requirement_text"]}


def build_input(agent_id: str, state: WorkflowState) -> dict[str, Any]:
    if agent_id == "requirement_analysis":
        return _requirement(state)
    if agent_id == "test_planning":
        p = _requirement(state)
        if (ra := _ok_output(state, "requirement_analysis")):
            p["requirement_analysis"] = ra
        return p
    if agent_id == "test_case_generation":
        p = _requirement(state)
        if (ra := _ok_output(state, "requirement_analysis")):
            p["requirement_analysis"] = ra
        if (tp := _ok_output(state, "test_planning")):
            p["test_plan"] = tp
        return p
    if agent_id == "security_testing":
        return {
            "target_type": "requirement",
            "content": state["requirement_text"],
            "context": f"Application requirement {state['requirement_id']}",
        }
    if agent_id == "test_data_generation":
        tcg = _ok_output(state, "test_case_generation") or {}
        p: dict[str, Any] = {"test_cases": tcg.get("test_cases", [])}
        if state.get("field_constraints"):
            p["field_constraints"] = state["field_constraints"]
        return p
    if agent_id == "execution_analysis":
        return {"execution_results": state.get("execution_results") or [], "run_id": state["run_id"]}
    if agent_id == "defect_analysis":
        ea = _ok_output(state, "execution_analysis") or {}
        raw = {r.get("test_case_id"): r for r in state.get("execution_results") or []}
        failed = []
        for f in ea.get("failures", []):
            src = raw.get(f.get("test_case_id"), {})
            item = {k: v for k, v in src.items() if k in ("test_case_id", "title", "requirement_id", "status", "expected", "actual", "error_message")}
            item["test_case_id"] = f.get("test_case_id")
            item["failure_category"] = f.get("failure_category")
            failed.append(item)
        return {"failed_results": failed, "application": f"Requirement {state['requirement_id']}"}
    if agent_id == "report_generation":
        p = {"project_name": f"QA report for requirement {state['requirement_id']}"}
        for upstream, key in REPORT_KEYS.items():
            if (o := _ok_output(state, upstream)):
                p[key] = o
        evals = state.get("evaluations") or {}
        if evals:
            p["evaluation_summary"] = [
                {
                    "agent_id": a,
                    "pass_rate": e.get("pass_rate"),
                    "avg_score": e.get("avg_score"),
                    "compliant": e.get("compliant"),
                    "spec_violations": e.get("spec_violations", []),
                }
                for a, e in evals.items()
                if isinstance(e, dict) and e.get("status") == "completed"
            ]
        return p
    raise ValueError(agent_id)


# ---------------------------------------------------------------------------
# nodes
# ---------------------------------------------------------------------------
# 429s that a retry within this run cannot fix: a request above the per-minute output cap,
# and the provider's daily token quota.
PERMANENT_MARKERS = ("request too large", "tokens per day")


_TRANSIENT_CODES = re.compile(r"\b(429|500|502|503)\b")


def _is_transient(exc: Exception) -> bool:
    text = str(exc).lower()
    if any(m in text for m in PERMANENT_MARKERS):
        return False
    # HTTP status codes as whole numbers only: "max_tokens 4500" is not a server error.
    return any(m in text for m in TRANSIENT_MARKERS) or bool(_TRANSIENT_CODES.search(text))


def _skip(state: WorkflowState, agent_id: str, reason: str, status: str = "skipped") -> dict[str, Any]:
    emit(state["run_id"], "node_blocked" if status == "blocked" else "node_skipped", agent_id=agent_id, status=status, message=reason)
    return {"statuses": {agent_id: status}, "skip_reasons": {agent_id: reason}}


def make_agent_node(agent_id: str) -> Callable[[WorkflowState], dict[str, Any]]:
    def node(state: WorkflowState) -> dict[str, Any]:
        run_id = state["run_id"]
        if agent_id not in state.get("selected_agents", []):
            return _skip(state, agent_id, "not selected")
        statuses = state.get("statuses") or {}
        for dep in hard_dependencies(agent_id):
            if statuses.get(dep) != "completed":
                return _skip(state, agent_id, f"dependency '{dep}' did not complete ({statuses.get(dep, 'not run')})", status="blocked")
        if agent_id == "report_generation" and not any(_ok_output(state, a) for a in REPORT_KEYS):
            return _skip(state, agent_id, "no upstream output to report on")

        payload = build_input(agent_id, state)
        emit(run_id, "node_started", agent_id=agent_id, status="running", message=f"{agent_id} started",
             payload={"provider": state.get("llm_provider"), "model": state.get("model"), "input_keys": sorted(payload)})

        result = None
        for attempt in (1, 2):
            try:
                agent = create_agent(agent_id, llm_provider=state.get("llm_provider"), model=state.get("model"), source="workflow", run_id=run_id)
                result = agent.run(payload)
            except SpecificationNotApprovedError as exc:
                emit(run_id, "agent_failed", agent_id=agent_id, status="failed", message=str(exc), payload={"code": "SPEC_NOT_APPROVED"})
                return {"statuses": {agent_id: "failed"}, "errors": [{"agent_id": agent_id, "code": "SPEC_NOT_APPROVED", "message": str(exc)}]}
            except AgentExecutionError as exc:
                exec_id = exc.result.execution_id if exc.result else None
                if attempt == 1 and _is_transient(exc):
                    emit(run_id, "agent_retry", agent_id=agent_id, status="retrying", message=str(exc)[:300], execution_id=exec_id)
                    continue
                emit(run_id, "agent_failed", agent_id=agent_id, status="failed", message=str(exc)[:500], execution_id=exec_id)
                return {
                    "statuses": {agent_id: "failed"},
                    "execution_ids": {agent_id: exec_id} if exec_id else {},
                    "errors": [{"agent_id": agent_id, "code": "AGENT_EXECUTION_ERROR", "message": str(exc)[:500]}],
                }

            if result.status == "invalid_output" and attempt == 1:
                emit(run_id, "agent_retry", agent_id=agent_id, status="retrying", execution_id=result.execution_id,
                     message="output violated the contract after self-repair: " + "; ".join(result.validation_errors)[:250])
                continue
            break

        assert result is not None
        if result.status == "invalid_output":
            msg = "output violates the output contract: " + "; ".join(result.validation_errors)[:400]
            emit(run_id, "agent_failed", agent_id=agent_id, status="failed", message=msg, execution_id=result.execution_id,
                 payload={"validation_errors": result.validation_errors, "attempts": result.attempts})
            return {
                "statuses": {agent_id: "failed"},
                "execution_ids": {agent_id: result.execution_id},
                "errors": [{"agent_id": agent_id, "code": "OUTPUT_INVALID", "message": msg}],
            }
        if result.status == "rejected":
            emit(run_id, "agent_failed", agent_id=agent_id, status="failed", message="input rejected (INVALID_INPUT)",
                 execution_id=result.execution_id, payload={"validation_errors": result.validation_errors})
            return {
                "statuses": {agent_id: "failed"},
                "outputs": {agent_id: result.output},
                "execution_ids": {agent_id: result.execution_id},
                "errors": [{"agent_id": agent_id, "code": "INVALID_INPUT", "message": "; ".join(result.validation_errors)}],
            }

        emit(
            run_id,
            "agent_completed",
            agent_id=agent_id,
            status="completed",
            execution_id=result.execution_id,
            message=f"{agent_id} completed in {result.duration_ms} ms",
            payload={
                "duration_ms": result.duration_ms,
                "tokens_in": result.tokens_in,
                "tokens_out": result.tokens_out,
                "schema_valid": result.schema_valid,
                "attempts": result.attempts,
                "model": result.model,
                "provider": result.llm_provider,
                "spec_version": result.spec_version,
            },
        )
        update: dict[str, Any] = {
            "outputs": {agent_id: result.output},
            "statuses": {agent_id: "completed"},
            "execution_ids": {agent_id: result.execution_id},
        }
        if state.get("evaluate_after_each"):
            update["evaluations"] = {agent_id: _post_execution_evaluation(run_id, agent_id, result.execution_id)}
        return update

    node.__name__ = f"node_{agent_id}"
    return node


def _post_execution_evaluation(run_id: str, agent_id: str, execution_id: str) -> dict[str, Any]:
    from qa_framework.evaluation.promptfoo_runner import run_post_execution_evaluation

    emit(run_id, "evaluation_started", agent_id=agent_id, status="evaluating", execution_id=execution_id, message="Promptfoo post-execution evaluation started")
    try:
        summary = run_post_execution_evaluation(agent_id, execution_id, workflow_run_id=run_id)
    except Exception as exc:
        emit(run_id, "evaluation_failed", agent_id=agent_id, status="failed", execution_id=execution_id, message=str(exc)[:500])
        return {"status": "failed", "error": str(exc)[:500]}
    emit(
        run_id,
        "evaluation_completed",
        agent_id=agent_id,
        status=summary.get("status"),
        execution_id=execution_id,
        message=f"Promptfoo: {summary.get('passed')}/{summary.get('total_tests')} passed, compliance {summary.get('compliance_pct')}%",
        payload={k: summary.get(k) for k in ("eval_run_id", "pass_rate", "avg_score", "compliance_pct", "compliant", "spec_violations")},
    )
    return summary


def finalize(state: WorkflowState) -> dict[str, Any]:
    """Mark agents bypassed by conditional routing as skipped (or blocked), with the reason.

    A selected agent whose hard dependency did not complete is ``blocked`` (workflow spec,
    rule 4 and Error Handling); one bypassed by routing alone is ``skipped``.
    """
    statuses = state.get("statuses") or {}
    update_status: dict[str, str] = {}
    reasons: dict[str, str] = {}
    for agent_id in config.AGENT_ORDER:
        if agent_id in statuses:
            continue
        failed_dep = next(
            (d for d in hard_dependencies(agent_id) if statuses.get(d) not in (None, "completed", "skipped")),
            None,
        ) if agent_id in state.get("selected_agents", []) else None
        if failed_dep:
            reason = f"dependency '{failed_dep}' did not complete ({statuses[failed_dep]})"
            update_status[agent_id] = "blocked"
            reasons[agent_id] = reason
            emit(state["run_id"], "node_blocked", agent_id=agent_id, status="blocked", message=reason)
            continue
        if agent_id not in state.get("selected_agents", []):
            reason = "not selected"
        elif agent_id == "execution_analysis":
            reason = "routing: no execution results supplied"
        elif agent_id == "defect_analysis":
            ea_status = statuses.get("execution_analysis")
            reason = "routing: execution analysis found no failures" if ea_status == "completed" else f"routing: execution analysis {ea_status or 'not run'}"
        else:
            reason = "routing: not reached"
        update_status[agent_id] = "skipped"
        reasons[agent_id] = reason
        emit(state["run_id"], "node_skipped", agent_id=agent_id, status="skipped", message=reason)
    return {"statuses": update_status, "skip_reasons": reasons}


# ---------------------------------------------------------------------------
# routing
# ---------------------------------------------------------------------------
def route_after_test_data(state: WorkflowState) -> str:
    if state.get("execution_results") and "execution_analysis" in state.get("selected_agents", []):
        return "execution_analysis"
    return "report_generation"


def route_after_execution_analysis(state: WorkflowState) -> str:
    ea = _ok_output(state, "execution_analysis")
    if ea and ea.get("failures") and "defect_analysis" in state.get("selected_agents", []):
        return "defect_analysis"
    return "report_generation"


_build_lock = threading.Lock()


@lru_cache(maxsize=1)
def build_graph():
    with _build_lock:
        g = StateGraph(WorkflowState)
        for agent_id in config.AGENT_ORDER:
            g.add_node(agent_id, make_agent_node(agent_id))
        g.add_node("finalize", finalize)
        g.add_edge(START, "requirement_analysis")
        g.add_edge("requirement_analysis", "test_planning")
        g.add_edge("test_planning", "test_case_generation")
        g.add_edge("test_case_generation", "security_testing")
        g.add_edge("security_testing", "test_data_generation")
        g.add_conditional_edges(
            "test_data_generation",
            route_after_test_data,
            {"execution_analysis": "execution_analysis", "report_generation": "report_generation"},
        )
        g.add_conditional_edges(
            "execution_analysis",
            route_after_execution_analysis,
            {"defect_analysis": "defect_analysis", "report_generation": "report_generation"},
        )
        g.add_edge("defect_analysis", "report_generation")
        g.add_edge("report_generation", "finalize")
        g.add_edge("finalize", END)
        return g.compile()


def graph_mermaid() -> str:
    try:
        return build_graph().get_graph().draw_mermaid()
    except Exception as exc:  # pragma: no cover
        return f"%% could not render graph: {exc}"
