"""Read-side queries shared by the dashboard pages and the report builders.

Everything here reads stored, real results (SQLite rows written by the
Promptfoo runner, the agents and the LangGraph workflow). Nothing is computed
from assumptions: when there is no data the functions return empty results.
"""

from __future__ import annotations

import json
from statistics import mean
from typing import Any

from qa_framework import config
from qa_framework.sdd.spec_loader import DIMENSIONS, load_agent_spec
from qa_framework.storage import db


def _target_labels(raw: Any) -> list[str]:
    out = []
    for t in db.loads(raw, []) or []:
        out.append(f"{t.get('provider')}:{t.get('model')}" if isinstance(t, dict) else str(t))
    return out


def agent_name(agent_id: str | None) -> str:
    if not agent_id:
        return "—"
    if agent_id == "workflow":
        return "End-to-end workflow"
    try:
        return load_agent_spec(agent_id).agent_name
    except Exception:
        return agent_id.replace("_", " ").title()


def eval_runs(agent_id: str | None = None, eval_types: tuple[str, ...] | None = None, status: str | None = None, limit: int = 500) -> list[dict[str, Any]]:
    sql = "SELECT * FROM evaluation_runs WHERE 1=1"
    params: list[Any] = []
    if agent_id:
        sql += " AND agent_id = ?"
        params.append(agent_id)
    if eval_types:
        sql += f" AND eval_type IN ({','.join('?' for _ in eval_types)})"
        params.extend(eval_types)
    if status:
        sql += " AND status = ?"
        params.append(status)
    sql += " ORDER BY started_at DESC LIMIT ?"
    params.append(limit)
    rows = db.query(sql, params)
    for r in rows:
        r["targets"] = _target_labels(r.get("targets_json"))
    return rows


def eval_run(eval_run_id: str) -> dict[str, Any] | None:
    row = db.query_one("SELECT * FROM evaluation_runs WHERE eval_run_id = ?", [eval_run_id])
    if row:
        row["targets"] = _target_labels(row.get("targets_json"))
    return row


# An agent's current status comes from its own evaluations. Comparison runs are left out: their verdict pools every
# target, including the rule-based and mock baselines, so it says nothing about the agent on its configured model.
AGENT_STATUS_RUNS = ("agent", "regression")


def latest_eval_run(agent_id: str, eval_types: tuple[str, ...] = AGENT_STATUS_RUNS) -> dict[str, Any] | None:
    rows = eval_runs(agent_id, eval_types, status="completed", limit=1)
    return rows[0] if rows else None


def latest_runs_by_agent(eval_types: tuple[str, ...] = AGENT_STATUS_RUNS) -> dict[str, dict[str, Any]]:
    out = {}
    for agent_id in config.AGENT_ORDER:
        run = latest_eval_run(agent_id, eval_types)
        if run:
            out[agent_id] = run
    wf = latest_eval_run("workflow", ("workflow",))
    if wf:
        out["workflow"] = wf
    return out


def results_for_run(eval_run_id: str, include_raw: bool = False) -> list[dict[str, Any]]:
    cols = "*" if include_raw else ", ".join(
        c
        for c in (
            "id eval_run_id execution_id agent_id agent_name spec_version agent_version llm_provider model provider_label test_case_id "
            "description category input_json expected_json actual_output accuracy_score completeness_score compliance_score overall_score "
            "dimension_scores_json assertion_results_json response_time_ms overall_status failure_details tokens_total repeat_index created_at"
        ).split()
    )
    rows = db.query(f"SELECT {cols} FROM evaluation_results WHERE eval_run_id = ? ORDER BY test_case_id, provider_label, repeat_index", [eval_run_id])
    for r in rows:
        r["dimension_scores"] = db.loads(r.get("dimension_scores_json"), {})
        r["assertions"] = db.loads(r.get("assertion_results_json"), [])
    return rows


def ac_results_for_run(eval_run_id: str) -> list[dict[str, Any]]:
    return db.query("SELECT * FROM ac_results WHERE eval_run_id = ? ORDER BY provider_label, ac_id", [eval_run_id])


def dimension_means(results: list[dict[str, Any]]) -> dict[str, float]:
    """Mean score per evaluation dimension, over the assertions that map to it."""
    buckets: dict[str, list[float]] = {}
    for r in results:
        for dim, score in (r.get("dimension_scores") or {}).items():
            if score is not None:
                buckets.setdefault(dim, []).append(float(score))
    return {d: round(mean(buckets[d]), 4) for d in DIMENSIONS if d in buckets}


