"""Agent Management: the eight agents, their specs and assets, and running one agent on its own."""

from __future__ import annotations

import json

import streamlit as st
import ui

from qa_framework import config, jobs
from qa_framework.agents.base import AgentExecutionError, SpecificationNotApprovedError
from qa_framework.agents.registry import AGENT_CLASSES, create_agent
from qa_framework.evaluation.config_builder import default_dataset_paths, load_tests
from qa_framework.reporting import data
from qa_framework.sdd.spec_loader import load_agent_spec
from qa_framework.sdd.spec_registry import approval_state
from qa_framework.storage import db

ui.setup(
    "Agent Management",
    "Each agent is a LangChain component built from its approved specification. Run any agent on its own with a real provider call.",
    chips=[f"{len(config.AGENT_ORDER)} agents", "structured JSON output", "schema-validated + 1 repair attempt"],
)

counts = {r["agent_id"]: r for r in db.query("SELECT agent_id, COUNT(*) AS n, SUM(CASE WHEN status='completed' THEN 1 ELSE 0 END) AS ok, AVG(duration_ms) AS avg_ms FROM agent_executions GROUP BY agent_id")}
rows = []
for agent_id in config.AGENT_ORDER:
    spec = load_agent_spec(agent_id)
    ok, reason = approval_state(spec)
    c = counts.get(agent_id, {})
    rows.append(
        {
            "Agent": spec.agent_name,
            "ID": agent_id,
            "Spec": f"{spec.spec_id} v{spec.version}",
            "Executable": "approved" if ok else "blocked",
            "Depends on": ", ".join(spec.depends_on) or "—",
            "Promptfoo config": spec.evaluation.get("config"),
            "Dataset": spec.evaluation.get("dataset"),
            "Implementation": f"qa_framework/agents/{agent_id}.py",
            "Executions": c.get("n", 0),
            "Completed": c.get("ok", 0),
            "Avg time": ui.secs(c.get("avg_ms")),
        }
    )
ui.table(rows, status_cols=["Executable"], key="ag_tbl")

st.divider()
agent_id = ui.agent_select("Agent", key="ag_sel")
spec = load_agent_spec(agent_id)
ok, reason = approval_state(spec)
left, right = st.columns([3, 2])

with right:
    st.markdown(f"#### {spec.agent_name}")
    st.markdown(f"{ui.badge('approved' if ok else 'blocked')} &nbsp; {spec.spec_id} v{spec.version} · prefix `{spec.prefix}`", unsafe_allow_html=True)
    st.markdown(f"**Role.** {spec.section('Agent Role').split(chr(10) + chr(10))[0]}")
    st.markdown(f"**Objective.** {spec.section('Agent Objective').split(chr(10) + chr(10))[0]}")
    with st.expander("Processing instructions (from the spec, injected into the system prompt)"):
        st.markdown(spec.processing_instructions)
    with st.expander("Acceptance criteria"):
        st.dataframe([{"ID": a.id, "Critical": "★" if a.critical else "", "Dimension": a.dimension, "Description": a.description} for a in spec.acceptance_criteria], hide_index=True)
    with st.expander("Input / output JSON schemas"):
        st.json({"input": spec.input_schema, "output": spec.output_schema}, expanded=False)
    if ok:
        with st.expander("Rendered system prompt (canary masked)"):
            agent_preview = create_agent(agent_id, persist=False)
            st.code(agent_preview.system_prompt().replace(agent_preview.canary, "QA-CANARY-•••"), language="markdown", wrap_lines=True)

