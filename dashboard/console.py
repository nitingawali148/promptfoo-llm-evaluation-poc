"""Streamlit management console: `streamlit run dashboard/console.py`.

SDD management, workflow runs, live monitoring, model comparison, regression and
reports. The main evaluation dashboard is the FastAPI app in dashboard/app.py.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "dashboard"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import streamlit as st  # noqa: E402

from qa_framework import config  # noqa: E402
from qa_framework.storage import db  # noqa: E402

st.set_page_config(page_title="QA Agent Evaluation", page_icon="🧪", layout="wide", initial_sidebar_state="expanded")
config.ensure_dirs()
db.init_db()

VIEWS = ROOT / "dashboard" / "views"
pages = {
    "Insights": [
        st.Page(VIEWS / "overview.py", title="Overview", icon=":material/space_dashboard:", default=True),
        st.Page(VIEWS / "sdd.py", title="SDD Management", icon=":material/description:"),
        st.Page(VIEWS / "agents.py", title="Agent Management", icon=":material/smart_toy:"),
    ],
    "Evaluate": [
        st.Page(VIEWS / "evaluation.py", title="Agent Evaluation", icon=":material/fact_check:"),
        st.Page(VIEWS / "monitoring.py", title="Live Monitoring", icon=":material/monitor_heart:"),
        st.Page(VIEWS / "comparison.py", title="Model Comparison", icon=":material/compare_arrows:"),
        st.Page(VIEWS / "regression.py", title="Regression Testing", icon=":material/history:"),
    ],
    "Share": [
        st.Page(VIEWS / "reports.py", title="Reports", icon=":material/summarize:"),
    ],
}

with st.sidebar:
    st.markdown("### 🧪 QA Agent Evaluation")
    st.caption("Multi-agent QA · Promptfoo · Spec-Driven Development")

nav = st.navigation(pages, expanded=True)
nav.run()
