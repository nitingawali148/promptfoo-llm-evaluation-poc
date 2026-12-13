"""Regression Testing: re-run agents after spec or implementation changes and compare with a baseline."""

from __future__ import annotations

import streamlit as st
import ui

from qa_framework import config, jobs
from qa_framework.evaluation.regression import changed_agents, compare_runs
from qa_framework.reporting import charts, data, theme

ui.setup(
    "Regression Testing",
    "SDD phase 7: when a specification or an agent implementation changes, re-run its Promptfoo dataset and compare with the previous run - per test and per acceptance criterion.",
    chips=["spec version vs agent version", "test-level & criterion-level deltas", "spec diff"],
)

changed = changed_agents()
if changed:
    st.warning("Changed since their last evaluation (spec hash or implementation version differs): " + ", ".join(ui.agent_label(a) for a in changed))
else:
    st.success("No agent has changed since its last evaluation.")


def _regress(*, agent_ids, baseline, on_start):
    from qa_framework.evaluation.regression import run_regression

    return [run_regression(a, baseline if len(agent_ids) == 1 else None, on_start=on_start) for a in agent_ids]


running = any(j.running for j in jobs.all_jobs())
with st.expander("▶ Run regression", expanded=bool(changed)):
    c1, c2 = st.columns([1, 2])
    scope = c1.radio("Agents", ["One agent", "Changed agents", "All agents"], key="rg_scope")
    if scope == "One agent":
        agents = [ui.agent_select("Agent", key="rg_agent")]
        prior = data.eval_runs(agents[0], ("agent", "regression"), status="completed")
        baseline = c2.selectbox("Baseline run", [r["eval_run_id"] for r in prior] or ["(none)"], format_func=lambda x: next((f"{r['eval_run_id']} · spec v{r['spec_version']} · {ui.pct(r['pass_rate'])} · {r.get('label') or ''}" for r in prior if r["eval_run_id"] == x), x), key="rg_base")
    else:
        agents = changed if scope == "Changed agents" else list(config.AGENT_ORDER)
        baseline = None
        c2.caption("Baseline = each agent's latest completed run.")
    if st.button("Run regression", type="primary", disabled=not agents or running or baseline == "(none)", key="rg_start"):
        job = jobs.start("regression", f"regression of {len(agents)} agent(s)", _regress, agent_ids=agents, baseline=baseline)
        st.session_state["rg_job"] = job.job_id
        st.rerun()
    if running:
        st.info("Another evaluation job is running; wait for it to finish.")


@st.fragment(run_every=3)
def job_panel() -> None:
    job = jobs.get(st.session_state.get("rg_job"))
    if not job:
        return
    state = {"running": "running", "completed": "complete", "failed": "error"}[job.status]
    with st.status(f"{job.description} - {job.status} ({job.elapsed_s:.0f}s)", state=state, expanded=True):
        for rid in job.eval_run_ids:
            run = data.eval_run(rid) or {}
            st.markdown(f"**{rid}** · {ui.agent_label(run.get('agent_id'))} · {run.get('status')} · {data.eval_progress(rid)['executions_recorded']} executions recorded")
        if not job.running:
            for c in job.result or []:
                st.markdown(f"{ui.agent_label(c.get('agent_id'))}: {ui.badge(c.get('verdict') or c.get('status'))} {c.get('error') or ''}", unsafe_allow_html=True)
        if job.error:
            st.error(job.error)
    if not job.running and st.session_state.get("rg_done") != job.job_id:
        st.session_state["rg_done"] = job.job_id
        st.rerun()


job_panel()

st.divider()
st.markdown("### Compare two runs")
agent_id = ui.agent_select("Agent", key="rg_cmp_agent")
runs = data.eval_runs(agent_id, ("agent", "regression"), status="completed")
if len(runs) < 2:
    st.info("This agent needs at least two completed evaluations to compare.")
    ui.chart(charts.run_history(runs), key="rg_hist_1")
    st.stop()
