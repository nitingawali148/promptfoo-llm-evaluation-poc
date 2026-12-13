"""SDD Phase 7 - regression evaluation.

Compares a baseline and a current evaluation run of the same agent: per test case
(status and score), per acceptance criterion (status and pass rate), and per run
(pass rate, average score, compliance), together with the agent implementation
version and specification version / content diff.
"""

from __future__ import annotations

import difflib
from typing import Any

from qa_framework import config
from qa_framework.evaluation.promptfoo_runner import implementation_version, run_agent_evaluation
from qa_framework.sdd.spec_loader import load_agent_spec
from qa_framework.storage import db

SCORE_DROP = 0.05
RATE_DROP = 0.05


def _dataset_size(agent_id: str) -> int | None:
    from qa_framework.evaluation import config_builder

    try:
        if agent_id == "workflow":
            return len(config_builder.load_tests([config.EVAL_DATASET_DIR / "workflow_tests.json"]))
        return len(config_builder.load_tests(config_builder.default_dataset_paths(agent_id)))
    except Exception:
        return None


def is_full_run(run: dict[str, Any]) -> bool:
    """A run of the agent's whole default dataset with every assertion (no criterion, dataset or test filter).

    Runs started from a dashboard card or with --metrics only exercise a slice of the spec, so they are
    not a fair regression baseline for a full re-run.
    """
    if db.loads(run.get("metrics_filter_json"), None) or db.loads(run.get("datasets_json"), None):
        return False
    size = _dataset_size(run["agent_id"])
    targets = max(1, len(db.loads(run.get("targets_json"), []) or []))
    return size is None or (run.get("total_tests") or 0) >= size * targets * max(1, run.get("repeat") or 1)


def _target_set(targets_json: Any) -> set[tuple[str, str]]:
    return {(t.get("provider"), t.get("model")) for t in (db.loads(targets_json, []) or []) if isinstance(t, dict)}


def latest_run(
    agent_id: str,
    *,
    before: str | None = None,
    eval_types: tuple[str, ...] = ("agent", "regression"),
    targets_json: Any = None,
    full_only: bool = False,
) -> dict[str, Any] | None:
    """Most recent completed run; optionally only runs with the same targets and/or full-dataset runs."""
    sql = (
        "SELECT * FROM evaluation_runs WHERE agent_id = ? AND status = 'completed' AND eval_type IN ("
        + ",".join("?" for _ in eval_types)
        + ")"
    )
    params: list[Any] = [agent_id, *eval_types]
    if before:
        sql += " AND started_at < ?"
        params.append(before)
    sql += " ORDER BY started_at DESC"
    want = _target_set(targets_json) if targets_json is not None else None
    for run in db.query(sql, params):
        if want is not None and _target_set(run.get("targets_json")) != want:
            continue
        if full_only and not is_full_run(run):
            continue
        return run
    return None


def changed_agents() -> list[str]:
    """Agents whose spec content or implementation changed since their last evaluation."""
    out = []
    for agent_id in config.AGENT_ORDER:
        last = latest_run(agent_id)
        spec = load_agent_spec(agent_id)
        if last is None or last.get("spec_hash") != spec.content_hash or last.get("agent_version") != implementation_version(agent_id):
            out.append(agent_id)
    return out


def _spec_content(spec_id: str, content_hash: str | None) -> str | None:
    if not content_hash:
        return None
    row = db.query_one("SELECT content FROM spec_versions WHERE spec_id = ? AND content_hash = ? ORDER BY id DESC LIMIT 1", [spec_id, content_hash])
    return row["content"] if row else None


