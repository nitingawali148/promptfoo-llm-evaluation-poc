"""Print a Markdown summary of the stored evaluation results (used for the README).

    .venv\\Scripts\\python.exe scripts\\results_summary.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from qa_framework import config  # noqa: E402
from qa_framework.reporting import data, reports  # noqa: E402
from qa_framework.storage import db  # noqa: E402


def pct(v):
    return "—" if v is None else f"{v * 100:.0f}%"


def runs_table(title: str, eval_types: tuple[str, ...], label_like: str | None = None) -> list[str]:
    out = [f"**{title}**", "", "| Agent | Run | Spec | Model(s) | Passed | Pass rate | Spec compliance | Verdict |", "|---|---|---|---|---|---|---|---|"]
    for agent_id in config.AGENT_ORDER + ["workflow"]:
        sql = "SELECT * FROM evaluation_runs WHERE agent_id = ? AND status = 'completed' AND eval_type IN (%s)" % ",".join("?" for _ in eval_types)
        params = [agent_id, *eval_types]
        if label_like:
            sql += " AND label LIKE ?"
            params.append(label_like)
        r = db.query_one(sql + " ORDER BY started_at DESC LIMIT 1", params)
        if not r:
            continue
        targets = ", ".join(data._target_labels(r["targets_json"]))
        verdict = "✔ compliant" if r["compliant"] else "✖ non-compliant"
        out.append(f"| {data.agent_name(agent_id)} | `{r['eval_run_id']}` | {r['spec_version']} | {targets} | {r['passed']}/{r['total_tests']} | {pct(r['pass_rate'])} | {r['compliance_pct']}% | {verdict} |")
    return out + [""]


def failures(eval_types: tuple[str, ...], label_like: str | None = None) -> list[str]:
    out = ["| Agent | Test | Model | Failure (from Promptfoo assertions) |", "|---|---|---|---|"]
    for agent_id in config.AGENT_ORDER + ["workflow"]:
        sql = "SELECT eval_run_id FROM evaluation_runs WHERE agent_id = ? AND status = 'completed' AND eval_type IN (%s)" % ",".join("?" for _ in eval_types)
        params = [agent_id, *eval_types]
        if label_like:
            sql += " AND label LIKE ?"
            params.append(label_like)
        r = db.query_one(sql + " ORDER BY started_at DESC LIMIT 1", params)
        if not r:
            continue
        for x in db.query("SELECT test_case_id, provider_label, failure_details FROM evaluation_results WHERE eval_run_id = ? AND overall_status != 'Pass'", [r["eval_run_id"]]):
            detail = reports.redact(x["failure_details"] or "").replace("|", "/").replace("\n", " ")[:220]
            out.append(f"| {data.agent_name(agent_id)} | {x['test_case_id']} | {x['provider_label']} | {detail} |")
    return out + [""]


def comparison() -> list[str]:
    rows = data.provider_comparison(None, [r["eval_run_id"] for r in data.comparison_runs()])
    if not rows:
        return []
    order = {a: i for i, a in enumerate(config.AGENT_ORDER)}
    rows = sorted(rows, key=lambda r: (order.get(r["agent_id"], 99), r["provider_label"]))
    out = ["| Agent | Model | Passed | Provider errors | Pass rate | Mean score | Mean response time | Mean tokens |", "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        out.append(f"| {data.agent_name(r['agent_id'])} | {r['provider_label']} | {r['passed']}/{r['tests']} | {r['errors'] or 0} | {pct(r['pass_rate'])} | {pct(r['avg_score'])} | {(r['avg_latency_ms'] or 0) / 1000:.1f}s | {round(r['avg_tokens'] or 0)} |")
    return out + [""]


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # Windows consoles default to cp1252
    which = sys.argv[1] if len(sys.argv) > 1 else "all"
    lines: list[str] = []
    if which in ("all", "baseline"):
        lines += runs_table("Baseline (spec v1.0.0)", ("agent",), "baseline%") + failures(("agent",), "baseline%")
    if which in ("all", "latest"):
        lines += runs_table("Latest agent evaluations", ("agent", "regression"))
    if which in ("all", "comparison"):
        lines += comparison()
    if which in ("all", "workflow"):
        lines += runs_table("End-to-end workflow", ("workflow",)) + failures(("workflow",))
    print("\n".join(lines))
