"""Live Monitoring: start the LangGraph workflow and watch its real execution events."""

from __future__ import annotations

import html
import json
import tempfile
from pathlib import Path

import streamlit as st
import ui

from qa_framework import config
from qa_framework.reporting import charts, data, theme
from qa_framework.workflow.graph import graph_mermaid, resolve_selection
from qa_framework.workflow.runner import is_running, start_workflow_thread

ui.setup(
    "Live Agent Monitoring",
    "Start the LangGraph workflow and follow each node as it runs. Every status below comes from events the graph records while it executes.",
    chips=["LangGraph StateGraph", "conditional routing", "retries + dependency blocking", "optional Promptfoo check after each agent"],
)

EVENT_STATUS = {
    "node_started": "running",
    "agent_retry": "running",
    "agent_completed": "completed",
    "agent_failed": "failed",
    "node_skipped": "skipped",
    "node_blocked": "blocked",
    "evaluation_started": "evaluating",
}

with st.expander("▶ Start a workflow run", expanded="mon_run" not in st.session_state):
    c1, c2 = st.columns(2)
    with c1:
        req_src = st.radio("Requirement", ["Sample: login (data/samples/login_requirement.json)", "Custom"], key="mon_req_src")
        if req_src.startswith("Sample"):
            payload = json.loads((config.SAMPLES_DIR / "login_requirement.json").read_text(encoding="utf-8"))
            st.json(payload, expanded=False)
        else:
            rid = st.text_input("Requirement ID", "APP-REQ-200", key="mon_rid")
            rtext = st.text_area("Requirement text", height=140, key="mon_rtext", placeholder="Describe the requirement in natural language…")
            payload = {"requirement_id": rid, "requirement_text": rtext}
    with c2:
        ex_src = st.radio(
            "Test execution results (enable Execution & Defect Analysis)",
            ["None - route around execution analysis", "Sample SUT results (data/samples/sut_execution_results.json)", "Run the sample SUT pytest suite now", "Upload JUnit XML", "Upload execution-results JSON"],
            key="mon_ex_src",
        )
        execution_results = None
        if ex_src.startswith("Sample SUT"):
            execution_results = json.loads((config.SAMPLES_DIR / "sut_execution_results.json").read_text(encoding="utf-8"))
        elif ex_src.startswith("Upload JUnit"):
            up = st.file_uploader("JUnit XML", type=["xml"], key="mon_junit")
            if up:
                from qa_framework.integrations.junit import junit_to_execution_results

                with tempfile.NamedTemporaryFile(delete=False, suffix=".xml") as fh:
                    fh.write(up.getvalue())
                execution_results = junit_to_execution_results(Path(fh.name), payload.get("requirement_id"))
                st.caption(f"{len(execution_results)} test results parsed")
        elif ex_src.startswith("Upload execution"):
            up = st.file_uploader("JSON list of results", type=["json"], key="mon_exjson")
            if up:
                execution_results = json.loads(up.getvalue().decode("utf-8"))
        if execution_results is not None:
            st.caption(f"{len(execution_results)} execution results will be passed to the workflow.")
    agents_sel = st.multiselect("Agents to run (empty = all; hard dependencies are added automatically)", config.AGENT_ORDER, format_func=ui.agent_label, key="mon_agents")
    if agents_sel:
        st.caption("Will run: " + " → ".join(ui.agent_label(a) for a in resolve_selection(agents_sel)))
    prov, model = ui.provider_model_picker("mon")
    evaluate = st.checkbox("Run a Promptfoo post-execution evaluation after each agent (deterministic spec checks on the real output)", key="mon_eval")
    busy = any(is_running(r) for r in st.session_state.get("mon_started", []))
    if st.button("Start workflow", type="primary", disabled=busy or not ui.provider_available(prov) or not payload.get("requirement_text"), key="mon_start"):
        if ex_src.startswith("Run the sample"):
            from qa_framework.integrations.sample_sut import run_sample_suite

            with st.spinner("Running pytest on sample_sut…"):
                execution_results, _ = run_sample_suite(payload.get("requirement_id") or "APP-REQ-101")
        if execution_results is not None:
            payload = {**payload, "execution_results": execution_results}
        run_id = start_workflow_thread(payload, selected_agents=agents_sel or None, llm_provider=prov, model=model, evaluate_after_each=evaluate, source="dashboard")
        st.session_state["mon_run"] = run_id
        st.session_state.setdefault("mon_started", []).append(run_id)
        st.rerun()
    if busy:
        st.info("A workflow started from this session is still running.")

runs = data.workflow_runs(50)
if not runs:
    st.info("No workflow runs yet.")
    st.stop()
run_ids = [r["run_id"] for r in runs]
default_run = st.session_state.get("mon_run") if st.session_state.get("mon_run") in run_ids else run_ids[0]
sel = st.selectbox(
    "Workflow run",
    run_ids,
    index=run_ids.index(default_run),
    format_func=lambda rid: next(f"{r['run_id']} · {r['requirement_id']} · {r['status']} · {r['llm_provider']}:{r['model']}" for r in runs if r["run_id"] == rid),
    key="mon_sel",
)