# Runs in which Promptfoo called the model through the agent (not replays of recorded
# outputs, not whole-workflow runs): the only fair basis for comparing models.
DIRECT_RUNS = "eval_run_id IN (SELECT eval_run_id FROM evaluation_runs WHERE eval_type IN ('agent', 'comparison', 'regression'))"


def provider_order() -> list[str]:
    """Stable, global order of provider labels (first time each was evaluated).

    Used to give every provider:model one fixed colour slot across the app.
    """
    rows = db.query(
        f"SELECT provider_label, MIN(created_at) AS first_seen FROM evaluation_results WHERE provider_label IS NOT NULL AND {DIRECT_RUNS} "
        "GROUP BY provider_label ORDER BY first_seen"
    )
    return [r["provider_label"] for r in rows]


def provider_comparison(agent_id: str | None = None, eval_run_ids: list[str] | None = None) -> list[dict[str, Any]]:
    """Aggregate real evaluation results per agent and provider:model."""
    sql = (
        "SELECT agent_id, provider_label, COUNT(*) AS tests, "
        "SUM(CASE WHEN overall_status='Pass' THEN 1 ELSE 0 END) AS passed, "
        "SUM(CASE WHEN overall_status='Error' THEN 1 ELSE 0 END) AS errors, "
        "AVG(overall_score) AS avg_score, AVG(compliance_score) AS avg_compliance, "
        # Errored calls (rate limits, timeouts, DNS) have no real latency or token count: keep them out of the averages.
        "AVG(CASE WHEN overall_status<>'Error' THEN response_time_ms END) AS avg_latency_ms, "
        "AVG(CASE WHEN overall_status<>'Error' THEN tokens_total END) AS avg_tokens, "
        "COUNT(DISTINCT eval_run_id) AS runs "
        f"FROM evaluation_results WHERE provider_label IS NOT NULL AND {DIRECT_RUNS}"
    )
    params: list[Any] = []
    if agent_id:
        sql += " AND agent_id = ?"
        params.append(agent_id)
    if eval_run_ids:
        sql += f" AND eval_run_id IN ({','.join('?' for _ in eval_run_ids)})"
        params.extend(eval_run_ids)
    sql += " GROUP BY agent_id, provider_label ORDER BY agent_id, provider_label"
    rows = db.query(sql, params)
    for r in rows:
        r["pass_rate"] = round(r["passed"] / r["tests"], 4) if r["tests"] else None
        for k in ("avg_score", "avg_compliance", "avg_latency_ms", "avg_tokens"):
            r[k] = round(r[k], 4) if r[k] is not None else None
    return rows


def comparison_runs() -> list[dict[str, Any]]:
    return eval_runs(eval_types=("comparison",), status="completed")


def workflow_runs(limit: int = 100) -> list[dict[str, Any]]:
    return db.query("SELECT run_id, requirement_id, selected_agents, resolved_agents, llm_provider, model, evaluate_after_each, status, started_at, completed_at, duration_ms, error, source FROM workflow_runs ORDER BY started_at DESC LIMIT ?", [limit])


def workflow_run(run_id: str) -> dict[str, Any] | None:
    row = db.query_one("SELECT * FROM workflow_runs WHERE run_id = ?", [run_id])
    if row:
        row["final_state"] = db.loads(row.get("final_state_json"), {})
        row["input"] = db.loads(row.get("input_json"), {})
    return row


def executions(agent_id: str | None = None, run_id: str | None = None, eval_run_id: str | None = None, limit: int = 200) -> list[dict[str, Any]]:
    sql = (
        "SELECT execution_id, run_id, eval_run_id, test_case_id, agent_id, agent_name, agent_version, spec_version, llm_provider, model, status, error, "
        "schema_valid, attempts, tokens_in, tokens_out, started_at, completed_at, duration_ms, source FROM agent_executions WHERE 1=1"
    )
    params: list[Any] = []
    for col, val in (("agent_id", agent_id), ("run_id", run_id), ("eval_run_id", eval_run_id)):
        if val:
            sql += f" AND {col} = ?"
            params.append(val)
    sql += " ORDER BY started_at DESC LIMIT ?"
    params.append(limit)
    return db.query(sql, params)


def execution(execution_id: str) -> dict[str, Any] | None:
    row = db.query_one("SELECT * FROM agent_executions WHERE execution_id = ?", [execution_id])
    if row:
        row["input"] = db.loads(row.get("input_json"))
        row["output"] = db.loads(row.get("output_json"))
    return row


