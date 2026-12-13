"""Model Comparison: run the same agent datasets on several provider:model targets and compare real results."""

from __future__ import annotations

import pandas as pd
import streamlit as st
import ui

from qa_framework import config, jobs
from qa_framework.reporting import charts, data, theme

ui.setup(
    "Model Comparison",
    "One Promptfoo evaluation with several providers: identical tests and assertions, so pass rate, score, latency and token use are directly comparable.",
    chips=["Groq · Gemini · NVIDIA NIM · Ollama", "rule-based and mock baselines", "same dataset, same assertions"],
)

statuses = ui._provider_status()
missing = [p for p in statuses if not p["available"]]
if missing:
    st.info("Not available: " + "; ".join(f"**{p['name']}** ({p['setup_hint']})" for p in missing) + ".")

with st.expander("Providers and models", expanded=False):
    st.caption("Every provider the agents can run on, with the full model list each one reports. Only chat models can run agents. "
               "The rule-based and mock baselines are not LLMs: they show what deterministic rules and a content-free, schema-valid answer score on the same tests.")
    ui.model_catalogue()


def _compare(*, agent_ids, targets, label, on_start):
    from qa_framework.evaluation.promptfoo_runner import run_agent_evaluation

    return [run_agent_evaluation(a, targets=targets, eval_type="comparison", label=label, on_start=on_start) for a in agent_ids]


running = next((j for j in jobs.all_jobs("comparison") if j.running), None) or next((j for j in jobs.all_jobs("evaluation") if j.running), None)
with st.expander("▶ New comparison", expanded=not data.comparison_runs()):
    c1, c2 = st.columns([1, 2])
    scope = c1.radio("Agents", ["One agent", "All agents"], key="cmp_scope")
    agents = [ui.agent_select("Agent", key="cmp_agent")] if scope == "One agent" else list(config.AGENT_ORDER)
    with c2:
        targets = ui.target_picker("cmp_targets", "Provider:model targets (2 or more)")
    label = st.text_input("Run label", placeholder="e.g. all providers", key="cmp_label")
    llm_targets = [t for t in targets if t[0] not in ("rule_based", "mock")]
    if len(llm_targets) * len(agents) > 8:
        st.caption(f"ⓘ {len(llm_targets)} LLM target(s) × {len(agents)} agent(s): every test runs once per target, and the cloud providers' free tiers have per-minute and per-day limits.")
    if st.button("Run comparison", type="primary", disabled=len(targets) < 2 or running is not None, key="cmp_start"):
        job = jobs.start("comparison", f"{len(agents)} agent(s) × {len(targets)} models", _compare, agent_ids=agents, targets=targets, label=label or None)
        st.session_state["cmp_job"] = job.job_id
        st.rerun()
    if running:
        st.info(f"Busy: {running.description} ({running.elapsed_s:.0f}s). Evaluations run one at a time to respect provider rate limits.")


@st.fragment(run_every=3)
def job_panel() -> None:
    job = jobs.get(st.session_state.get("cmp_job"))
    if not job:
        return
    state = {"running": "running", "completed": "complete", "failed": "error"}[job.status]
    with st.status(f"Comparison {job.description} - {job.status} ({job.elapsed_s:.0f}s)", state=state, expanded=job.running):
        for rid in job.eval_run_ids:
            run = data.eval_run(rid) or {}
            prog = data.eval_progress(rid)
            st.markdown(f"**{rid}** · {ui.agent_label(run.get('agent_id'))} · {run.get('status')} · {prog['executions_recorded']} agent executions recorded")
        if job.error:
            st.error(job.error)
    if not job.running and st.session_state.get("cmp_done") != job.job_id:
        st.session_state["cmp_done"] = job.job_id
        st.rerun()


job_panel()

st.divider()
st.markdown("### Results")
comp_runs = data.comparison_runs()
c1, c2 = st.columns([1, 2])
source = c1.radio("Data", ["Comparison runs only", "All stored evaluation results"], key="cmp_src", help="Comparison runs evaluate every model on identical tests in the same run.")
agent_filter = c2.selectbox("Agent", ["all"] + list(config.AGENT_ORDER), format_func=lambda a: "All agents" if a == "all" else ui.agent_label(a), key="cmp_af")
run_ids = [r["eval_run_id"] for r in comp_runs if agent_filter in ("all", r["agent_id"])] if source.startswith("Comparison") else None
if source.startswith("Comparison") and not run_ids:
    st.info("No comparison runs yet for this selection - start one above, or switch to all stored results.")
    st.stop()
