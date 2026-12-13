"""Overview: headline numbers, latest evaluation of every agent, SDD lifecycle and recent activity."""

from __future__ import annotations

import streamlit as st
import ui

from qa_framework import config
from qa_framework.llm.providers import resolve_model
from qa_framework.reporting import charts, data, theme
from qa_framework.sdd.spec_loader import load_all_agent_specs, load_workflow_spec
from qa_framework.sdd.spec_registry import approval_state


@st.cache_data(ttl=30, show_spinner=False)
def _spec_state() -> dict:
    specs = load_all_agent_specs() + [load_workflow_spec()]
    approved = sum(1 for s in specs if approval_state(s)[0])
    acs = sum(len(s.acceptance_criteria) for s in specs)
    return {"specs": len(specs), "approved": approved, "acs": acs}


@st.cache_data(ttl=600, show_spinner=False)
def _promptfoo_version() -> str:
    from qa_framework.evaluation.promptfoo_runner import promptfoo_version

    return promptfoo_version() or "not found"


specs = _spec_state()
kpis = data.overview_kpis()
latest = data.latest_runs_by_agent()
wf = kpis.get("workflow_eval")

ui.setup(
    "AI-Powered Multi-Agent QA Evaluation",
    "Eight LangChain/LangGraph QA agents, specified first (SDD), evaluated by Promptfoo against their acceptance criteria.",
    chips=[f"Default model {':'.join(resolve_model(None, None))}", f"Promptfoo {_promptfoo_version()}", f"Grader {config.GRADER_PROVIDER}"],
)

ui.tiles(
    [
        ("Specs approved", f"{specs['approved']}/{specs['specs']}", f"{specs['acs']} acceptance criteria"),
        ("Agents evaluated", f"{kpis['agents_evaluated']}/{len(config.AGENT_ORDER)}", "latest completed run each"),
        ("Agents compliant", f"{kpis['agents_compliant']}/{kpis['agents_evaluated']}" if kpis["agents_evaluated"] else None, "with their specification"),
        ("Pass rate", ui.pct(kpis["latest_pass_rate"]), f"{kpis['latest_passed']}/{kpis['latest_tests']} tests, latest runs"),
        ("Spec compliance", f"{kpis['mean_compliance']}%" if kpis["mean_compliance"] is not None else None, "mean across agents"),
        ("End-to-end workflow", ui.badge("Compliant" if wf and wf.get("compliant") else ("Non-compliant" if wf else "Not evaluated")), wf["eval_run_id"] if wf else "run it from Agent Evaluation"),
        ("Evaluation runs", kpis["eval_runs"], f"{kpis['eval_results']} result rows"),
        ("Agent executions", kpis["executions"], f"{kpis['workflow_runs']} workflow runs"),
    ]
)

st.markdown("#### SDD lifecycle status")
phase_rows = [
    ("1 · Requirements", "Business, functional and non-functional requirements", "completed"),
    ("2 · Specifications", f"{specs['specs']} specs with acceptance criteria", "completed"),
    ("3 · Review & approval", f"{specs['approved']}/{specs['specs']} approved and unchanged", "completed" if specs["approved"] == specs["specs"] else "draft"),
    ("4 · Agent development", f"{len(config.AGENT_ORDER)} agents implemented from their specs", "completed"),
    ("5 · Promptfoo evaluation", f"{kpis['agents_evaluated']}/{len(config.AGENT_ORDER)} agents evaluated", "completed" if kpis["agents_evaluated"] == len(config.AGENT_ORDER) else "pending"),
    ("6 · Spec validation", f"{kpis['agents_compliant']}/{kpis['agents_evaluated']} agents compliant", ("Compliant" if kpis["agents_compliant"] == kpis["agents_evaluated"] and kpis["agents_evaluated"] else "Non-compliant") if kpis["agents_evaluated"] else "pending"),
    ("7 · Regression", f"{len(data.eval_runs(eval_types=('regression',)))} regression runs", "completed" if data.eval_runs(eval_types=("regression",), limit=1) else "pending"),
]
cols = st.columns(len(phase_rows))
for col, (name, detail, status) in zip(cols, phase_rows):
    col.markdown(f'<div class="qa-card"><h4>{name}</h4><div class="meta">{detail}</div><div style="margin-top:6px">{ui.badge(status)}</div></div>', unsafe_allow_html=True)

c1, c2 = st.columns(2)
with c1:
    ui.chart(charts.pass_rate_by_agent(latest), key="ov_pass")
with c2:
    ui.chart(charts.status_breakdown(latest), key="ov_status")

st.markdown("#### Latest evaluation per agent")
rows = []
for agent_id in config.AGENT_ORDER + ["workflow"]:
    r = latest.get(agent_id)
    rows.append(
        {
            "Agent": data.agent_name(agent_id),
            "Evaluation run": r["eval_run_id"] if r else "not evaluated",
            "Type": r["eval_type"] if r else None,
            "Spec": r.get("spec_version") if r else None,
            "Provider / model": ", ".join(r["targets"]) if r else None,
            "Tests": r.get("total_tests") if r else None,
            "Passed": r.get("passed") if r else None,
            "Failed": r.get("failed") if r else None,
            "Errors": r.get("errors") if r else None,
            "Pass rate": ui.pct(r.get("pass_rate")) if r else None,
            "Compliance": f"{r['compliance_pct']}%" if r and r.get("compliance_pct") is not None else None,
            "Verdict": ("Compliant" if r.get("compliant") else "Non-compliant") if r else "Not evaluated",
        }
    )
ui.table(rows, status_cols=["Verdict"], key="ov_latest")

a, b = st.columns(2)
with a:
    st.markdown("#### Recent evaluation runs")
    recent = data.eval_runs(limit=10)
    ui.table(
        [{"Run": r["eval_run_id"], "Agent": data.agent_name(r["agent_id"]), "Type": r["eval_type"], "Status": r["status"], "Pass rate": ui.pct(r.get("pass_rate"))} for r in recent],
        status_cols=["Status"],
        key="ov_recent",
    )
with b:
    st.markdown("#### Recent workflow runs")
    wfr = data.workflow_runs(10)
    ui.table(
        [{"Run": r["run_id"], "Requirement": r["requirement_id"], "Model": f"{r['llm_provider']}:{r['model']}", "Status": r["status"], "Duration": ui.secs(r.get("duration_ms")), "Source": r["source"]} for r in wfr],
        status_cols=["Status"],
        key="ov_wf",
    )

try:
    _db_label = config.DB_PATH.resolve().relative_to(config.ROOT).as_posix()
except ValueError:  # QA_DB_PATH outside the repository
    _db_label = str(config.DB_PATH)
st.caption("Every number on this page is read from stored agent executions and Promptfoo results in " + _db_label + ". " + theme.status_label("Pass") + " / " + theme.status_label("Fail") + " icons accompany every status colour.")