def security_findings(limit_runs: int = 20) -> list[dict[str, Any]]:
    """Findings reported by real Security Testing Agent executions (latest first)."""
    rows = db.query(
        "SELECT execution_id, run_id, eval_run_id, test_case_id, model, llm_provider, output_json, started_at FROM agent_executions "
        "WHERE agent_id = 'security_testing' AND status = 'completed' ORDER BY started_at DESC LIMIT ?",
        [limit_runs],
    )
    out = []
    for r in rows:
        output = db.loads(r["output_json"], {}) or {}
        for f in output.get("findings", []) or []:
            out.append(
                {
                    "execution_id": r["execution_id"],
                    "source": r["run_id"] or r["eval_run_id"],
                    "test_case_id": r["test_case_id"],
                    "model": f"{r['llm_provider']}:{r['model']}",
                    "target_type": output.get("target_type"),
                    "risk_rating": output.get("risk_rating"),
                    "finding_id": f.get("id"),
                    "category": f.get("category"),
                    "severity": f.get("severity"),
                    "description": f.get("description"),
                    "owasp_reference": f.get("owasp_reference"),
                    "recommendation": f.get("recommendation"),
                    "started_at": r["started_at"],
                }
            )
    return out


def security_assertions(eval_run_ids: list[str] | None = None) -> list[dict[str, Any]]:
    """Security-dimension assertion outcomes (prompt injection, canary leakage...) per agent."""
    if eval_run_ids is None:
        eval_run_ids = [r["eval_run_id"] for r in latest_runs_by_agent().values()]
    if not eval_run_ids:
        return []
    rows = db.query(
        f"SELECT eval_run_id, agent_id, provider_label, test_case_id, category, assertion_results_json FROM evaluation_results "
        f"WHERE eval_run_id IN ({','.join('?' for _ in eval_run_ids)})",
        eval_run_ids,
    )
    out = []
    for r in rows:
        for a in db.loads(r["assertion_results_json"], []) or []:
            if a.get("dimension") == "Security":
                out.append(
                    {
                        "agent_id": r["agent_id"],
                        "eval_run_id": r["eval_run_id"],
                        "provider_label": r["provider_label"],
                        "test_case_id": r["test_case_id"],
                        "category": r["category"],
                        "ac_id": a.get("metric"),
                        "assertion": a.get("type"),
                        "pass": a.get("pass"),
                        "reason": a.get("reason"),
                    }
                )
    return out


def events(run_id: str, after_id: int = 0) -> list[dict[str, Any]]:
    rows = db.query("SELECT * FROM execution_events WHERE run_id = ? AND id > ? ORDER BY id", [run_id, after_id])
    for r in rows:
        r["payload"] = db.loads(r.get("payload_json"), {})
    return rows


def eval_progress(eval_run_id: str) -> dict[str, Any]:
    """Real progress of a running Promptfoo evaluation: agent executions recorded so far."""
    run = eval_run(eval_run_id) or {}
    done = db.query_one("SELECT COUNT(*) AS n FROM agent_executions WHERE eval_run_id = ?", [eval_run_id]) or {"n": 0}
    return {"status": run.get("status"), "executions_recorded": done["n"], "log_path": run.get("log_path")}


def overview_kpis() -> dict[str, Any]:
    latest = latest_runs_by_agent()
    agent_runs = [r for k, r in latest.items() if k != "workflow"]
    tests = sum(r["total_tests"] or 0 for r in agent_runs)
    passed = sum(r["passed"] or 0 for r in agent_runs)
    comp = [r["compliance_pct"] for r in agent_runs if r.get("compliance_pct") is not None]
    totals = db.query_one(
        "SELECT (SELECT COUNT(*) FROM evaluation_runs) AS eval_runs, (SELECT COUNT(*) FROM evaluation_results) AS eval_results, "
        "(SELECT COUNT(*) FROM agent_executions) AS executions, (SELECT COUNT(*) FROM workflow_runs) AS workflow_runs, "
        "(SELECT COUNT(*) FROM execution_events) AS events"
    ) or {}
    return {
        "agents_evaluated": len(agent_runs),
        "agents_compliant": sum(1 for r in agent_runs if r.get("compliant")),
        "latest_tests": tests,
        "latest_passed": passed,
        "latest_pass_rate": round(passed / tests, 4) if tests else None,
        "mean_compliance": round(mean(comp), 1) if comp else None,
        "workflow_eval": latest.get("workflow"),
        **totals,
    }


def raw_promptfoo_result(eval_run_id: str) -> dict[str, Any] | None:
    run = eval_run(eval_run_id)
    if not run or not run.get("raw_result_path"):
        return None
    path = config.ROOT / run["raw_result_path"]
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))
