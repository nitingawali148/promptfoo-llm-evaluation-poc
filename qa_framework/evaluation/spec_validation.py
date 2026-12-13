"""SDD Phase 6 - specification validation.

Compares actual agent behaviour (Promptfoo assertion results) with the approved
specification: every acceptance criterion is Met / Not met / Not evaluated, and
the agent verdict applies the spec thresholds.
"""

from __future__ import annotations

from collections import defaultdict
from statistics import mean
from typing import Any

from qa_framework.sdd.spec_loader import Spec

NON_CRITICAL_THRESHOLD = 0.8


def validate(spec: Spec, rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Return {provider_label: verdict} computed from normalised result rows."""
    by_label: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        by_label[r["provider_label"]].append(r)
    return {label: _validate_label(spec, label, rs) for label, rs in by_label.items()}


def _validate_label(spec: Spec, label: str, rows: list[dict[str, Any]]) -> dict[str, Any]:
    ac_rows = []
    per_ac: dict[str, list[tuple[dict, dict]]] = defaultdict(list)
    for r in rows:
        for a in r["assertion_results_json"]:
            if a.get("metric") in spec.ac_map:
                per_ac[a["metric"]].append((r, a))
    errored_tests = [r["test_case_id"] for r in rows if r["overall_status"] == "Error"]

    for ac in spec.acceptance_criteria:
        items = per_ac.get(ac.id, [])
        total = len(items)
        passed = sum(1 for _, a in items if a["pass"])
        rate = passed / total if total else None
        if total == 0:
            status = "Not evaluated"
        else:
            threshold = 1.0 if ac.critical else NON_CRITICAL_THRESHOLD
            status = "Met" if rate >= threshold else "Not met"
        failing = sorted({r["test_case_id"] for r, a in items if not a["pass"]})
        reasons = [f"{r['test_case_id']}: {a['reason'][:240]}" for r, a in items if not a["pass"]][:3]
        ac_rows.append(
            {
                "provider_label": label,
                "ac_id": ac.id,
                "description": ac.description,
                "dimension": ac.dimension,
                "critical": ac.critical,
                "assertions_total": total,
                "assertions_passed": passed,
                "pass_rate": round(rate, 4) if rate is not None else None,
                "status": status,
                "failing_tests": failing,
                "reasons": reasons,
            }
        )

    evaluated = [a for a in ac_rows if a["status"] != "Not evaluated"]
    met = [a for a in evaluated if a["status"] == "Met"]
    compliance_pct = round(100 * len(met) / len(evaluated), 1) if evaluated else None

    total_tests = len(rows)
    passed_tests = sum(1 for r in rows if r["overall_status"] == "Pass")
    pass_rate = passed_tests / total_tests if total_tests else 0.0
    threshold = float(spec.evaluation.get("pass_rate_threshold", 0.8))

    dim_scores: dict[str, list[float]] = defaultdict(list)
    for r in rows:
        for d, s in (r.get("dimension_scores_json") or {}).items():
            dim_scores[d].append(s)
    dimension_means = {d: round(mean(v), 4) for d, v in dim_scores.items()}
    dim_failures = [
        f"{d} {dimension_means[d]:.2f} < {t}"
        for d, t in (spec.evaluation.get("dimension_thresholds") or {}).items()
        if d in dimension_means and dimension_means[d] < float(t)
    ]
    critical_unmet = [a["ac_id"] for a in ac_rows if a["critical"] and a["status"] == "Not met"]
    violations = [f"{a['ac_id']}: {a['description'][:90]} - failing tests {', '.join(a['failing_tests'])}" for a in ac_rows if a["status"] == "Not met"]
    reasons = []
    if critical_unmet:
        reasons.append(f"critical criteria not met: {critical_unmet}")
    if pass_rate < threshold:
        reasons.append(f"pass rate {pass_rate:.0%} < threshold {threshold:.0%}")
    if dim_failures:
        reasons.append(f"dimension thresholds: {dim_failures}")
    if errored_tests:
        reasons.append(f"errored tests: {errored_tests}")
    compliant = not critical_unmet and pass_rate >= threshold and not dim_failures and not errored_tests
    return {
        "provider_label": label,
        "ac_rows": ac_rows,
        "compliance_pct": compliance_pct,
        "compliant": compliant,
        "pass_rate": round(pass_rate, 4),
        "pass_rate_threshold": threshold,
        "dimension_means": dimension_means,
        "spec_violations": violations,
        "verdict_reasons": reasons,
    }
