"""Reports: build any report from stored results and download it as HTML, CSV or JSON."""

from __future__ import annotations

from datetime import datetime

import streamlit as st
import ui

from qa_framework import config
from qa_framework.reporting import data
from qa_framework.reporting.reports import REPORT_TYPES, build_report, render, save_report

ui.setup(
    "Reports",
    "Agent, consolidated, SDD compliance, regression, security and provider-comparison reports, built from stored results.",
    chips=["HTML (tables + interactive charts)", "CSV (primary table)", "JSON (complete)"],
)

c1, c2, c3 = st.columns([1.2, 1, 1.5])
rtype = c1.selectbox("Report type", list(REPORT_TYPES), format_func=REPORT_TYPES.get, key="rp_type")
agent_id = eval_run_id = baseline = None
if rtype in ("agent", "regression", "provider"):
    with c2:
        opts = (["all"] if rtype == "provider" else []) + list(config.AGENT_ORDER) + (["workflow"] if rtype == "agent" else [])
        agent_id = st.selectbox("Agent", opts, format_func=lambda a: "All agents" if a == "all" else ui.agent_label(a), key="rp_agent")
        agent_id = None if agent_id == "all" else agent_id
    with c3:
        if agent_id:
            types = ("workflow",) if agent_id == "workflow" else (("agent", "regression") if rtype == "regression" else ("agent", "regression", "comparison", "post_execution"))
            runs = data.eval_runs(agent_id, types, status="completed")
            if runs:
                fmt = {r["eval_run_id"]: f"{r['eval_run_id']} · {r['eval_type']} · spec v{r['spec_version']}{' · ' + r['label'] if r.get('label') else ''}" for r in runs}
                eval_run_id = st.selectbox("Evaluation run" if rtype != "regression" else "Current run", list(fmt), format_func=fmt.get, key="rp_run")
                if rtype == "regression":
                    rest = [r for r in fmt if r != eval_run_id]
                    baseline = st.selectbox("Baseline run", ["(previous run)"] + rest, format_func=lambda x: fmt.get(x, x), key="rp_base")
                    baseline = None if baseline == "(previous run)" else baseline
            else:
                st.caption("No completed runs for this agent.")

try:
    report = build_report(rtype, agent_id=agent_id, eval_run_id=eval_run_id, baseline=baseline)
except ValueError as exc:
    st.warning(f"Cannot build this report yet: {exc}")
    st.stop()

stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
base = f"{report.slug or report.type}-{stamp}"
d1, d2, d3, d4 = st.columns(4)
d1.download_button("⬇ HTML report", render(report, "html"), file_name=f"{base}.html", mime="text/html", type="primary")
d2.download_button("⬇ CSV", render(report, "csv"), file_name=f"{base}.csv", mime="text/csv")
d3.download_button("⬇ JSON", render(report, "json"), file_name=f"{base}.json", mime="application/json")
if d4.button("Save all to results/reports"):
    paths = [save_report(report, f) for f in ("html", "csv", "json")]
    st.success("Saved: " + ", ".join(p.relative_to(config.ROOT).as_posix() for p in paths))

st.markdown(f"### {report.title}")
st.caption(report.subtitle)
ui.tiles([(k, v, None) for k, v in report.summary])
for s in report.sections:
    st.markdown(f"#### {s.title}")
    if s.text:
        st.caption(s.text)
    if s.figure is not None:
        ui.chart(s.figure, key=f"rp_fig_{s.title}")
    if s.rows:
        st.dataframe(s.rows, hide_index=True)
    if s.code:
        st.code(s.code, language="diff")

saved = sorted(config.REPORTS_DIR.glob("*.*"), key=lambda p: p.stat().st_mtime, reverse=True)[:30]
if saved:
    with st.expander(f"Saved report files ({len(saved)} most recent)"):
        for p in saved:
            st.download_button(p.name, p.read_bytes(), file_name=p.name, key=f"rp_saved_{p.name}")
