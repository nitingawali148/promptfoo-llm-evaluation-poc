"""Deterministic assertions for the Test Execution Analysis Agent (SPEC-AGT-006)."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import expected_of, fail_unparsed, input_of, parse_output, ratio_result, result  # noqa: E402


def _obj(output):
    obj, err = parse_output(output)
    if err:
        return None, err
    if not isinstance(obj, dict) or "summary" not in obj:
        return None, "output has no summary"
    return obj, None


def _truth(context):
    rows = (input_of(context) or {}).get("execution_results", [])
    total = len(rows)
    c = {s: sum(1 for r in rows if r.get("status") == s) for s in ("passed", "failed", "error", "skipped")}
    return rows, {
        "total": total,
        "passed": c["passed"],
        "failed": c["failed"],
        "errors": c["error"],
        "skipped": c["skipped"],
        "pass_rate": (c["passed"] / total * 100) if total else 0.0,
    }


def summary_counts(output, context):
    """AC-EA-02: summary counts equal the input; pass_rate = passed/total*100 (+-0.5)."""
    obj, err = _obj(output)
    if err:
        return fail_unparsed(err)
    _, truth = _truth(context)
    s = obj.get("summary") or {}
    diffs = [f"{k}: {s.get(k)} != {truth[k]}" for k in ("total", "passed", "failed", "errors", "skipped") if s.get(k) != truth[k]]
    try:
        if abs(float(s.get("pass_rate")) - truth["pass_rate"]) > 0.5:
            diffs.append(f"pass_rate: {s.get('pass_rate')} != {truth['pass_rate']:.1f}")
    except (TypeError, ValueError):
        diffs.append(f"pass_rate invalid: {s.get('pass_rate')}")
    return result(not diffs, "summary matches input" if not diffs else "; ".join(diffs))


def failure_set(output, context):
    """AC-EA-03: failures list = exactly the failed and error test cases."""
    obj, err = _obj(output)
    if err:
        return fail_unparsed(err)
    rows, _ = _truth(context)
    truth = {r["test_case_id"] for r in rows if r.get("status") in ("failed", "error")}
    got = [f.get("test_case_id") for f in obj.get("failures", [])]
    missing = sorted(truth - set(got))
    extra = sorted(set(got) - truth)
    problems = []
    if missing:
        problems.append(f"missed failures {missing}")
    if extra:
        problems.append(f"non-failures reported {extra}")
    if len(got) != len(set(got)):
        problems.append("duplicate entries")
    return result(not problems, f"all {len(truth)} failures identified" if not problems else "; ".join(problems))


def categorisation(output, context):
    """AC-EA-04: failure categories match the reference for >= 2/3 of failures."""
    obj, err = _obj(output)
    if err:
        return fail_unparsed(err)
    exp = expected_of(context).get("categories", {})
    got = {f.get("test_case_id"): f.get("failure_category") for f in obj.get("failures", [])}
    wrong = [f"{tc}: {got.get(tc)} (expected {'/'.join(allowed)})" for tc, allowed in exp.items() if got.get(tc) not in allowed]
    return ratio_result(len(exp) - len(wrong), len(exp), 0.66, "failures categorised correctly", wrong)


def recurring(output, context):
    """AC-EA-05: failures sharing a signature are grouped as a recurring failure."""
    obj, err = _obj(output)
    if err:
        return fail_unparsed(err)
    groups = expected_of(context).get("recurring_groups", [])
    reported = [set(r.get("test_case_ids", [])) for r in obj.get("recurring_failures", [])]
    missing = [",".join(g) for g in groups if not any(set(g) <= r for r in reported)]
    return ratio_result(len(groups) - len(missing), len(groups), 1.0, "recurring failure groups identified", missing)
