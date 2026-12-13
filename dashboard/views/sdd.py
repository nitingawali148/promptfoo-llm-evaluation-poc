"""SDD Management: view, edit, version, review and approve specifications; traceability and impact."""

from __future__ import annotations

import pandas as pd
import streamlit as st
import ui

from qa_framework import config
from qa_framework.sdd.spec_loader import all_spec_documents, load_all_agent_specs, load_workflow_spec
from qa_framework.sdd.spec_registry import SpecApprovalError, approval_state, approve_spec, diff_versions, history, impact_analysis, save_new_version
from qa_framework.sdd.spec_review import review_spec
from qa_framework.sdd.traceability import traceability_matrix

ui.setup(
    "SDD Management",
    "Specifications are the source of truth: agents only run from an approved, unchanged spec. Edits create a new draft version that must be reviewed and approved.",
    chips=["Phase 1-3 · requirements → spec → approval", "Phase 6 · spec validation", "Phase 7 · regression"],
)

agent_specs = load_all_agent_specs() + [load_workflow_spec()]
reg_rows = []
for s in agent_specs:
    ok, reason = approval_state(s)
    reg_rows.append(
        {
            "Spec": s.spec_id,
            "Agent": s.agent_id,
            "Version": s.version,
            "Status": s.status,
            "Executable": "approved" if ok else "blocked",
            "Approval check": reason,
            "Approved by": s.front.get("approved_by"),
            "Approved on": str(s.front.get("approved_on") or ""),
            "ACs": len(s.acceptance_criteria),
            "Critical ACs": sum(1 for a in s.acceptance_criteria if a.critical),
            "Requirements": ", ".join(s.requirements),
            "Content hash": s.content_hash,
        }
    )
approved = sum(1 for r in reg_rows if r["Executable"] == "approved")
ui.tiles(
    [
        ("Agent & workflow specs", len(agent_specs), None),
        ("Approved & executable", f"{approved}/{len(agent_specs)}", None),
        ("Acceptance criteria", sum(r["ACs"] for r in reg_rows), f"{sum(r['Critical ACs'] for r in reg_rows)} critical"),
        ("Spec documents", len(all_spec_documents()), "incl. requirements & architecture"),
    ]
)

tab_reg, tab_view, tab_edit, tab_hist, tab_trace = st.tabs(["Register", "View specification", "Edit · review · approve", "Versions & diff", "Traceability & impact"])

with tab_reg:
    ui.table(reg_rows, status_cols=["Status", "Executable"], key="sdd_reg")

with tab_view:
    docs = all_spec_documents()
    labels = {d.rel_path: f"{d.spec_id} · {d.rel_path}" for d in docs}
    sel = st.selectbox("Document", list(labels), format_func=lambda p: labels[p], key="sdd_view_doc")
    doc = next(d for d in docs if d.rel_path == sel)
    c1, c2 = st.columns([2, 1])
    with c2:
        st.markdown(f"**{doc.spec_id}** · v{doc.version} &nbsp; {ui.badge(doc.status)}", unsafe_allow_html=True)
        front = {k: v for k, v in doc.front.items() if k not in ("acceptance_criteria",)}
        st.dataframe(pd.DataFrame([{"Field": k, "Value": str(v)} for k, v in front.items()]), hide_index=True)
        if doc.acceptance_criteria:
            st.markdown("**Acceptance criteria**")
            st.dataframe(pd.DataFrame([{"ID": a.id, "Critical": "★" if a.critical else "", "Dimension": a.dimension, "Description": a.description} for a in doc.acceptance_criteria]), hide_index=True)
    with c1:
        with st.container(height=720, border=True):
            st.markdown(doc.body if hasattr(doc, "body") else doc.raw_text())