def compare_runs(baseline_id: str, current_id: str) -> dict[str, Any]:
    base = db.query_one("SELECT * FROM evaluation_runs WHERE eval_run_id = ?", [baseline_id])
    cur = db.query_one("SELECT * FROM evaluation_runs WHERE eval_run_id = ?", [current_id])
    if not base or not cur:
        raise ValueError("baseline or current evaluation run not found")
    agent_id = cur["agent_id"]
    spec = load_agent_spec(agent_id)

    def labels(run_id, table):
        return {r["provider_label"] for r in db.query(f"SELECT DISTINCT provider_label FROM {table} WHERE eval_run_id = ?", [run_id])}

    # Key rows by (id, provider label) so that a multi-target run does not collapse its targets onto one row.
    # When each run has a single target (the usual case, also across a model switch) match by id alone.
    def keyer(table):
        single = len(labels(baseline_id, table)) <= 1 and len(labels(current_id, table)) <= 1
        return (lambda row, id_key: row[id_key]) if single else (lambda row, id_key: f"{row[id_key]} [{row['provider_label']}]")

    test_key = keyer("evaluation_results")

    def results(run_id):
        rows = db.query(
            "SELECT test_case_id, provider_label, overall_status, overall_score, compliance_score, failure_details FROM evaluation_results "
            "WHERE eval_run_id = ? AND repeat_index = 0",
            [run_id],
        )
        return {test_key(r, "test_case_id"): r for r in rows}

    b_res, c_res = results(baseline_id), results(current_id)
    tests = []
    for tid in sorted(set(b_res) | set(c_res)):
        b, c = b_res.get(tid), c_res.get(tid)
        if b and not c:
            change = "removed"
        elif c and not b:
            change = "new"
        elif c["overall_status"] == "Error" and b["overall_status"] != "Error":
            # A provider/infrastructure error says nothing about the agent's quality: not a regression.
            change = "error"
        elif b["overall_status"] == "Error" and c["overall_status"] != "Error":
            change = "recovered"
        elif b["overall_status"] == "Pass" and c["overall_status"] != "Pass":
            change = "regression"
        elif b["overall_status"] != "Pass" and c["overall_status"] == "Pass":
            change = "fixed"
        elif (c["overall_score"] or 0) - (b["overall_score"] or 0) < -SCORE_DROP:
            change = "score_drop"
        elif (c["overall_score"] or 0) - (b["overall_score"] or 0) > SCORE_DROP:
            change = "score_gain"
        else:
            change = "unchanged"
        tests.append(
            {
                "test_case_id": tid,
                "baseline_status": b and b["overall_status"],
                "current_status": c and c["overall_status"],
                "baseline_score": b and b["overall_score"],
                "current_score": c and c["overall_score"],
                "score_delta": round((c["overall_score"] or 0) - (b["overall_score"] or 0), 4) if b and c else None,
                "change": change,
                "current_failure": c and c["failure_details"],
            }
        )

    ac_key = keyer("ac_results")

    def acs(run_id):
        rows = db.query("SELECT ac_id, provider_label, status, pass_rate, critical, description FROM ac_results WHERE eval_run_id = ?", [run_id])
        return {ac_key(r, "ac_id"): r for r in rows}

    b_ac, c_ac = acs(baseline_id), acs(current_id)
    criteria = []
    for ac_id in sorted(set(b_ac) | set(c_ac)):
        b, c = b_ac.get(ac_id), c_ac.get(ac_id)
        bs, cs = (b or {}).get("status"), (c or {}).get("status")
        if bs == "Met" and cs == "Not met":
            change = "violation_introduced"
        elif bs == "Not met" and cs == "Met":
            change = "violation_resolved"
        else:
            change = "unchanged" if bs == cs else "changed"
        criteria.append(
            {
                "ac_id": ac_id,
                "critical": bool((c or b or {}).get("critical")),
                "baseline_status": bs,
                "current_status": cs,
                "baseline_pass_rate": (b or {}).get("pass_rate"),
                "current_pass_rate": (c or {}).get("pass_rate"),
                "change": change,
            }
        )

    def delta(key):
        if base.get(key) is None or cur.get(key) is None:
            return None
        return round(cur[key] - base[key], 4)

    regressions = [t["test_case_id"] for t in tests if t["change"] == "regression"]
    introduced = [c["ac_id"] for c in criteria if c["change"] == "violation_introduced"]
    errored = [t["test_case_id"] for t in tests if t["change"] == "error"]
    pass_rate_delta = delta("pass_rate")
    compliance_delta = delta("compliance_pct")
    rate_drop = (pass_rate_delta is not None and pass_rate_delta < -RATE_DROP) or (compliance_delta is not None and compliance_delta < -0.1)
    improved = any(t["change"] == "fixed" for t in tests) or any(c["change"] == "violation_resolved" for c in criteria)
    if regressions or introduced:
        verdict = "REGRESSION"
    elif errored:
        # The drop in pass rate (if any) is explained by tests that errored in the current run: re-run before judging.
        verdict = "INCONCLUSIVE"
    elif rate_drop:
        verdict = "REGRESSION"
    else:
        verdict = "IMPROVED" if improved or (pass_rate_delta or 0) > 0 else "NO CHANGE"

    spec_diff = None
    if base.get("spec_hash") != cur.get("spec_hash"):
        a = _spec_content(spec.spec_id, base.get("spec_hash"))
        b = _spec_content(spec.spec_id, cur.get("spec_hash"))
        if a and b:
            spec_diff = "\n".join(
                difflib.unified_diff(a.splitlines(), b.splitlines(), fromfile=f"spec v{base['spec_version']}", tofile=f"spec v{cur['spec_version']}", lineterm="")
            )

    return {
        "agent_id": agent_id,
        "verdict": verdict,
        "baseline": {k: base.get(k) for k in ("eval_run_id", "started_at", "agent_version", "spec_version", "spec_hash", "pass_rate", "avg_score", "compliance_pct", "compliant")},
        "current": {k: cur.get(k) for k in ("eval_run_id", "started_at", "agent_version", "spec_version", "spec_hash", "pass_rate", "avg_score", "compliance_pct", "compliant")},
        "agent_version_changed": base.get("agent_version") != cur.get("agent_version"),
        "spec_version_changed": base.get("spec_version") != cur.get("spec_version") or base.get("spec_hash") != cur.get("spec_hash"),
        "pass_rate_delta": pass_rate_delta,
        "avg_score_delta": delta("avg_score"),
        "compliance_delta": compliance_delta,
        "regressed_tests": regressions,
        "errored_tests": errored,
        "violations_introduced": introduced,
        "violations_resolved": [c["ac_id"] for c in criteria if c["change"] == "violation_resolved"],
        "tests": tests,
        "criteria": criteria,
        "spec_diff": spec_diff,
    }


def run_regression(agent_id: str, baseline_eval_run_id: str | None = None, on_start=None) -> dict[str, Any]:
    """Re-run the agent's existing dataset and compare with the baseline (default: last completed full-dataset run)."""
    baseline = (
        db.query_one("SELECT * FROM evaluation_runs WHERE eval_run_id = ?", [baseline_eval_run_id])
        if baseline_eval_run_id
        else latest_run(agent_id, full_only=True)
    )
    if not baseline:
        return {"agent_id": agent_id, "status": "failed", "error": "no baseline evaluation run found; run `evaluate` first"}
    targets = [(t["provider"], t["model"]) for t in db.loads(baseline.get("targets_json"), [])] or None
    current = run_agent_evaluation(agent_id, targets=targets, eval_type="regression", label=f"regression vs {baseline['eval_run_id']}", on_start=on_start)
    if current.get("status") != "completed":
        return {"agent_id": agent_id, "status": "failed", "error": current.get("error"), "current": current}
    comparison = compare_runs(baseline["eval_run_id"], current["eval_run_id"])
    comparison["status"] = "completed"
    return comparison
