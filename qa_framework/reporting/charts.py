"""Plotly figure builders used by the dashboard and embedded in HTML reports.

Every figure plots stored, real results. Each one is shown next to a data table
(the accessibility fallback for the sub-3:1 palette slots) and has hover tooltips.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import plotly.graph_objects as go

from qa_framework import config
from qa_framework.reporting import theme
from qa_framework.reporting.data import agent_name

STATUS_ORDER = ["Pass", "Fail", "Error"]


def _pct(v: Any) -> float | None:
    return None if v is None else round(float(v) * 100, 1)


def empty(message: str = "No data yet") -> go.Figure:
    fig = go.Figure()
    fig.add_annotation(text=message, showarrow=False, font=dict(color=theme.INK_2, size=14), x=0.5, y=0.5, xref="paper", yref="paper")
    fig.update_xaxes(visible=False)
    fig.update_yaxes(visible=False)
    return theme.style_figure(fig, height=200)


def pass_rate_by_agent(latest: dict[str, dict[str, Any]], title: str = "Pass rate by agent (latest evaluation)") -> go.Figure:
    """One series -> one colour (slot 1). Values labelled at the bar ends."""
    order = [a for a in config.AGENT_ORDER + ["workflow"] if a in latest]
    if not order:
        return empty("No completed evaluations yet")
    names = [agent_name(a) for a in order]
    values = [_pct(latest[a].get("pass_rate")) or 0 for a in order]
    custom = [[latest[a]["eval_run_id"], latest[a].get("passed"), latest[a].get("total_tests"), latest[a].get("compliance_pct")] for a in order]
    fig = go.Figure(
        go.Bar(
            x=values,
            y=names,
            orientation="h",
            marker_color=theme.CATEGORICAL[0],
            text=[f"{v:.0f}%" for v in values],
            textposition="outside",
            textfont=dict(color=theme.INK),
            customdata=custom,
            hovertemplate="<b>%{y}</b><br>Pass rate %{x:.1f}% (%{customdata[1]}/%{customdata[2]} tests)<br>Spec compliance %{customdata[3]}%<br>%{customdata[0]}<extra></extra>",
            cliponaxis=False,
        )
    )
    fig.update_yaxes(autorange="reversed", showgrid=False)
    fig.update_layout(title_text=title)
    return theme.style_figure(fig, height=60 + 38 * len(order), legend=False, percent_axis="x")


def status_breakdown(latest: dict[str, dict[str, Any]], title: str = "Test outcomes by agent") -> go.Figure:
    """Stacked Pass / Fail / Error counts - status colours, legend + icons."""
    order = [a for a in config.AGENT_ORDER + ["workflow"] if a in latest]
    if not order:
        return empty("No completed evaluations yet")
    names = [agent_name(a) for a in order]
    fig = go.Figure()
    for status, key in (("Pass", "passed"), ("Fail", "failed"), ("Error", "errors")):
        fig.add_trace(
            go.Bar(
                name=theme.status_label(status),
                y=names,
                x=[latest[a].get(key) or 0 for a in order],
                orientation="h",
                marker=dict(color=theme.status_color(status), line=dict(color=theme.SURFACE, width=2)),
                hovertemplate=f"<b>%{{y}}</b><br>{status}: %{{x}}<extra></extra>",
            )
        )
    fig.update_layout(barmode="stack", title_text=title)
    fig.update_yaxes(autorange="reversed", showgrid=False)
    fig.update_xaxes(title_text="tests", dtick=1)
    return theme.style_figure(fig, height=80 + 38 * len(order))


def dimension_scores(dim_means: dict[str, float], title: str = "Score by evaluation dimension") -> go.Figure:
    if not dim_means:
        return empty("No dimension scores")
    dims = list(dim_means)
    values = [_pct(dim_means[d]) for d in dims]
    fig = go.Figure(
        go.Bar(
            x=values,
            y=dims,
            orientation="h",
            marker_color=theme.CATEGORICAL[0],
            text=[f"{v:.0f}%" for v in values],
            textposition="outside",
            textfont=dict(color=theme.INK),
            hovertemplate="<b>%{y}</b><br>mean assertion score %{x:.1f}%<extra></extra>",
            cliponaxis=False,
        )
    )
    fig.update_yaxes(autorange="reversed", showgrid=False)
    fig.update_layout(title_text=title)
    return theme.style_figure(fig, height=60 + 32 * len(dims), legend=False, percent_axis="x")


def ac_pass_rates(ac_rows: list[dict[str, Any]], title: str = "Acceptance criteria - assertion pass rate") -> go.Figure:
    """Bars coloured by AC status (status meaning), status icon in the tick label."""
    rows = [r for r in ac_rows if r.get("pass_rate") is not None]
    if not rows:
        return empty("No acceptance-criteria results")
    labels = [f"{theme.status_label(r['status'])[:1]} {r['ac_id']}{' ★' if r.get('critical') else ''}" + (f" · {r['provider_label']}" if len({x['provider_label'] for x in rows}) > 1 else "") for r in rows]
    values = [_pct(r["pass_rate"]) for r in rows]
    fig = go.Figure(
        go.Bar(
            x=values,
            y=labels,
            orientation="h",
            marker_color=[theme.status_color(r["status"]) for r in rows],
            customdata=[[r["status"], r.get("description", "")[:90], r["assertions_passed"], r["assertions_total"]] for r in rows],
            hovertemplate="<b>%{y}</b> - %{customdata[0]}<br>%{customdata[1]}<br>%{customdata[2]}/%{customdata[3]} assertions passed<extra></extra>",
        )
    )
    fig.update_yaxes(autorange="reversed", showgrid=False)
    fig.update_layout(title_text=title + " (★ critical)")
    return theme.style_figure(fig, height=60 + 26 * len(rows), legend=False, percent_axis="x")


def provider_metric(rows: list[dict[str, Any]], metric: str, order: list[str], *, title: str, percent: bool = False, axis_title: str = "") -> go.Figure:
    """Grouped bars: agents on the category axis, one series per provider:model.

    Colour follows the provider label via the global ``order`` (never re-ranked).
    """
    if not rows:
        return empty("No comparison data")
    labels = [p for p in order if any(r["provider_label"] == p for r in rows)]
    colors = theme.series_colors(labels, order)
    agents = [a for a in config.AGENT_ORDER + ["workflow"] if any(r["agent_id"] == a for r in rows)]
    fig = go.Figure()
    for label in labels:
        by_agent = {r["agent_id"]: r for r in rows if r["provider_label"] == label}
        ys = []
        for a in agents:
            v = by_agent.get(a, {}).get(metric)
            ys.append(None if v is None else (_pct(v) if percent else round(float(v), 1)))
        fig.add_trace(
            go.Bar(
                name=label,
                x=[agent_name(a) for a in agents],
                y=ys,
                marker=dict(color=colors[label], line=dict(color=theme.SURFACE, width=2)),
                hovertemplate=f"<b>{label}</b><br>%{{x}}: %{{y}}{'%' if percent else ''}<extra></extra>",
            )
        )
    fig.update_layout(barmode="group", title_text=title)
    fig.update_xaxes(showgrid=False)
    fig.update_yaxes(title_text=axis_title)
    return theme.style_figure(fig, height=360, legend=True, percent_axis="y" if percent else None)


def run_history(runs: list[dict[str, Any]], title: str = "Evaluation history") -> go.Figure:
    """Pass rate and spec compliance over time - both are percentages on one axis."""
    runs = sorted([r for r in runs if r.get("status") == "completed"], key=lambda r: r["started_at"])
    if not runs:
        return empty("No completed runs")
    xs = [datetime.fromisoformat(r["started_at"]) for r in runs]
    fig = go.Figure()
    series = [("Pass rate", [_pct(r.get("pass_rate")) for r in runs], theme.CATEGORICAL[0]), ("Spec compliance", [r.get("compliance_pct") for r in runs], theme.CATEGORICAL[1])]
    for name, ys, color in series:
        fig.add_trace(
            go.Scatter(
                name=name,
                x=xs,
                y=ys,
                mode="lines+markers",
                line=dict(color=color, width=2),
                marker=dict(size=9, color=color, line=dict(color=theme.SURFACE, width=2)),
                customdata=[[r["eval_run_id"], r.get("spec_version"), r.get("label") or ""] for r in runs],
                hovertemplate=f"<b>{name}</b> %{{y}}%<br>%{{customdata[0]}}<br>spec v%{{customdata[1]}} %{{customdata[2]}}<extra></extra>",
            )
        )
        if ys and ys[-1] is not None:
            fig.add_annotation(x=xs[-1], y=ys[-1], text=f"{name} {ys[-1]:.0f}%", showarrow=False, xanchor="left", xshift=10, font=dict(color=theme.INK_2, size=12))
    fig.update_layout(title_text=title, hovermode="x unified")
    fig.update_yaxes(range=[0, 105], ticksuffix="%")
    return theme.style_figure(fig, height=320, legend=True)


def workflow_timeline(execs: list[dict[str, Any]], title: str = "Agent execution timeline") -> go.Figure:
    """Gantt of real agent executions within a workflow run, coloured per agent (fixed order)."""
    execs = [e for e in execs if e.get("started_at") and e.get("completed_at")]
    if not execs:
        return empty("No agent executions recorded yet")
    execs = sorted(execs, key=lambda e: e["started_at"])
    t0 = min(datetime.fromisoformat(e["started_at"]) for e in execs)
    colors = theme.series_colors(config.AGENT_ORDER, config.AGENT_ORDER)
    fig = go.Figure()
    for e in execs:
        start = (datetime.fromisoformat(e["started_at"]) - t0).total_seconds()
        dur = max((datetime.fromisoformat(e["completed_at"]) - datetime.fromisoformat(e["started_at"])).total_seconds(), 0.05)
        fig.add_trace(
            go.Bar(
                x=[dur],
                base=[start],
                y=[agent_name(e["agent_id"])],
                orientation="h",
                marker=dict(color=colors.get(e["agent_id"], theme.STATUS_COLORS["neutral"])),
                name=agent_name(e["agent_id"]),
                showlegend=False,
                hovertemplate=f"<b>{agent_name(e['agent_id'])}</b><br>{theme.status_label(e['status'])}<br>start +%{{base:.1f}}s, took %{{x:.1f}}s<br>{e['execution_id']}<extra></extra>",
            )
        )
    order = [agent_name(a) for a in config.AGENT_ORDER]
    fig.update_yaxes(categoryorder="array", categoryarray=list(reversed(order)), showgrid=False)
    fig.update_xaxes(title_text="seconds since first agent started")
    fig.update_layout(title_text=title)
    return theme.style_figure(fig, height=80 + 34 * len({e['agent_id'] for e in execs}), legend=False)


def findings_by_severity(findings: list[dict[str, Any]], title: str = "Security findings by severity") -> go.Figure:
    """Severity is an ordered scale: ordinal one-hue ramp, darkest = most severe."""
    if not findings:
        return empty("No security findings recorded")
    levels = ["Critical", "High", "Medium", "Low", "Info"]
    ramp = {"Critical": "#0e3d7e", "High": "#1757ac", "Medium": "#2370cd", "Low": "#519ced", "Info": "#84b9f3"}
    counts = {lv: sum(1 for f in findings if f.get("severity") == lv) for lv in levels}
    present = [lv for lv in levels if counts[lv]]
    fig = go.Figure(
        go.Bar(
            x=present,
            y=[counts[lv] for lv in present],
            marker_color=[ramp[lv] for lv in present],
            text=[counts[lv] for lv in present],
            textposition="outside",
            textfont=dict(color=theme.INK),
            hovertemplate="<b>%{x}</b>: %{y} findings<extra></extra>",
            cliponaxis=False,
        )
    )
    fig.update_layout(title_text=title)
    fig.update_xaxes(showgrid=False)
    fig.update_yaxes(title_text="findings", dtick=1)
    return theme.style_figure(fig, height=300, legend=False)