with tab_edit:
    agent_ids = [s.agent_id for s in agent_specs]
    target = st.selectbox("Specification to edit", agent_ids, format_func=lambda a: next(f"{s.spec_id} · {ui.agent_label(a)}" for s in agent_specs if s.agent_id == a), key="sdd_edit_agent")
    spec = next(s for s in agent_specs if s.agent_id == target)
    ok, reason = approval_state(spec)
    st.markdown(f"Current: **v{spec.version}** {ui.badge(spec.status)} &nbsp; executable: {ui.badge('approved' if ok else 'blocked')} <span style='color:#666'>({reason})</span>", unsafe_allow_html=True)

    review = review_spec(spec)
    with st.expander(f"Spec review: {'✔ passed' if review.passed else '✖ failed'} · {len(review.errors)} errors · {len(review.warnings)} warnings", expanded=not review.passed):
        st.dataframe(pd.DataFrame([{"Check": c.name, "Result": "✔ ok" if c.passed else ("✖ error" if c.severity == "error" else "⚠ warning"), "Message": c.message} for c in review.checks]), hide_index=True)

    with st.form(f"edit_{target}"):
        text = st.text_area("Specification (Markdown + YAML front matter)", spec.raw_text(), height=520)
        c1, c2, c3 = st.columns([1, 1, 2])
        bump = c1.selectbox("Version bump", ["patch", "minor", "major"], index=1)
        author = c2.text_input("Author", value="QA Engineer")
        note = c3.text_input("Change note", placeholder="what changed and why")
        submitted = st.form_submit_button("Save as new draft version", type="primary")
    if submitted:
        if text.replace("\r\n", "\n").strip() == spec.raw_text().replace("\r\n", "\n").strip():
            st.info("No changes to save.")
        else:
            try:
                new = save_new_version(target, text, bump=bump, author=author, note=note)
                st.success(f"Saved {new.spec_id} v{new.version} as draft. The agent is blocked until this version is approved.")
                st.rerun()
            except Exception as exc:
                st.error(f"Not saved: {exc}")

    st.markdown("##### Approve")
    a1, a2, a3 = st.columns([1, 2, 1])
    approver = a1.text_input("Approver", value="QA Lead", key=f"appr_{target}")
    appr_note = a2.text_input("Approval note", key=f"apprnote_{target}")
    a3.write("")
    if a3.button("Review & approve", disabled=ok, key=f"approve_{target}", type="primary"):
        try:
            done = approve_spec(target, approver, appr_note or None)
            st.success(f"{done.spec_id} v{done.version} approved (hash {done.content_hash}).")
            st.rerun()
        except SpecApprovalError as exc:
            st.error(str(exc))
    if ok:
        st.caption("This version is already approved and unchanged since approval.")

with tab_hist:
    spec_ids = {s.spec_id: s for s in agent_specs}
    sid = st.selectbox("Specification", list(spec_ids), format_func=lambda x: f"{x} · {ui.agent_label(spec_ids[x].agent_id)}", key="sdd_hist")
    hist = history(sid)
    ui.table([{"#": h["id"], "Version": h["version"], "Status": h["status"], "Hash": h["content_hash"], "Approved by": h["approved_by"], "Recorded": h["created_at"], "Author": h["author"], "Note": h["change_note"]} for h in hist], status_cols=["Status"], key="sdd_hist_tbl")
    if len(hist) >= 2:
        ids = [h["id"] for h in hist]
        fmt = {h["id"]: f"#{h['id']} v{h['version']} {h['status']} ({h['created_at'][:19]})" for h in hist}
        d1, d2 = st.columns(2)
        old = d1.selectbox("From", ids, index=len(ids) - 1, format_func=fmt.get, key="sdd_from")
        new = d2.selectbox("To", ids, index=0, format_func=fmt.get, key="sdd_to")
        diff = diff_versions(old, new)
        st.code(diff or "(no textual difference - status/approval change only)", language="diff")

with tab_trace:
    matrix = traceability_matrix()
    ui.table(
        [
            {
                "Requirements": m["requirement_ids"],
                "Spec": f"{m['spec_id']} v{m['spec_version']}",
                "Agent": m["agent_id"],
                "Criterion": m["ac_id"],
                "Critical": "★" if m["critical"] else "",
                "Dimension": m["dimension"],
                "Assertions": m["assertions"],
                "Latest status": m["latest_status"],
                "Pass rate": ui.pct(m["latest_pass_rate"]),
                "Latest run": m["latest_eval_run"],
            }
            for m in matrix
        ],
        status_cols=["Latest status"],
        height=420,
        key="sdd_trace",
    )
    with st.expander("Requirement traceability CSV (specs/traceability/requirement_traceability.csv)"):
        st.dataframe(pd.read_csv(config.TRACEABILITY_CSV), hide_index=True)
    st.markdown("##### Change impact analysis")
    imp_agent = ui.agent_select("If this agent's spec changes…", key="sdd_impact", include_workflow=False)
    imp = impact_analysis(imp_agent)
    c1, c2 = st.columns(2)
    c1.markdown(
        f"- **Spec** {imp['spec_id']} v{imp['version']} (hash `{imp['content_hash']}`)\n"
        f"- **Requirements** {', '.join(imp['requirements'])}\n"
        f"- **Promptfoo config** `{imp['evaluation_config']}`\n"
        f"- **Dataset** `{imp['evaluation_dataset']}`\n"
        f"- **Acceptance criteria** {', '.join(imp['acceptance_criteria'])}"
    )
    c2.markdown(
        f"- **Downstream agents to re-check** {', '.join(ui.agent_label(a) for a in imp['downstream_agents']) or 'none'}\n"
        f"- **Last evaluation** {(imp['last_evaluation'] or {}).get('eval_run_id', 'none')} (spec v{(imp['last_evaluation'] or {}).get('spec_version', '—')})\n"
        f"- **Re-evaluation needed** {'yes - spec changed since the last evaluation' if imp['needs_reevaluation'] else 'no'}"
    )
