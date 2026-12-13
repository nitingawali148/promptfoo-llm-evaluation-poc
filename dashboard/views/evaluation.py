"""Agent Evaluation: run real Promptfoo evaluations and inspect their results."""

from __future__ import annotations

import json

import streamlit as st
import ui

from qa_framework import config, jobs
from qa_framework.evaluation.config_builder import available_datasets, default_dataset_paths, load_tests
from qa_framework.reporting import charts, data
from qa_framework.sdd.spec_loader import DIMENSIONS, load_agent_spec, load_workflow_spec
from qa_framework.storage import db

ui.setup(
    "Agent Evaluation",
    "Runs the Promptfoo CLI against the real agents through a custom Python provider. Deterministic assertions (schema, contains/regex, Python) plus LLM rubrics, mapped to acceptance criteria.",
    chips=["promptfoo eval", "custom Python provider → real agent", "assertion metric = acceptance criterion"],
)

WORKFLOW = "workflow"


def _evaluate_many(*, agent_ids, target, datasets, categories, metrics, test_ids, repeat, label, on_start):
    """Run one Promptfoo evaluation per selected agent (sequentially - respects provider rate limits)."""
    from qa_framework.evaluation.promptfoo_runner import run_agent_evaluation, run_workflow_evaluation

    out = []
    for agent_id in agent_ids:
        if agent_id == WORKFLOW:
            out.append(run_workflow_evaluation(targets=[target], test_ids=test_ids.get(WORKFLOW), label=label, on_start=on_start))
        else:
            out.append(
                run_agent_evaluation(
                    agent_id,
                    targets=[target],
                    datasets=datasets.get(agent_id),
                    categories=categories or None,
                    metrics=metrics or None,
                    test_ids=test_ids.get(agent_id),
                    repeat=repeat,
                    label=label,
                    on_start=on_start,
                )
            )
    return out


running_job = next((j for j in jobs.all_jobs("evaluation") if j.running), None)

with st.expander("▶ New evaluation", expanded=running_job is None):
    options = list(config.AGENT_ORDER) + [WORKFLOW]
    mode = st.segmented_control("Scope", ["One agent", "Selected agents", "All agents", "End-to-end workflow"], default="One agent", key="ev_mode")
    if mode == "One agent":
        selected = [ui.agent_select("Agent", key="ev_one")]
    elif mode == "Selected agents":
        selected = st.multiselect("Agents", config.AGENT_ORDER, default=config.AGENT_ORDER[:2], format_func=ui.agent_label, key="ev_multi")
    elif mode == "All agents":
        selected = list(config.AGENT_ORDER)
    else:
        selected = [WORKFLOW]

    prov, model = ui.provider_model_picker("ev")
    datasets: dict[str, list[str]] = {}
    test_ids: dict[str, list[str]] = {}
    categories: list[str] = []
    metrics: list[str] = []
    expected: dict[str, int] = {}

    if len(selected) == 1 and selected[0] != WORKFLOW:
        agent_id = selected[0]
        spec = load_agent_spec(agent_id)
        ds_opts = available_datasets(agent_id)
        ds = st.multiselect("Datasets", ds_opts, default=ds_opts[:1], key=f"ev_ds_{agent_id}")
        datasets[agent_id] = ds
        tests = load_tests([config.ROOT / d for d in ds]) if ds else []
        cats = sorted({(t.get("metadata") or {}).get("category", "uncategorised") for t in tests})
        c1, c2 = st.columns(2)
        categories = c1.multiselect("Test categories", cats, key=f"ev_cat_{agent_id}", help="empty = all")
        metrics = c2.multiselect("Evaluation metrics (criteria or dimensions)", [a.id for a in spec.acceptance_criteria] + [d for d in DIMENSIONS if any(a.dimension == d for a in spec.acceptance_criteria)], key=f"ev_met_{agent_id}", help="empty = every assertion")
        pool = [t for t in tests if not categories or (t.get("metadata") or {}).get("category") in categories]
        ids = st.multiselect("Test cases", [t["vars"]["test_id"] for t in pool], key=f"ev_ids_{agent_id}", help="empty = all in the selected categories")
        test_ids[agent_id] = ids
        expected[agent_id] = len(ids) if ids else len(pool)
    elif selected == [WORKFLOW]:
        wf_tests = load_tests([config.EVAL_DATASET_DIR / "workflow_tests.json"])
        ids = st.multiselect("Workflow test cases", [t["vars"]["test_id"] for t in wf_tests], key="ev_wf_ids", help="empty = all; each test runs the full LangGraph workflow")
        test_ids[WORKFLOW] = ids
        expected[WORKFLOW] = len(ids) if ids else len(wf_tests)
        st.caption(f"Spec {load_workflow_spec().spec_id}: each test executes the LangGraph workflow end to end with real agent calls - expect several minutes.")
    else:
        for a in selected:
            expected[a] = len(load_tests(default_dataset_paths(a)))
        st.caption("Each selected agent runs its full default dataset, one Promptfoo evaluation per agent.")

    c1, c2 = st.columns([1, 3])
    repeat = c1.number_input("Repeat (consistency)", 1, 5, 1, key="ev_repeat", disabled=selected == [WORKFLOW])
    label = c2.text_input("Run label", placeholder="e.g. baseline, after spec v1.1.0", key="ev_label")
    total = sum(expected.values()) * int(repeat)
    st.caption(f"{len(selected)} evaluation run(s) · about {total} provider calls to {prov}:{model} plus grader calls for LLM rubrics.")
    start = st.button("Run Promptfoo evaluation", type="primary", disabled=not selected or running_job is not None or not ui.provider_available(prov), key="ev_start")
    if start:
        job = jobs.start(
            "evaluation",
            f"{', '.join(ui.agent_label(a) for a in selected)} on {prov}:{model}",
            _evaluate_many,
            agent_ids=selected,
            target=(prov, model),
            datasets=datasets,
            categories=categories,
            metrics=metrics,
            test_ids=test_ids,
            repeat=int(repeat),
            label=label or None,
        )
        st.session_state["ev_job"] = job.job_id
        st.session_state["ev_expected"] = {**expected, "_repeat": int(repeat)}
        st.rerun()
    if running_job:
        st.info("An evaluation is already running - wait for it to finish (provider rate limits).")


