"""Shared Streamlit building blocks: styling, KPI tiles, status badges, pickers."""

from __future__ import annotations

import html
import json
from typing import Any, Iterable

import pandas as pd
import streamlit as st

from qa_framework import config
from qa_framework.reporting import theme

CSS = """
<style>
:root { --qa-ink:#191919; --qa-ink2:#5f6673; --qa-line:#e6e9ef; --qa-blue:#257de0; --qa-violet:#6a4ce2; --qa-aqua:#00b894; }
.block-container { padding-top: 3.2rem; max-width: 1400px; }
section[data-testid="stSidebar"] { background: linear-gradient(180deg,#0f2f66 0%,#173f86 55%,#2b2f7a 100%); }
section[data-testid="stSidebar"] * { color: #e8eefc !important; }
section[data-testid="stSidebar"] a[aria-current="page"], section[data-testid="stSidebar"] a:hover { background: rgba(255,255,255,.12) !important; border-radius: 8px; }
.qa-hero { background: linear-gradient(118deg,#0f4a96 0%,#257de0 48%,#6a4ce2 100%); color:#fff; border-radius:16px; padding:22px 26px; margin-bottom:18px;
           box-shadow: 0 6px 24px rgba(37,125,224,.18); }
.qa-hero h1 { color:#fff; font-size:1.65rem; margin:0 0 4px 0; padding:0; font-weight:680; letter-spacing:-.01em; }
.qa-hero p { margin:0; opacity:.92; font-size:.95rem; }
.qa-hero .qa-chip { display:inline-block; background:rgba(255,255,255,.16); border:1px solid rgba(255,255,255,.25); border-radius:999px; padding:2px 10px; font-size:.75rem; margin:10px 6px 0 0; }
.qa-tiles { display:grid; grid-template-columns:repeat(auto-fill,minmax(170px,1fr)); gap:12px; margin: 2px 0 18px; }
.qa-tile { background:#fff; border:1px solid var(--qa-line); border-radius:14px; padding:14px 16px; position:relative; overflow:hidden; }
.qa-tile:before { content:""; position:absolute; left:0; top:0; bottom:0; width:4px; background:var(--accent,#257de0); }
.qa-tile .k { font-size:.72rem; text-transform:uppercase; letter-spacing:.05em; color:var(--qa-ink2); }
.qa-tile .v { font-size:1.45rem; font-weight:650; color:var(--qa-ink); margin-top:2px; line-height:1.25; word-break:break-word; }
.qa-tile .v.sm { font-size:.95rem; font-weight:600; }
.qa-tile .h { font-size:.75rem; color:var(--qa-ink2); margin-top:2px; }
.qa-badge { display:inline-flex; align-items:center; gap:4px; border-radius:999px; padding:2px 10px; font-size:.78rem; font-weight:600; border:1px solid; }
.qa-card { background:#fff; border:1px solid var(--qa-line); border-radius:14px; padding:14px 16px; margin-bottom:10px; min-height:168px; display:flex; flex-direction:column; justify-content:space-between; }
.qa-card h4 { margin:0 0 6px 0; font-size:.98rem; }
.qa-card .meta { color:var(--qa-ink2); font-size:.8rem; }
.qa-agents { display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:10px; }
@media (max-width: 1100px) { .qa-agents { grid-template-columns:repeat(2,minmax(0,1fr)); } }
.qa-agent { background:#fff; border:1px solid var(--qa-line); border-radius:14px; padding:12px 14px; border-top:4px solid var(--st,#9c9c9c); }
.qa-agent .n { font-weight:620; font-size:.9rem; }
.qa-agent .s { font-size:.8rem; margin-top:4px; }
.qa-agent .m { font-size:.72rem; color:var(--qa-ink2); margin-top:4px; }
div[data-testid="stMetric"] { background:#fff; border:1px solid var(--qa-line); border-radius:12px; padding:10px 14px; }
</style>
"""

BADGE_INK = {"good": "#006c10", "warning": "#7a5200", "serious": "#9a3f14", "critical": "#b3261e", "neutral": "#555c66"}
BADGE_BG = {"good": "#e6f6e9", "warning": "#fff5db", "serious": "#fdeee6", "critical": "#fde8e8", "neutral": "#f0f2f5"}


