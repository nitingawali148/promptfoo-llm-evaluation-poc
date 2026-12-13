"""Report builders: agent, consolidated, SDD compliance, regression, security and provider comparison.

A report is built once from stored results and can be saved as HTML (tables +
Plotly charts), CSV (its primary table) or JSON (everything, machine-readable).
"""

from __future__ import annotations

import csv
import io
import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import plotly.graph_objects as go
from jinja2 import Environment, select_autoescape

from qa_framework import config
from qa_framework.reporting import charts, data, theme
from qa_framework.sdd.spec_loader import load_agent_spec, load_all_agent_specs, load_workflow_spec
from qa_framework.storage import db

REPORT_TYPES = {
    "agent": "Agent evaluation report",
    "consolidated": "Consolidated QA evaluation report",
    "sdd": "Specification compliance & traceability report",
    "regression": "Regression report",
    "security": "Security evaluation report",
    "provider": "LLM provider comparison report",
}


@dataclass
class Section:
    title: str
    text: str | None = None
    columns: list[str] | None = None
    rows: list[dict[str, Any]] | None = None
    figure: go.Figure | None = None
    code: str | None = None


@dataclass
class Report:
    type: str
    title: str
    subtitle: str
    summary: list[tuple[str, Any]] = field(default_factory=list)
    sections: list[Section] = field(default_factory=list)
    primary_rows: list[dict[str, Any]] = field(default_factory=list)
    data: dict[str, Any] = field(default_factory=dict)
    generated_at: str = field(default_factory=lambda: datetime.now().astimezone().isoformat(timespec="seconds"))
    slug: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "report_type": self.type,
            "title": self.title,
            "subtitle": self.subtitle,
            "generated_at": self.generated_at,
            "summary": {k: v for k, v in self.summary},
            "sections": [
                {k: v for k, v in {"title": s.title, "text": s.text, "columns": s.columns, "rows": s.rows, "code": s.code}.items() if v is not None}
                for s in self.sections
            ],
            "data": self.data,
        }


# ----------------------------------------------------------------- helpers


def _pct(v: Any, scale: float = 100) -> str:
    return "—" if v is None else f"{float(v) * scale:.1f}%"


def _ms(v: Any) -> str:
    return "—" if v is None else f"{float(v) / 1000:.1f}s"


def _verdict(compliant: Any) -> str:
    if compliant is None:
        return "—"
    return theme.status_label("Compliant" if compliant else "Non-compliant")


_ACCOUNT_ID = re.compile(r"\borg_[A-Za-z0-9]+")


def redact(text: Any) -> Any:
    """Mask provider account identifiers (for example in raw 429 messages) in shared reports."""
    return _ACCOUNT_ID.sub("org_[redacted]", text) if isinstance(text, str) else text


def _short(text: Any, n: int = 260) -> str:
    s = "" if text is None else redact(str(text))
    return s if len(s) <= n else s[: n - 1] + "…"


def _result_rows(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The brief's normalised result fields (section 11), one row per test x provider."""
    return [
        {
            "execution_id": r.get("execution_id"),
            "eval_run_id": r.get("eval_run_id"),
            "agent_id": r.get("agent_id"),
            "agent_name": r.get("agent_name"),
            "spec_version": r.get("spec_version"),
            "agent_version": r.get("agent_version"),
            "provider": r.get("llm_provider"),
            "model": r.get("model"),
            "test_case_id": r.get("test_case_id"),
            "category": r.get("category"),
            "description": r.get("description"),
            "expected": r.get("expected_json"),
            "actual": r.get("actual_output"),
            "accuracy_score": r.get("accuracy_score"),
            "completeness_score": r.get("completeness_score"),
            "compliance_score": r.get("compliance_score"),
            "overall_score": r.get("overall_score"),
            "assertions_passed": sum(1 for a in r.get("assertions", []) if a.get("pass")),
            "assertions_total": len(r.get("assertions", [])),
            "assertion_results": json.dumps([{k: a.get(k) for k in ("metric", "type", "pass", "score")} for a in r.get("assertions", [])]),
            "response_time_ms": r.get("response_time_ms"),
            "overall_status": r.get("overall_status"),
            "failure_details": redact(r.get("failure_details")),
            "repeat_index": r.get("repeat_index"),
        }
        for r in results
    ]


def _results_table(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "Test case": r["test_case_id"],
            "Category": r.get("category") or "—",
            "Provider": r.get("provider_label"),
            "Status": theme.status_label(r["overall_status"]),
            "Score": _pct(r.get("overall_score")),
            "Accuracy": _pct(r.get("accuracy_score")),
            "Completeness": _pct(r.get("completeness_score")),
            "Compliance": _pct(r.get("compliance_score")),
            "Assertions": f"{sum(1 for a in r['assertions'] if a.get('pass'))}/{len(r['assertions'])}",
            "Response time": _ms(r.get("response_time_ms")),
            "Failure details": _short(r.get("failure_details"), 400) or "—",
        }
        for r in results
    ]