rows = data.provider_comparison(None if agent_filter == "all" else agent_filter, run_ids)
order = data.provider_order()
labels = [p for p in order if any(r["provider_label"] == p for r in rows)]

overall = []
for label in labels:
    rs = [r for r in rows if r["provider_label"] == label]
    tests = sum(r["tests"] for r in rs)
    overall.append(
        {
            "Provider / model": label,
            "Agents": len(rs),
            "Tests": tests,
            "Pass rate": ui.pct(sum(r["passed"] for r in rs) / tests if tests else None),
            "Mean score": ui.pct(sum((r["avg_score"] or 0) * r["tests"] for r in rs) / tests if tests else None),
            "Mean response time": ui.secs(sum((r["avg_latency_ms"] or 0) * r["tests"] for r in rs) / tests if tests else None),
            "Mean tokens / test": round(sum((r["avg_tokens"] or 0) * r["tests"] for r in rs) / tests) if tests else None,
            "Errors": sum(r["errors"] for r in rs),
        }
    )
colors = theme.series_colors(labels, order)
legend = " ".join(f"<span style='display:inline-flex;align-items:center;gap:6px;margin-right:14px'><span style='width:12px;height:12px;border-radius:3px;background:{colors[l]};display:inline-block'></span>{l}</span>" for l in labels)
st.markdown(legend, unsafe_allow_html=True)
ui.table(overall, key="cmp_overall")

g1, g2 = st.columns(2)
with g1:
    ui.chart(charts.provider_metric(rows, "pass_rate", order, title="Pass rate by agent", percent=True), key="cmp_pr")
with g2:
    ui.chart(charts.provider_metric(rows, "avg_score", order, title="Mean assertion score by agent", percent=True), key="cmp_sc")
g3, g4 = st.columns(2)
with g3:
    ui.chart(charts.provider_metric([{**r, "lat_s": (r["avg_latency_ms"] or 0) / 1000} for r in rows], "lat_s", order, title="Mean response time (s)", axis_title="seconds"), key="cmp_lat")
with g4:
    ui.chart(charts.provider_metric(rows, "avg_tokens", order, title="Mean tokens per test", axis_title="tokens"), key="cmp_tok")

with st.expander("Per agent × model table"):
    ui.table([{"Agent": ui.agent_label(r["agent_id"]), "Provider / model": r["provider_label"], "Tests": r["tests"], "Pass rate": ui.pct(r["pass_rate"]), "Mean score": ui.pct(r["avg_score"]), "Compliance": ui.pct(r["avg_compliance"]), "Time": ui.secs(r["avg_latency_ms"]), "Tokens": round(r["avg_tokens"] or 0), "Runs": r["runs"]} for r in rows], key="cmp_detail")

if comp_runs:
    st.markdown("#### Test-by-test matrix of a comparison run")
    rid = st.selectbox("Comparison run", [r["eval_run_id"] for r in comp_runs], format_func=lambda x: next(f"{r['eval_run_id']} · {ui.agent_label(r['agent_id'])} · {', '.join(r['targets'])}" for r in comp_runs if r["eval_run_id"] == x), key="cmp_matrix_run")
    res = data.results_for_run(rid)
    if res:
        df = pd.DataFrame([{"Test case": r["test_case_id"], "Model": r["provider_label"], "Result": f"{theme.status_label(r['overall_status'])} ({ui.pct(r['overall_score'])})"} for r in res if r["repeat_index"] == 0])
        st.dataframe(df.pivot_table(index="Test case", columns="Model", values="Result", aggfunc="first"), width="stretch")
        acs = data.ac_results_for_run(rid)
        st.markdown("Acceptance criteria by model")
        dfa = pd.DataFrame([{"Criterion": a["ac_id"] + (" ★" if a["critical"] else ""), "Model": a["provider_label"], "Status": theme.status_label(a["status"])} for a in acs])
        if not dfa.empty:
            st.dataframe(dfa.pivot_table(index="Criterion", columns="Model", values="Status", aggfunc="first"), width="stretch")