fmt = {r["eval_run_id"]: f"{r['eval_run_id']} · spec v{r['spec_version']} · {r['agent_version']} · {ui.pct(r['pass_rate'])}{' · ' + r['label'] if r.get('label') else ''}" for r in runs}
c1, c2 = st.columns(2)
base_id = c1.selectbox("Baseline", list(fmt), index=1, format_func=fmt.get, key="rg_b")
cur_id = c2.selectbox("Current", list(fmt), index=0, format_func=fmt.get, key="rg_c")
if base_id == cur_id:
    st.warning("Pick two different runs.")
    st.stop()
cmp = compare_runs(base_id, cur_id)
b, c = cmp["baseline"], cmp["current"]


def _delta(v, scale=100.0, unit=" pts"):
    return "—" if v is None else f"{v * scale:+.1f}{unit}"


ui.tiles(
    [
        ("Verdict", ui.badge(cmp["verdict"]), None),
        ("Spec version", f"{b['spec_version']} → {c['spec_version']}", "changed" if cmp["spec_version_changed"] else "unchanged"),
        ("Agent version", f"<span style='font-size:.9rem'>{b['agent_version']} → {c['agent_version']}</span>", "changed" if cmp["agent_version_changed"] else "unchanged"),
        ("Pass rate", f"{ui.pct(b['pass_rate'])} → {ui.pct(c['pass_rate'])}", _delta(cmp["pass_rate_delta"])),
        ("Spec compliance", f"{b['compliance_pct']}% → {c['compliance_pct']}%", _delta(cmp["compliance_delta"], 1.0)),
        ("Regressed tests", len(cmp["regressed_tests"]), ", ".join(cmp["regressed_tests"]) or None),
        ("Errored tests", len(cmp.get("errored_tests", [])), ", ".join(cmp.get("errored_tests", [])) or None),
        ("Violations introduced", len(cmp["violations_introduced"]), ", ".join(cmp["violations_introduced"]) or None),
        ("Violations resolved", len(cmp["violations_resolved"]), ", ".join(cmp["violations_resolved"]) or None),
    ]
)
t1, t2, t3, t4 = st.tabs(["Tests", "Acceptance criteria", "History", "Spec diff"])
CHANGE_STATUS = {"regression": "Fail", "fixed": "Pass", "score_drop": "Error", "score_gain": "Pass", "unchanged": "NO CHANGE", "new": "pending", "removed": "pending", "violation_introduced": "Fail", "violation_resolved": "Pass", "changed": "Error", "error": "Error", "recovered": "pending"}
with t1:
    ui.table(
        [{"Test case": t["test_case_id"], "Change": f"{theme.status_label(CHANGE_STATUS.get(t['change'], 'NO CHANGE'))[:1]} {t['change']}", "Baseline": t["baseline_status"], "Current": t["current_status"], "Score Δ": _delta(t["score_delta"]), "Current failure": t["current_failure"]} for t in cmp["tests"]],
        status_cols=["Baseline", "Current"],
        key="rg_tests",
    )
with t2:
    ui.table(
        [{"Criterion": x["ac_id"], "Critical": "★" if x["critical"] else "", "Change": f"{theme.status_label(CHANGE_STATUS.get(x['change'], 'NO CHANGE'))[:1]} {x['change']}", "Baseline": x["baseline_status"], "Current": x["current_status"], "Baseline pass rate": ui.pct(x["baseline_pass_rate"]), "Current pass rate": ui.pct(x["current_pass_rate"])} for x in cmp["criteria"]],
        status_cols=["Baseline", "Current"],
        key="rg_acs",
    )
with t3:
    ui.chart(charts.run_history(runs, title=f"{ui.agent_label(agent_id)} - evaluation history"), key="rg_hist")
with t4:
    if cmp.get("spec_diff"):
        st.code(cmp["spec_diff"], language="diff")
    elif cmp["spec_version_changed"]:
        st.info("Spec changed but one of the versions is not in the version history.")
    else:
        st.info("Same specification in both runs.")