def _agent_states(events: list[dict]) -> dict[str, dict]:
    states = {a: {"status": "pending", "message": "", "eval": None} for a in config.AGENT_ORDER}
    for e in events:
        a = e.get("agent_id")
        if a not in states:
            continue
        if e["event_type"] in EVENT_STATUS:
            states[a]["status"] = EVENT_STATUS[e["event_type"]]
            states[a]["message"] = e.get("message") or ""
        if e["event_type"] == "evaluation_completed":
            states[a]["status"] = "completed"
            states[a]["eval"] = e.get("payload") or {}
            states[a]["message"] = e.get("message") or ""
        if e["event_type"] == "evaluation_failed":
            states[a]["status"] = "completed"
            states[a]["message"] = "evaluation failed: " + (e.get("message") or "")
    return states


@st.fragment(run_every=2)
def monitor(run_id: str) -> None:
    run = data.workflow_run(run_id)
    if not run:
        return
    events = data.events(run_id)
    states = _agent_states(events)
    resolved = json.loads(run.get("resolved_agents") or "[]")
    live = run["status"] == "running"
    done = sum(1 for a in resolved if states[a]["status"] in ("completed", "failed", "skipped", "blocked"))
    ui.tiles(
        [
            ("Run status", ui.badge(run["status"]), run_id),
            ("Agents finished", f"{done}/{len(resolved)}", "selected + dependencies"),
            ("Model", f"<span style='font-size:1rem'>{html.escape(run['llm_provider'])}:{html.escape(run['model'])}</span>", None),
            ("Duration", ui.secs(run["duration_ms"]) if run.get("duration_ms") else "running…" if live else "—", run["started_at"][:19]),
            ("Events", len(events), "recorded by the graph"),
        ]
    )
    if live and resolved:
        st.progress(done / len(resolved), text=f"{done} of {len(resolved)} agents finished")

    cards = []
    for a in config.AGENT_ORDER:
        s = states[a]
        status = s["status"] if a in resolved else "skipped"
        msg = s["message"] if a in resolved else "not selected"
        ev = s["eval"]
        ev_html = ""
        if ev:  # the event message already carries the Promptfoo summary; add the verdict badge only
            ev_html = f"<div class='m'>{ui.badge('Compliant' if ev.get('compliant') else 'Non-compliant')} {html.escape(str(ev.get('eval_run_id') or ''))}</div>"
        color = theme.status_color(status) if status != "running" and status != "evaluating" else theme.CATEGORICAL[0]
        cards.append(f"<div class='qa-agent' style='--st:{color}'><div class='n'>{html.escape(ui.agent_label(a))}</div><div class='s'>{ui.badge(status)}</div><div class='m'>{html.escape(msg[:140])}</div>{ev_html}</div>")
    st.markdown(f"<div class='qa-agents'>{''.join(cards)}</div>", unsafe_allow_html=True)

    c1, c2 = st.columns([1, 1])
    with c1:
        ui.chart(charts.workflow_timeline(data.executions(run_id=run_id)), key=f"mon_tl_{run_id}_{len(events)}")
    with c2:
        st.markdown("**Event stream**")
        st.dataframe(
            [{"Time": e["ts"][11:23], "Event": e["event_type"], "Agent": e.get("agent_id") or "—", "Status": theme.status_label(e.get("status")) if e.get("status") else "—", "Message": e.get("message")} for e in reversed(events)],
            hide_index=True,
            height=360,
        )
    if not live and st.session_state.get("mon_last_done") != run_id and run_id in st.session_state.get("mon_started", []):
        st.session_state["mon_last_done"] = run_id
        st.rerun(scope="app")


monitor(sel)

run = data.workflow_run(sel)
if run and run["status"] != "running":
    fs = run["final_state"] or {}
    st.markdown("### Run outcome")
    t1, t2, t3, t4 = st.tabs(["Agent outputs", "Skips & errors", "Post-execution evaluations", "Workflow graph"])
    with t1:
        outs = fs.get("outputs") or {}
        if outs:
            pick = st.selectbox("Agent output", [a for a in config.AGENT_ORDER if a in outs], format_func=ui.agent_label, key="mon_out")
            st.caption(f"Execution {(fs.get('execution_ids') or {}).get(pick)}")
            st.json(outs[pick], expanded=2)
        else:
            st.info("No agent outputs recorded.")
    with t2:
        ui.table([{"Agent": ui.agent_label(a), "Status": s, "Reason": (fs.get("skip_reasons") or {}).get(a, "")} for a, s in (fs.get("statuses") or {}).items()], status_cols=["Status"], key="mon_status_tbl")
        if fs.get("errors"):
            st.markdown("**Errors**")
            st.json(fs["errors"])
        if run.get("error"):
            st.error(run["error"])
    with t3:
        evals = fs.get("evaluations") or {}
        if evals:
            ui.table([{"Agent": ui.agent_label(a), "Eval run": e.get("eval_run_id"), "Status": e.get("status"), "Pass rate": ui.pct(e.get("pass_rate")), "Compliance": e.get("compliance_pct"), "Violations": "; ".join(e.get("spec_violations") or [])} for a, e in evals.items()], status_cols=["Status"], key="mon_eval_tbl")
        else:
            st.info("Post-execution evaluation was not enabled for this run.")
    with t4:
        st.code(graph_mermaid(), language="text")
        st.caption("Mermaid source of the compiled LangGraph (paste into any Mermaid viewer).")