@st.fragment(run_every=3)
def progress_panel() -> None:
    job = jobs.get(st.session_state.get("ev_job")) or next(iter(jobs.all_jobs("evaluation")), None)
    if not job:
        return
    exp = st.session_state.get("ev_expected", {})
    state = {"running": "running", "completed": "complete", "failed": "error"}[job.status]
    with st.status(f"{job.description} - {job.status} ({job.elapsed_s:.0f}s)", state=state, expanded=job.running):
        for rid in job.eval_run_ids:
            run = data.eval_run(rid) or {}
            prog = data.eval_progress(rid)
            want = exp.get(run.get("agent_id"))
            want = want * exp.get("_repeat", 1) if want else None
            line = f"**{rid}** · {ui.agent_label(run.get('agent_id'))} · {run.get('status')} · {prog['executions_recorded']}{'/' + str(want) if want else ''} agent executions recorded"
            if run.get("status") == "completed":
                line += f" · pass rate {ui.pct(run.get('pass_rate'))} · compliance {run.get('compliance_pct')}%"
            st.markdown(line)
            if run.get("status") == "running" and want:
                st.progress(min(prog["executions_recorded"] / want, 1.0))
            if run.get("log_path") and (config.ROOT / run["log_path"]).exists():
                tail = (config.ROOT / run["log_path"]).read_text(encoding="utf-8", errors="replace").splitlines()[-8:]
                if tail:
                    st.code("\n".join(tail), language="text")
        if job.status == "failed":
            st.error(job.error)
    if not job.running and st.session_state.get("ev_job_done") != job.job_id:
        st.session_state["ev_job_done"] = job.job_id
        st.rerun()


progress_panel()

st.divider()
st.markdown("### Results")
runs = data.eval_runs(limit=300)
if not runs:
    st.info("No evaluation runs yet.")
    st.stop()
f1, f2 = st.columns([1, 3])
agent_filter = f1.selectbox("Agent", ["all"] + list(config.AGENT_ORDER) + [WORKFLOW], format_func=lambda a: "All agents" if a == "all" else ui.agent_label(a), key="ev_res_agent")
shown = [r for r in runs if agent_filter == "all" or r["agent_id"] == agent_filter]
if not shown:
    st.info("No runs for this agent yet.")
    st.stop()
run_id = f2.selectbox(
    "Evaluation run",
    [r["eval_run_id"] for r in shown],
    format_func=lambda rid: next(f"{r['eval_run_id']} · {ui.agent_label(r['agent_id'])} · {r['eval_type']} · {r['status']}{' · ' + r['label'] if r.get('label') else ''}" for r in shown if r["eval_run_id"] == rid),
    key="ev_res_run",
)
run = data.eval_run(run_id)
if run["status"] != "completed":
    st.warning(f"Run status: {run['status']}. {run.get('error') or ''}")
    st.stop()

results = data.results_for_run(run_id)
acs = data.ac_results_for_run(run_id)
dims = data.dimension_means(results)
ui.tiles(
    [
        ("Verdict", ui.badge("Compliant" if run["compliant"] else "Non-compliant"), f"spec v{run['spec_version']}"),
        ("Pass rate", ui.pct(run["pass_rate"]), f"{run['passed']}/{run['total_tests']} tests · {run['failed']} failed · {run['errors']} errors"),
        ("Spec compliance", f"{run['compliance_pct']}%", "AC assertions passed"),
        ("Mean score", ui.pct(run["avg_score"]), "all assertions"),
        ("Provider / model", "<span style='font-size:.95rem'>" + "<br>".join(run["targets"]) + "</span>", None),
        ("Duration", ui.secs(run["duration_ms"]), run.get("promptfoo_eval_id")),
    ]
)