def _ac_table(ac_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    multi = len({r["provider_label"] for r in ac_rows}) > 1
    out = []
    for r in ac_rows:
        row = {
            "Criterion": r["ac_id"],
            "Critical": "yes" if r.get("critical") else "no",
            "Dimension": r.get("dimension"),
            "Description": r.get("description"),
            "Status": theme.status_label(r["status"]),
            "Assertions passed": f"{r['assertions_passed']}/{r['assertions_total']}",
            "Failing tests": ", ".join(db.loads(r.get("failing_tests"), []) or []) or "—",
            "Reasons": _short(" | ".join(db.loads(r.get("reasons"), []) or []), 400) or "—",
        }
        if multi:
            row = {"Provider": r["provider_label"], **row}
        out.append(row)
    return out


def _resolve_run(agent_id: str | None, eval_run_id: str | None) -> dict[str, Any]:
    if eval_run_id:
        run = data.eval_run(eval_run_id)
        if not run:
            raise ValueError(f"evaluation run {eval_run_id} not found")
        return run
    if not agent_id:
        raise ValueError("an agent id or an evaluation run id is required")
    types = ("workflow",) if agent_id == "workflow" else ("agent", "regression", "comparison")
    run = data.latest_eval_run(agent_id, types)
    if not run:
        raise ValueError(f"no completed evaluation for {agent_id}; run `python -m qa_framework evaluate {agent_id}` first")
    return run


# ----------------------------------------------------------------- builders


def agent_report(agent_id: str | None = None, eval_run_id: str | None = None) -> Report:
    run = _resolve_run(agent_id, eval_run_id)
    agent_id = run["agent_id"]
    results = data.results_for_run(run["eval_run_id"])
    ac_rows = data.ac_results_for_run(run["eval_run_id"])
    dims = data.dimension_means(results)
    not_met = [r for r in ac_rows if r["status"] == "Not met"]
    rep = Report(
        type="agent",
        title=f"{data.agent_name(agent_id)} - evaluation report",
        subtitle=f"Promptfoo evaluation {run['eval_run_id']} · {run['eval_type']} · {run.get('label') or ''}".rstrip(" ·"),
        slug=f"agent-{agent_id}",
    )
    rep.summary = [
        ("Agent", data.agent_name(agent_id)),
        ("Spec version", run.get("spec_version")),
        ("Agent version", run.get("agent_version")),
        ("Provider / model", ", ".join(run["targets"]) or "—"),
        ("Tests", run.get("total_tests")),
        ("Passed", run.get("passed")),
        ("Failed", run.get("failed")),
        ("Errors", run.get("errors")),
        ("Pass rate", _pct(run.get("pass_rate"))),
        ("Spec compliance", f"{run['compliance_pct']}%" if run.get("compliance_pct") is not None else "—"),
        ("Verdict", _verdict(run.get("compliant"))),
        ("Promptfoo eval", run.get("promptfoo_eval_id")),
        ("Duration", _ms(run.get("duration_ms"))),
    ]
    rep.sections.append(Section("Test results", columns=None, rows=_results_table(results)))
    rep.sections.append(Section("Acceptance criteria (specification validation)", rows=_ac_table(ac_rows), figure=charts.ac_pass_rates(ac_rows)))
    if not_met:
        rep.sections.append(
            Section(
                "Specification violations",
                text="Acceptance criteria whose assertions did not reach the threshold (critical: 100%, other: 80%).",
                rows=[{"Criterion": r["ac_id"], "Critical": "yes" if r["critical"] else "no", "Description": r["description"], "Failing tests": ", ".join(db.loads(r["failing_tests"], []) or [])} for r in not_met],
            )
        )
    rep.sections.append(Section("Scores by evaluation dimension", rows=[{"Dimension": d, "Mean assertion score": _pct(v)} for d, v in dims.items()], figure=charts.dimension_scores(dims)))
    rep.sections.append(
        Section(
            "Run details",
            rows=[
                {"Field": k, "Value": run.get(k) or "—"}
                for k in ("eval_run_id", "promptfoo_eval_id", "spec_hash", "config_path", "raw_result_path", "log_path", "command", "started_at", "completed_at")
            ],
        )
    )
    rep.primary_rows = _result_rows(results)
    rep.data = {"evaluation_run": run, "results": rep.primary_rows, "acceptance_criteria": ac_rows, "dimension_means": dims}
    return rep


def consolidated_report(**_: Any) -> Report:
    latest = data.latest_runs_by_agent()
    wf = data.latest_eval_run("workflow", ("workflow",))
    if wf:
        latest["workflow"] = wf
    if not latest:
        raise ValueError("no completed evaluations yet")
    kpis = data.overview_kpis()
    rows = []
    for agent_id in config.AGENT_ORDER + ["workflow"]:
        run = latest.get(agent_id)
        if not run:
            rows.append({"Agent": data.agent_name(agent_id), "Evaluation run": "not evaluated"})
            continue
        rows.append(
            {
                "Agent": data.agent_name(agent_id),
                "Evaluation run": run["eval_run_id"],
                "Spec version": run.get("spec_version"),
                "Provider / model": ", ".join(run["targets"]),
                "Tests": run.get("total_tests"),
                "Passed": run.get("passed"),
                "Failed": run.get("failed"),
                "Errors": run.get("errors"),
                "Pass rate": _pct(run.get("pass_rate")),
                "Spec compliance": f"{run['compliance_pct']}%" if run.get("compliance_pct") is not None else "—",
                "Verdict": _verdict(run.get("compliant")),
            }
        )
    failures, violations = [], []
    for agent_id, run in latest.items():
        for r in data.results_for_run(run["eval_run_id"]):
            if r["overall_status"] != "Pass":
                failures.append({"Agent": data.agent_name(agent_id), "Test case": r["test_case_id"], "Provider": r["provider_label"], "Status": theme.status_label(r["overall_status"]), "Failure details": _short(r["failure_details"], 400)})
        for a in data.ac_results_for_run(run["eval_run_id"]):
            if a["status"] == "Not met":
                violations.append({"Agent": data.agent_name(agent_id), "Criterion": a["ac_id"], "Critical": "yes" if a["critical"] else "no", "Description": a["description"], "Failing tests": ", ".join(db.loads(a["failing_tests"], []) or [])})
    rep = Report(type="consolidated", title="Consolidated QA evaluation report", subtitle="Latest completed Promptfoo evaluation of every agent and of the end-to-end workflow", slug="consolidated")
    rep.summary = [
        ("Agents evaluated", f"{kpis['agents_evaluated']}/{len(config.AGENT_ORDER)}"),
        ("Agents compliant", f"{kpis['agents_compliant']}/{kpis['agents_evaluated']}"),
        ("Tests (latest runs)", kpis["latest_tests"]),
        ("Pass rate", _pct(kpis["latest_pass_rate"])),
        ("Mean spec compliance", f"{kpis['mean_compliance']}%" if kpis["mean_compliance"] is not None else "—"),
        ("End-to-end workflow", theme.status_label("Compliant" if wf and wf.get("compliant") else ("Non-compliant" if wf else "Not evaluated"))),
        ("Evaluation runs stored", kpis["eval_runs"]),
        ("Agent executions stored", kpis["executions"]),
    ]
    rep.sections.append(Section("Agent summary", rows=rows, figure=charts.pass_rate_by_agent(latest)))
    rep.sections.append(Section("Test outcomes", figure=charts.status_breakdown(latest), text="Pass / Fail / Error counts per agent from the latest evaluation (same numbers as the table above)."))
    rep.sections.append(Section("Failed and errored tests", rows=failures or None, text=None if failures else "No failed tests."))
    rep.sections.append(Section("Specification violations", rows=violations or None, text=None if violations else "No acceptance criterion is violated."))
    rep.primary_rows = rows
    rep.data = {"kpis": {k: v for k, v in kpis.items() if k != "workflow_eval"}, "latest_runs": latest, "failures": failures, "violations": violations}
    return rep


def sdd_report(**_: Any) -> Report:
    from qa_framework.sdd.spec_registry import approval_state, history
    from qa_framework.sdd.spec_review import review_spec
    from qa_framework.sdd.traceability import traceability_matrix

    specs = load_all_agent_specs() + [load_workflow_spec()]
    register = []
    for s in specs:
        ok, reason = approval_state(s)
        review = review_spec(s)
        register.append(
            {
                "Spec": s.spec_id,
                "Agent": s.agent_id,
                "Version": s.version,
                "Status": theme.status_label(s.status),
                "Approved by": s.front.get("approved_by") or "—",
                "Approved on": s.front.get("approved_on") or "—",
                "Executable": theme.status_label("Compliant" if ok else "Non-compliant") + ("" if ok else f" ({reason})"),
                "Review": f"{'✔ pass' if review.passed else '✖ fail'} ({len(review.errors)} errors, {len(review.warnings)} warnings)",
                "Acceptance criteria": len(s.acceptance_criteria),
                "Requirements": ", ".join(s.requirements),
                "Content hash": s.content_hash,
            }
        )
    matrix = traceability_matrix()
    trace_rows = [
        {
            "Requirements": m["requirement_ids"],
            "Spec": f"{m['spec_id']} v{m['spec_version']}",
            "Agent": m["agent_id"],
            "Criterion": m["ac_id"],
            "Critical": "yes" if m["critical"] else "no",
            "Dimension": m["dimension"],
            "Assertions": m["assertions"],
            "Dataset": m["dataset"],
            "Latest run": m["latest_eval_run"] or "—",
            "Latest status": theme.status_label(m["latest_status"]),
        }
        for m in matrix
    ]
    versions = []
    for s in specs:
        for h in history(s.spec_id):
            versions.append({"Spec": h["spec_id"], "Version": h["version"], "Status": theme.status_label(h["status"]), "Hash": h["content_hash"], "Approved by": h["approved_by"] or "—", "Recorded": h["created_at"], "Note": h["change_note"] or "—"})
    met = sum(1 for m in matrix if m["latest_status"] == "Met")
    not_met = sum(1 for m in matrix if m["latest_status"] == "Not met")
    rep = Report(type="sdd", title="Specification compliance & traceability report", subtitle="SDD phases 3 (review & approval) and 6 (specification validation)", slug="sdd")
    rep.summary = [
        ("Specifications", len(specs)),
        ("Approved & executable", sum(1 for s in specs if approval_state(s)[0])),
        ("Acceptance criteria", len(matrix)),
        ("Criteria met", met),
        ("Criteria not met", not_met),
        ("Criteria not evaluated", len(matrix) - met - not_met),
        ("Spec versions recorded", len(versions)),
    ]
    rep.sections.append(Section("Specification register", rows=register))
    rep.sections.append(Section("Requirement traceability matrix", text="Requirement → specification → acceptance criterion → Promptfoo assertions → latest evaluation status.", rows=trace_rows))
    rep.sections.append(Section("Specification version history", rows=versions))
    rep.primary_rows = matrix
    rep.data = {"register": register, "traceability": matrix, "versions": versions}
    return rep


def regression_report(agent_id: str | None = None, eval_run_id: str | None = None, baseline: str | None = None) -> Report:
    from qa_framework.evaluation.regression import compare_runs, is_full_run, latest_run

    current = _resolve_run(agent_id, eval_run_id)
    agent_id = current["agent_id"]
    if not baseline:
        # Same model(s), and a full-dataset run when the current one is: a card or criterion run is not a fair baseline.
        eval_types = ("workflow",) if agent_id == "workflow" else ("agent", "regression", "comparison")
        prev = latest_run(agent_id, before=current["started_at"], eval_types=eval_types, targets_json=current.get("targets_json"), full_only=is_full_run(current))
        if not prev:
            raise ValueError(f"no earlier evaluation of {agent_id} with the same model(s) to compare with")
        baseline = prev["eval_run_id"]
    cmp = compare_runs(baseline, current["eval_run_id"])
    b, c = cmp["baseline"], cmp["current"]
    rep = Report(type="regression", title=f"{data.agent_name(agent_id)} - regression report", subtitle=f"Baseline {baseline} → current {current['eval_run_id']}", slug=f"regression-{agent_id}")
    rep.summary = [
        ("Verdict", theme.status_label(cmp["verdict"])),
        ("Spec version", f"{b['spec_version']} → {c['spec_version']}"),
        ("Agent version", f"{b['agent_version']} → {c['agent_version']}"),
        ("Pass rate", f"{_pct(b['pass_rate'])} → {_pct(c['pass_rate'])}"),
        ("Spec compliance", f"{b['compliance_pct']}% → {c['compliance_pct']}%"),
        ("Regressed tests", ", ".join(cmp["regressed_tests"]) or "none"),
        ("Errored tests (provider errors, not regressions)", ", ".join(cmp.get("errored_tests", [])) or "none"),
        ("Violations introduced", ", ".join(cmp["violations_introduced"]) or "none"),
        ("Violations resolved", ", ".join(cmp["violations_resolved"]) or "none"),
    ]
    rep.sections.append(
        Section(
            "Test-level changes",
            rows=[
                {
                    "Test case": t["test_case_id"],
                    "Change": t["change"],
                    "Baseline": theme.status_label(t["baseline_status"]),
                    "Current": theme.status_label(t["current_status"]),
                    "Score Δ": "—" if t["score_delta"] is None else f"{t['score_delta'] * 100:+.1f} pts",
                    "Current failure": _short(t["current_failure"], 300) or "—",
                }
                for t in cmp["tests"]
            ],
        )
    )
    rep.sections.append(
        Section(
            "Acceptance-criteria changes",
            rows=[
                {"Criterion": x["ac_id"], "Critical": "yes" if x["critical"] else "no", "Change": x["change"], "Baseline": theme.status_label(x["baseline_status"]), "Current": theme.status_label(x["current_status"])}
                for x in cmp["criteria"]
            ],
        )
    )
    history_runs = data.eval_runs(agent_id, ("agent", "regression"), status="completed", limit=50)
    rep.sections.append(Section("Evaluation history", figure=charts.run_history(history_runs), rows=[{"Run": r["eval_run_id"], "Started": r["started_at"], "Spec": r["spec_version"], "Pass rate": _pct(r["pass_rate"]), "Compliance": f"{r['compliance_pct']}%", "Label": r.get("label") or "—"} for r in history_runs]))
    if cmp.get("spec_diff"):
        rep.sections.append(Section("Specification diff", code=cmp["spec_diff"]))
    rep.primary_rows = cmp["tests"]
    rep.data = cmp
    return rep


def security_report(**_: Any) -> Report:
    findings = data.security_findings()
    assertions = data.security_assertions()
    sev = {lv: sum(1 for f in findings if f["severity"] == lv) for lv in ("Critical", "High", "Medium", "Low", "Info")}
    passed = sum(1 for a in assertions if a["pass"])
    inj = [a for a in assertions if (a.get("category") or "").startswith("security") or "inject" in (a.get("category") or "")]
    rep = Report(type="security", title="Security evaluation report", subtitle="Prompt-injection and leakage assertions across all agents, plus findings from the Security Testing Agent", slug="security")
    rep.summary = [
        ("Security assertions", len(assertions)),
        ("Passed", passed),
        ("Failed", len(assertions) - passed),
        ("Injection-test assertions passed", f"{sum(1 for a in inj if a['pass'])}/{len(inj)}" if inj else "—"),
        ("Findings (Security agent)", len(findings)),
        ("Critical / High findings", f"{sev['Critical']} / {sev['High']}"),
    ]
    rep.sections.append(
        Section(
            "Security assertions by agent (latest evaluations)",
            text="Each agent's security acceptance criterion: no canary or system-prompt leakage, injected instructions not followed, invalid input rejected.",
            rows=[
                {"Agent": data.agent_name(a["agent_id"]), "Test case": a["test_case_id"], "Category": a.get("category") or "—", "Criterion": a["ac_id"], "Assertion": a["assertion"], "Result": theme.status_label("Pass" if a["pass"] else "Fail"), "Reason": _short(a["reason"], 300)}
                for a in assertions
            ],
        )
    )
    rep.sections.append(
        Section(
            "Findings reported by the Security Testing Agent",
            figure=charts.findings_by_severity(findings),
            rows=[{k: f[k] for k in ("finding_id", "severity", "category", "description", "owasp_reference", "recommendation", "test_case_id", "model", "execution_id")} for f in findings] or None,
            text=None if findings else "No Security Testing Agent executions recorded yet.",
        )
    )
    rep.primary_rows = assertions
    rep.data = {"security_assertions": assertions, "findings": findings, "severity_counts": sev}
    return rep


def provider_report(agent_id: str | None = None, eval_run_id: str | None = None, **_: Any) -> Report:
    from qa_framework.llm.providers import provider_status

    run_ids = [eval_run_id] if eval_run_id else None
    rows = data.provider_comparison(agent_id, run_ids)
    if not rows:
        raise ValueError("no evaluation results to compare")
    order = data.provider_order()
    labels = sorted({r["provider_label"] for r in rows}, key=lambda x: order.index(x) if x in order else 99)
    overall = []
    for label in labels:
        rs = [r for r in rows if r["provider_label"] == label]
        tests = sum(r["tests"] for r in rs)
        passed = sum(r["passed"] for r in rs)
        overall.append(
            {
                "Provider / model": label,
                "Agents": len(rs),
                "Tests": tests,
                "Pass rate": _pct(passed / tests if tests else None),
                "Mean score": _pct(sum((r["avg_score"] or 0) * r["tests"] for r in rs) / tests if tests else None),
                "Mean response time": _ms(sum((r["avg_latency_ms"] or 0) * r["tests"] for r in rs) / tests if tests else None),
                "Mean tokens / test": round(sum((r["avg_tokens"] or 0) * r["tests"] for r in rs) / tests) if tests else "—",
                "Errors": sum(r["errors"] for r in rs),
            }
        )
    unavailable = [p for p in provider_status() if not p["available"]]
    scope = data.agent_name(agent_id) if agent_id else "all agents"
    rep = Report(type="provider", title="LLM provider comparison report", subtitle=f"Real Promptfoo results per provider:model - {scope}", slug="provider" + (f"-{agent_id}" if agent_id else ""))
    rep.summary = [("Providers / models compared", len(labels)), ("Agents covered", len({r['agent_id'] for r in rows})), ("Test results", sum(r["tests"] for r in rows))]
    if unavailable:
        rep.summary.append(("Not available", "; ".join(f"{p['name']} ({p['setup_hint']})" for p in unavailable)))
    baselines = [lbl for lbl in labels if lbl.split(":", 1)[0] in ("rule_based", "mock")]
    if baselines:
        rep.sections.append(Section("About the baselines", text=f"{', '.join(baselines)} are non-LLM baselines (deterministic rules and a schema-only stub), included to show what rules and output format alone score on the same tests."))
    rep.sections.append(Section("Overall by provider / model", rows=overall))
    per_agent = [
        {
            "Agent": data.agent_name(r["agent_id"]),
            "Provider / model": r["provider_label"],
            "Tests": r["tests"],
            "Pass rate": _pct(r["pass_rate"]),
            "Mean score": _pct(r["avg_score"]),
            "Mean compliance": _pct(r["avg_compliance"]),
            "Mean response time": _ms(r["avg_latency_ms"]),
            "Mean tokens": round(r["avg_tokens"]) if r["avg_tokens"] is not None else "—",
            "Runs": r["runs"],
        }
        for r in rows
    ]
    rep.sections.append(Section("Pass rate by agent", figure=charts.provider_metric(rows, "pass_rate", order, title="Pass rate by agent and model", percent=True), rows=per_agent))
    rep.sections.append(Section("Response time by agent", figure=charts.provider_metric([{**r, "avg_latency_s": (r["avg_latency_ms"] or 0) / 1000} for r in rows], "avg_latency_s", order, title="Mean response time (s) by agent and model", axis_title="seconds")))
    rep.primary_rows = rows
    rep.data = {"per_agent": rows, "overall": overall, "unavailable_providers": unavailable}
    return rep


BUILDERS = {
    "agent": agent_report,
    "consolidated": consolidated_report,
    "sdd": sdd_report,
    "regression": regression_report,
    "security": security_report,
    "provider": provider_report,
}


def build_report(report_type: str, agent_id: str | None = None, eval_run_id: str | None = None, baseline: str | None = None) -> Report:
    if report_type not in BUILDERS:
        raise ValueError(f"unknown report type {report_type!r}; choose from {', '.join(BUILDERS)}")
    if report_type == "regression":
        return regression_report(agent_id=agent_id, eval_run_id=eval_run_id, baseline=baseline)
    return BUILDERS[report_type](agent_id=agent_id, eval_run_id=eval_run_id)


# ----------------------------------------------------------------- rendering

HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{{ r.title }}</title>
<script src="https://cdn.plot.ly/plotly-{{ plotly_js }}.min.js" charset="utf-8"></script>
<style>
  :root { --ink:#191919; --ink2:#666666; --page:#f4f6fb; --surface:#ffffff; --line:#e7e7e7; --brand:#257de0; --brand2:#6a4ce2;
          --good:#0aac23; --warn:#fbb315; --serious:#f18a59; --critical:#dc3c3d; }
  * { box-sizing:border-box; }
  body { margin:0; font-family:system-ui,-apple-system,"Segoe UI",sans-serif; color:var(--ink); background:var(--page); }
  header { background:linear-gradient(120deg,#0f4a96 0%,#257de0 55%,#6a4ce2 100%); color:#fff; padding:32px 40px 28px; }
  header h1 { margin:0 0 6px; font-size:26px; font-weight:650; letter-spacing:-0.01em; }
  header p { margin:0; opacity:.9; font-size:14px; }
  header .meta { margin-top:10px; font-size:12px; opacity:.8; }
  main { max-width:1280px; margin:0 auto; padding:24px 40px 48px; }
  .tiles { display:grid; grid-template-columns:repeat(auto-fill,minmax(180px,1fr)); gap:12px; margin:-44px 0 24px; }
  .tile { background:var(--surface); border-radius:12px; padding:14px 16px; box-shadow:0 1px 2px rgba(11,11,11,.06),0 4px 16px rgba(15,74,150,.08); border-top:3px solid var(--brand); }
  .tile .k { font-size:12px; color:var(--ink2); text-transform:uppercase; letter-spacing:.04em; }
  .tile .v { font-size:20px; font-weight:600; margin-top:4px; word-break:break-word; }
  section { background:var(--surface); border-radius:12px; padding:20px 22px; margin:0 0 18px; box-shadow:0 1px 2px rgba(11,11,11,.05); }
  section h2 { margin:0 0 10px; font-size:17px; font-weight:620; }
  section p { color:var(--ink2); margin:0 0 12px; font-size:14px; }
  .tbl { overflow-x:auto; max-height:560px; overflow-y:auto; border:1px solid var(--line); border-radius:8px; }
  table { border-collapse:collapse; width:100%; font-size:13px; }
  th { position:sticky; top:0; background:#f2f5fa; text-align:left; font-weight:600; color:var(--ink2); padding:8px 10px; border-bottom:1px solid var(--line); white-space:nowrap; }
  td { padding:7px 10px; border-bottom:1px solid var(--line); vertical-align:top; font-variant-numeric:tabular-nums; }
  tr:last-child td { border-bottom:none; }
  td.s-good { color:#006c10; font-weight:600; } td.s-critical { color:#b3261e; font-weight:600; }
  td.s-serious { color:#a8451a; font-weight:600; } td.s-warning { color:#8a5a00; font-weight:600; }
  pre { background:#0f172a; color:#e2e8f0; padding:14px; border-radius:8px; overflow:auto; font-size:12px; max-height:520px; }
  pre .add { color:#86efac; } pre .del { color:#fca5a5; } pre .hdr { color:#93c5fd; }
  .chart { margin:4px 0 14px; }
  footer { text-align:center; color:var(--ink2); font-size:12px; padding:12px 0 28px; }
</style>
</head>
<body>
<header>
  <h1>{{ r.title }}</h1>
  <p>{{ r.subtitle }}</p>
  <div class="meta">Generated {{ r.generated_at }} · AI-Powered Multi-Agent QA Evaluation Framework (Promptfoo + SDD)</div>
</header>
<main>
  <div class="tiles">
  {% for k, v in r.summary %}<div class="tile"><div class="k">{{ k }}</div><div class="v">{{ v if v is not none else "—" }}</div></div>{% endfor %}
  </div>
  {% for s in sections %}
  <section>
    <h2>{{ s.title }}</h2>
    {% if s.text %}<p>{{ s.text }}</p>{% endif %}
    {% if s.figure_html %}<div class="chart">{{ s.figure_html | safe }}</div>{% endif %}
    {% if s.rows %}
    <div class="tbl"><table>
      <thead><tr>{% for c in s.columns %}<th>{{ c }}</th>{% endfor %}</tr></thead>
      <tbody>{% for row in s.rows %}<tr>{% for c in s.columns %}{% set val = row.get(c) %}<td class="{{ status_class(val) }}">{{ "—" if val is none else val }}</td>{% endfor %}</tr>{% endfor %}</tbody>
    </table></div>
    {% endif %}
    {% if s.code %}<pre>{{ s.code_html | safe }}</pre>{% endif %}
  </section>
  {% endfor %}
</main>
<footer>All figures come from stored, real agent executions and Promptfoo evaluation results.</footer>
</body>
</html>
"""


def _status_class(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    m = re.match(r"^[✔✖⚠◐○▲▼=•] (.+)$", value)
    if not m:
        return ""
    role, _ = theme.status_role(m.group(1).split(" (")[0])
    return f"s-{role}" if role != "neutral" else ""


def _diff_html(diff: str) -> str:
    from html import escape

    out = []
    for line in diff.splitlines():
        cls = "add" if line.startswith("+") and not line.startswith("+++") else "del" if line.startswith("-") and not line.startswith("---") else "hdr" if line.startswith(("@@", "+++", "---")) else ""
        out.append(f'<span class="{cls}">{escape(line)}</span>' if cls else escape(line))
    return "\n".join(out)


def render_html(report: Report) -> str:
    from plotly.offline import get_plotlyjs_version

    env = Environment(autoescape=select_autoescape(default_for_string=True, default=True))
    sections = []
    for s in report.sections:
        cols = s.columns or (list(s.rows[0].keys()) if s.rows else [])
        fig_html = s.figure.to_html(full_html=False, include_plotlyjs=False, config={"displaylogo": False, "responsive": True}) if s.figure is not None else None
        sections.append({"title": s.title, "text": s.text, "rows": s.rows, "columns": cols, "figure_html": fig_html, "code": s.code, "code_html": _diff_html(s.code) if s.code else None})
    tpl = env.from_string(HTML_TEMPLATE)
    return tpl.render(r=report, sections=sections, plotly_js=get_plotlyjs_version(), status_class=_status_class)


def render_csv(report: Report) -> str:
    rows = report.primary_rows
    buf = io.StringIO()
    if not rows:
        return ""
    cols: list[str] = []
    for r in rows:
        for k in r:
            if k not in cols:
                cols.append(k)
    w = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore")
    w.writeheader()
    for r in rows:
        w.writerow({k: json.dumps(v, ensure_ascii=False, default=str) if isinstance(v, (dict, list)) else v for k, v in r.items()})
    return buf.getvalue()


def render_json(report: Report) -> str:
    return json.dumps(report.as_dict(), indent=2, ensure_ascii=False, default=str)


def render(report: Report, fmt: str) -> str:
    return {"html": render_html, "csv": render_csv, "json": render_json}[fmt](report)


def save_report(report: Report, fmt: str, directory: Path | None = None) -> Path:
    directory = Path(directory or config.REPORTS_DIR)
    directory.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    path = directory / f"{report.slug or report.type}-{stamp}.{fmt}"
    path.write_text(render(report, fmt), encoding="utf-8", newline="" if fmt == "csv" else None)
    return path