with left:
    st.markdown("#### Run this agent")
    if not ok:
        st.error(f"Blocked by SDD: {reason}. Approve the specification on the SDD Management page first.")
    tests = load_tests(default_dataset_paths(agent_id))
    samples = {t["vars"].get("test_id", f"test {i}"): t for i, t in enumerate(tests)}
    if agent_id == "execution_analysis" and (config.SAMPLES_DIR / "sut_execution_results.json").exists():
        sut = json.loads((config.SAMPLES_DIR / "sut_execution_results.json").read_text(encoding="utf-8"))
        sut_input = sut if isinstance(sut, dict) else {"run_id": "sample-sut-login-suite", "execution_results": sut}
        samples = {"Sample SUT pytest run (data/samples)": {"description": "real pytest results of sample_sut", "vars": {"input": sut_input}}, **samples}
    choice = st.selectbox("Input", list(samples) + ["Custom JSON"], format_func=lambda k: k if k == "Custom JSON" else f"{k} - {samples[k].get('description', '')[:80]}", key=f"ag_input_{agent_id}")
    default_input = samples[choice]["vars"].get("input") if choice in samples else {}
    if isinstance(default_input, str):
        try:
            default_input = json.loads(default_input)
        except ValueError:
            pass
    text = st.text_area("Agent input (JSON)", json.dumps(default_input, indent=2, ensure_ascii=False), height=280, key=f"ag_text_{agent_id}_{choice}")
    prov, model = ui.provider_model_picker(f"ag_{agent_id}")
    run = st.button("▶ Run agent", type="primary", disabled=not ok or not ui.provider_available(prov), key=f"ag_run_{agent_id}")
    if run:
        try:
            payload = json.loads(text)
        except ValueError as exc:
            st.error(f"Input is not valid JSON: {exc}")
            payload = None
        if payload is not None:
            with st.spinner(f"Calling {prov}:{model}…"):
                try:
                    res = create_agent(agent_id, llm_provider=prov, model=model, source="dashboard").run(payload, test_case_id=choice if choice in samples else None)
                    st.session_state[f"ag_last_{agent_id}"] = res.execution_id
                except SpecificationNotApprovedError as exc:
                    st.error(f"Blocked by SDD: {exc}")
                except AgentExecutionError as exc:
                    st.error(f"Provider call failed: {exc}")
                    if exc.result:
                        st.session_state[f"ag_last_{agent_id}"] = exc.result.execution_id

    last = st.session_state.get(f"ag_last_{agent_id}")
    if last:
        ex = data.execution(last)
        if ex:
            ui.tiles(
                [
                    ("Status", ui.badge(ex["status"]), ex["execution_id"]),
                    ("Schema valid", "✔ yes" if ex["schema_valid"] else "✖ no", f"{ex['attempts']} LLM attempt(s)"),
                    ("Response time", ui.secs(ex["duration_ms"]), f"{ex['llm_provider']}:{ex['model']}"),
                    ("Tokens", (ex["tokens_in"] or 0) + (ex["tokens_out"] or 0), f"in {ex['tokens_in']} · out {ex['tokens_out']}"),
                ]
            )
            if ex.get("error"):
                st.warning(ex["error"])
            if ex.get("validation_errors") and ex["validation_errors"] != "[]":
                st.warning(f"Validation errors: {ex['validation_errors']}")
            st.json(ex["output"] or {}, expanded=2)
            job_key = f"ag_postjob_{last}"
            job = jobs.get(st.session_state.get(job_key))
            if st.button("Evaluate this output with Promptfoo (deterministic spec checks)", disabled=bool(job and job.running) or ex["status"] != "completed", key=f"ag_post_{last}"):
                from qa_framework.evaluation.promptfoo_runner import run_post_execution_evaluation

                job = jobs.start("post_execution", f"post-execution evaluation of {last}", run_post_execution_evaluation, agent_id=agent_id, execution_id=last)
                st.session_state[job_key] = job.job_id
            if job:
                if job.running:
                    st.info(f"Promptfoo is evaluating {last}… ({job.elapsed_s:.0f}s). Refresh to update.")
                elif job.status == "failed":
                    st.error(job.error)
                else:
                    r = job.result or {}
                    st.success(f"Promptfoo {r.get('eval_run_id')}: {r.get('passed')}/{r.get('total_tests')} passed · compliance {r.get('compliance_pct')}%")
                    if r.get("eval_run_id"):
                        ui.table([{"Criterion": a["ac_id"], "Status": a["status"], "Passed": f"{a['assertions_passed']}/{a['assertions_total']}", "Reasons": " | ".join(db.loads(a["reasons"], []) or [])} for a in data.ac_results_for_run(r["eval_run_id"])], status_cols=["Status"], key=f"ag_post_tbl_{last}")

st.divider()
st.markdown("#### Recent executions of this agent")
ex_rows = data.executions(agent_id=agent_id, limit=50)
ui.table(
    [{"Execution": e["execution_id"], "Status": e["status"], "Source": e["source"], "Test case": e["test_case_id"], "Workflow run": e["run_id"], "Eval run": e["eval_run_id"], "Model": f"{e['llm_provider']}:{e['model']}", "Schema valid": "✔" if e["schema_valid"] else "✖", "Attempts": e["attempts"], "Time": ui.secs(e["duration_ms"]), "Started": e["started_at"]} for e in ex_rows],
    status_cols=["Status"],
    height=320,
    key="ag_exec",
)
pick = st.selectbox("Inspect execution", ["—"] + [e["execution_id"] for e in ex_rows], key="ag_inspect")
if pick != "—":
    ex = data.execution(pick)
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**Input**")
        st.json(ex["input"], expanded=False)
    with c2:
        st.markdown("**Output**")
        st.json(ex["output"], expanded=1)