t1, t2, t3, t4 = st.tabs(["Test results", "Acceptance criteria", "Dimensions", "Raw Promptfoo output & config"])
with t1:
    ui.table(
        [
            {
                "Test case": r["test_case_id"],
                "Category": r["category"],
                "Provider": r["provider_label"],
                "Status": r["overall_status"],
                "Score": ui.pct(r["overall_score"]),
                "Accuracy": ui.pct(r["accuracy_score"]),
                "Completeness": ui.pct(r["completeness_score"]),
                "Compliance": ui.pct(r["compliance_score"]),
                "Assertions": f"{sum(1 for a in r['assertions'] if a.get('pass'))}/{len(r['assertions'])}",
                "Time": ui.secs(r["response_time_ms"]),
                "Failure details": r["failure_details"],
            }
            for r in results
        ],
        status_cols=["Status"],
        key="ev_res_tbl",
    )
    pick = st.selectbox("Inspect test", [f"{r['test_case_id']} · {r['provider_label']} · #{r['repeat_index']}" for r in results], key="ev_inspect")
    r = results[[f"{x['test_case_id']} · {x['provider_label']} · #{x['repeat_index']}" for x in results].index(pick)]
    st.markdown(f"**{r['test_case_id']}** {ui.badge(r['overall_status'])} &nbsp; {r.get('description') or ''}", unsafe_allow_html=True)
    ui.table(
        [{"Criterion": a.get("metric"), "Dimension": a.get("dimension"), "Assertion": a.get("type"), "Result": "Pass" if a.get("pass") else "Fail", "Score": a.get("score"), "Reason": a.get("reason")} for a in r["assertions"]],
        status_cols=["Result"],
        key="ev_assert_tbl",
    )
    c1, c2, c3 = st.columns(3)
    with c1:
        st.markdown("**Input**")
        st.json(db.loads(r["input_json"], r["input_json"]), expanded=False)
    with c2:
        st.markdown("**Expected**")
        st.json(db.loads(r["expected_json"], {}) or {}, expanded=False)
    with c3:
        st.markdown("**Actual agent output**")
        st.json(db.loads(r["actual_output"], r["actual_output"]), expanded=1)
    st.caption(f"Execution {r['execution_id']} · agent {r['agent_version']} · spec v{r['spec_version']}")
with t2:
    ui.chart(charts.ac_pass_rates(acs), key="ev_ac_chart")
    ui.table(
        [{"Provider": a["provider_label"], "Criterion": a["ac_id"], "Critical": "★" if a["critical"] else "", "Dimension": a["dimension"], "Status": a["status"], "Passed": f"{a['assertions_passed']}/{a['assertions_total']}", "Failing tests": ", ".join(db.loads(a["failing_tests"], []) or []), "Reasons": " | ".join(db.loads(a["reasons"], []) or [])} for a in acs],
        status_cols=["Status"],
        key="ev_ac_tbl",
    )
with t3:
    ui.chart(charts.dimension_scores(dims), key="ev_dim_chart")
    ui.table([{"Dimension": d, "Mean assertion score": ui.pct(v)} for d, v in dims.items()], key="ev_dim_tbl")
with t4:
    st.markdown(f"Command: `{run.get('command')}`")
    raw_path = config.ROOT / run["raw_result_path"] if run.get("raw_result_path") else None
    cfg_path = config.ROOT / run["config_path"] if run.get("config_path") else None
    c1, c2 = st.columns(2)
    if raw_path and raw_path.exists():
        c1.download_button("Download raw Promptfoo JSON", raw_path.read_bytes(), file_name=raw_path.name, mime="application/json")
        raw = json.loads(raw_path.read_text(encoding="utf-8"))
        st.json({"evalId": raw.get("evalId"), "stats": (raw.get("results") or {}).get("stats")}, expanded=True)
    if cfg_path and cfg_path.exists():
        c2.download_button("Download Promptfoo config used", cfg_path.read_bytes(), file_name=f"{run_id}-promptfooconfig.yaml")
        with st.expander("Promptfoo config used for this run"):
            st.code(cfg_path.read_text(encoding="utf-8"), language="yaml")
    if run.get("log_path") and (config.ROOT / run["log_path"]).exists():
        with st.expander("Promptfoo CLI log"):
            st.code((config.ROOT / run["log_path"]).read_text(encoding="utf-8", errors="replace")[-20000:], language="text")