def setup(title: str, subtitle: str, chips: Iterable[str] = ()) -> None:
    st.markdown(CSS, unsafe_allow_html=True)
    chip_html = "".join(f'<span class="qa-chip">{html.escape(c)}</span>' for c in chips)
    st.markdown(f'<div class="qa-hero"><h1>{html.escape(title)}</h1><p>{html.escape(subtitle)}</p>{chip_html}</div>', unsafe_allow_html=True)


def badge(status: Any) -> str:
    role, icon = theme.status_role(status)
    text = "—" if status is None else str(status)
    return f'<span class="qa-badge" style="color:{BADGE_INK[role]};background:{BADGE_BG[role]};border-color:{theme.STATUS_COLORS[role]}">{icon} {html.escape(text)}</span>'


def tiles(items: list[tuple[str, Any, str | None]], accents: list[str] | None = None) -> None:
    accents = accents or theme.CATEGORICAL
    cells = []
    for i, (k, v, h) in enumerate(items):
        val = "—" if v is None or v == "" else v
        help_html = f'<div class="h">{html.escape(str(h))}</div>' if h else ""
        long_text = isinstance(val, str) and "<" not in val and len(val) > 16
        cls = "v sm" if long_text else "v"
        cells.append(f'<div class="qa-tile" style="--accent:{accents[i % len(accents)]}"><div class="k">{html.escape(k)}</div><div class="{cls}">{val}</div>{help_html}</div>')
    st.markdown(f'<div class="qa-tiles">{"".join(cells)}</div>', unsafe_allow_html=True)


def pct(v: Any) -> str:
    return "—" if v is None else f"{float(v) * 100:.1f}%"


def secs(ms: Any) -> str:
    return "—" if ms is None else f"{float(ms) / 1000:.1f}s"


def table(rows: list[dict[str, Any]] | pd.DataFrame, *, height: int | str = "auto", status_cols: Iterable[str] = (), key: str | None = None, **kwargs: Any):
    """A dataframe where status columns carry icon + text (never colour alone)."""
    df = rows if isinstance(rows, pd.DataFrame) else pd.DataFrame(rows)
    if df.empty:
        st.info("No rows to show.")
        return None
    for c in status_cols:
        if c in df.columns:
            df[c] = df[c].map(theme.status_label)
    df = df.astype(object).where(df.notna(), "—")
    return st.dataframe(df, hide_index=True, height=height, key=key, **kwargs)


def chart(fig, key: str | None = None) -> None:
    st.plotly_chart(fig, theme=None, key=key, config={"displaylogo": False, "responsive": True})


def agent_label(agent_id: str) -> str:
    from qa_framework.reporting.data import agent_name

    return agent_name(agent_id)


def agent_select(label: str = "Agent", key: str | None = None, include_workflow: bool = False, default: str | None = None) -> str:
    options = list(config.AGENT_ORDER) + (["workflow"] if include_workflow else [])
    idx = options.index(default) if default in options else 0
    return st.selectbox(label, options, index=idx, format_func=agent_label, key=key)


KIND_LABEL = {"cloud": "cloud LLM", "local": "local LLM", "baseline": "baseline, no LLM"}
CUSTOM_MODEL = "✎ other model id…"


@st.cache_data(ttl=120, show_spinner=False)
def _provider_status() -> list[dict[str, Any]]:
    from qa_framework.llm.providers import provider_status

    try:
        return provider_status(live=True)
    except Exception:
        return provider_status(live=False)


@st.cache_data(ttl=600, show_spinner="Reading model lists from the providers…")
def _catalogue(provider: str) -> list[dict[str, Any]]:
    from qa_framework.llm.providers import catalogue

    try:
        return catalogue(provider, live=True)
    except Exception:
        return catalogue(provider, live=False)


def provider_label(p: dict[str, Any]) -> str:
    state = "✓" if p["available"] else "✖ not available"
    return f"{p['name']} · {KIND_LABEL.get(p.get('kind'), p.get('kind'))} · {state}"


