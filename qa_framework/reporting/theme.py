"""Shared visual tokens for the dashboard and the HTML reports.

Colours follow the validated reference palette (categorical order is fixed and
was checked with the dataviz palette validator: adjacent CVD dE >= 11.8 for the
first four slots). Several slots are below 3:1 contrast on white, so every chart
in the framework is paired with a data table and hover tooltips.
"""

from __future__ import annotations

from typing import Any, Iterable

import plotly.graph_objects as go

FONT = 'system-ui, -apple-system, "Segoe UI", sans-serif'

SURFACE = "#ffffff"
PAGE = "#f9f9f9"
INK = "#191919"
INK_2 = "#666666"
GRID = "#e7e7e7"
AXIS = "#c2c2c2"

# Categorical slots in fixed order - never cycled, never re-ordered by rank.
CATEGORICAL = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]

# Status palette - reserved for state, always shown with an icon and a label.
STATUS_COLORS = {"good": "#0aac23", "warning": "#fbb315", "serious": "#f18a59", "critical": "#dc3c3d", "neutral": "#9c9c9c"}

STATUS_STYLE = {
    "Pass": ("good", "✔"),
    "Met": ("good", "✔"),
    "completed": ("good", "✔"),
    "Ready": ("good", "✔"),
    "approved": ("good", "✔"),
    "IMPROVED": ("good", "▲"),
    "Compliant": ("good", "✔"),
    "Fail": ("critical", "✖"),
    "Not met": ("critical", "✖"),
    "failed": ("critical", "✖"),
    "Not ready": ("critical", "✖"),
    "REGRESSION": ("critical", "▼"),
    "Non-compliant": ("critical", "✖"),
    "Error": ("serious", "⚠"),
    "blocked": ("serious", "⚠"),
    "rejected": ("serious", "⚠"),
    "invalid_output": ("critical", "✖"),
    "completed_with_errors": ("serious", "⚠"),
    "Ready with risks": ("warning", "◐"),
    "draft": ("warning", "◐"),
    "running": ("warning", "◐"),
    "pending": ("neutral", "○"),
    "skipped": ("neutral", "○"),
    "Not evaluated": ("neutral", "○"),
    "NO CHANGE": ("neutral", "="),
    "INCONCLUSIVE": ("serious", "?"),
}


def status_role(status: Any) -> tuple[str, str]:
    return STATUS_STYLE.get(str(status), ("neutral", "•"))


def status_label(status: Any) -> str:
    """Icon + text, so status is never carried by colour alone."""
    if status is None:
        return "—"
    _, icon = status_role(status)
    return f"{icon} {status}"


def status_color(status: Any) -> str:
    role, _ = status_role(status)
    return STATUS_COLORS[role]


def series_colors(labels: Iterable[str], order: list[str]) -> dict[str, str]:
    """Colour follows the entity: slot = position in a stable, global ``order``.

    Entities beyond the eighth slot fold to grey (callers should facet or
    aggregate instead of showing them as separate hues).
    """
    out = {}
    for label in labels:
        idx = order.index(label) if label in order else len(order)
        out[label] = CATEGORICAL[idx] if idx < len(CATEGORICAL) else STATUS_COLORS["neutral"]
    return out


def style_figure(fig: go.Figure, *, height: int = 320, legend: bool | None = None, percent_axis: str | None = None) -> go.Figure:
    """Recessive chrome: hairline grid, solid axes, system sans, generous padding."""
    fig.update_layout(
        template="none",
        height=height,
        font=dict(family=FONT, size=13, color=INK),
        paper_bgcolor=SURFACE,
        plot_bgcolor=SURFACE,
        margin=dict(l=12, r=24, t=76, b=12),
        hoverlabel=dict(bgcolor=SURFACE, bordercolor=AXIS, font=dict(family=FONT, color=INK)),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0, font=dict(color=INK_2), title_text="", traceorder="normal"),
        bargap=0.45,
        bargroupgap=0.12,
        barcornerradius=4,
        title=dict(font=dict(size=14, color=INK), x=0, xanchor="left", xref="container", y=0.985, yref="container", yanchor="top", pad=dict(l=12, t=6)),
    )
    if legend is not None:
        fig.update_layout(showlegend=legend)
    axis = dict(gridcolor=GRID, gridwidth=1, linecolor=AXIS, linewidth=1, zeroline=False, tickfont=dict(color=INK_2), title_font=dict(color=INK_2), automargin=True)
    fig.update_xaxes(**axis)
    fig.update_yaxes(**axis)
    ticks = dict(tickvals=[0, 20, 40, 60, 80, 100], ticksuffix="%")
    if percent_axis == "x":
        # head-room beyond 100% so end-of-bar value labels are not clipped
        fig.update_xaxes(range=[0, 112], **ticks)
    elif percent_axis == "y":
        fig.update_yaxes(range=[0, 108], **ticks)
    fig.update_traces(selector=dict(type="bar"), marker_line_width=0)
    return fig