def provider_model_picker(key: str, label_prefix: str = "") -> tuple[str, str]:
    """Provider + model selection over every provider (cloud, local, baselines) and all of its chat models."""
    statuses = _provider_status()
    keys = [p["provider"] for p in statuses]
    by_key = {p["provider"]: p for p in statuses}
    c1, c2 = st.columns([1, 2])
    with c1:
        prov = st.selectbox(
            f"{label_prefix}Provider",
            keys,
            index=keys.index(config.DEFAULT_LLM_PROVIDER) if config.DEFAULT_LLM_PROVIDER in keys else 0,
            format_func=lambda k: provider_label(by_key[k]),
            key=f"{key}_prov",
        )
    info = by_key[prov]
    models = list(info["models"] or [info["default_model"]])
    with c2:
        options = models + ([CUSTOM_MODEL] if info.get("kind") != "baseline" else [])
        default_idx = models.index(info["default_model"]) if info["default_model"] in models else 0
        model = st.selectbox(f"{label_prefix}Model ({len(models)} available)", options, index=default_idx, key=f"{key}_model")
        if model == CUSTOM_MODEL:
            model = st.text_input("Model id", placeholder=info["default_model"], key=f"{key}_custom").strip() or info["default_model"]
    if not info["available"]:
        st.warning(f"{info['name']} is not available: {info['setup_hint']}.")
    elif info.get("kind") == "baseline":
        st.caption(f"ⓘ {info['name']}: {info['description']}. It is not an LLM; its results are labelled `{prov}:{model}` and serve as a comparison baseline.")
    return prov, model


def target_picker(key: str, label: str = "Provider:model targets", default_per_provider: bool = True) -> list[tuple[str, str]]:
    """Multi-selection of provider:model targets across all available providers and their chat models."""
    statuses = [p for p in _provider_status() if p["available"]]
    names = {p["provider"]: p["name"] for p in statuses}
    options = [f"{p['provider']}:{m}" for p in statuses for m in (p["models"] or [p["default_model"]])]
    # Local models are selectable but not preselected: on a CPU-only machine one agent call can take minutes.
    defaults = [f"{p['provider']}:{p['default_model']}" for p in statuses if p.get("kind") != "local"] if default_per_provider else options[:2]
    chosen = st.multiselect(
        f"{label} ({len(options)} models from {len(statuses)} providers)",
        options,
        default=[d for d in defaults if d in options],
        format_func=lambda t: f"{names.get(t.partition(':')[0], t.partition(':')[0])} — {t.partition(':')[2]}",
        key=key,
    )
    if any(t.startswith("ollama:") for t in chosen):
        st.caption("ⓘ Ollama runs locally: without a GPU, one agent call can take several minutes, so an all-agent comparison can take hours.")
    extra = st.text_input("Add another target (provider:model, comma-separated)", placeholder="e.g. ollama:qwen2.5:7b", key=f"{key}_extra")
    for item in (x.strip() for x in extra.split(",")):
        if ":" in item and item not in chosen:
            chosen.append(item)
    return [tuple(t.split(":", 1)) for t in chosen]


def model_catalogue() -> None:
    """Every provider with its status and the full model list it reports (chat and non-chat)."""
    statuses = _provider_status()
    summary = []
    for p in statuses:
        cat = _catalogue(p["provider"]) if p["available"] else []
        summary.append({
            "Provider": p["name"],
            "Type": KIND_LABEL.get(p["kind"], p["kind"]),
            "Status": "✔ available" if p["available"] else "✖ not available",
            "Default model": p["default_model"],
            "Agent-ready models": sum(1 for m in cat if m["chat"]),
            "All models listed": len(cat),
            "Setup": "ready" if p["available"] else p["setup_hint"],
        })
    table(pd.DataFrame(summary))
    tabs = st.tabs([p["name"] for p in statuses])
    for tab, p in zip(tabs, statuses):
        with tab:
            if not p["available"]:
                st.warning(f"Not available: {p['setup_hint']}.")
                continue
            cat = _catalogue(p["provider"])
            df = pd.DataFrame([{"Model": m["model"], "Usable by agents": "✔ chat model" if m["chat"] else "— not a chat model (embedding, image, speech or safety)", "Default": "★" if m["default"] else ""} for m in cat])
            st.caption(f"{p['description']}. Target syntax: `{p['provider']}:<model>`.")
            st.dataframe(df, hide_index=True, width="stretch")


def provider_available(provider: str) -> bool:
    return any(p["provider"] == provider and p["available"] for p in _provider_status())


def json_block(value: Any, expanded: bool = False, label: str = "JSON") -> None:
    with st.expander(label, expanded=expanded):
        st.json(value if not isinstance(value, str) else _try_json(value))


def _try_json(s: str) -> Any:
    try:
        return json.loads(s)
    except (TypeError, ValueError):
        return s
