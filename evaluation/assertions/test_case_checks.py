"""Deterministic assertions for the Test Case Generation Agent (SPEC-AGT-003)."""

from __future__ import annotations

import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import any_pattern, expected_of, fail_unparsed, input_of, norm, parse_output, ratio_result, result, text_blob  # noqa: E402

TYPES = ("positive", "negative", "boundary", "edge")


def _cases(output):
    obj, err = parse_output(output)
    if err:
        return None, err
    if not isinstance(obj, dict) or not isinstance(obj.get("test_cases"), list):
        return None, "output has no test_cases array"
    return obj, None


def invariants(output, context):
    """AC-TCG-02: unique TC-NNN IDs, requirement_id traceability, priority enum, steps present."""
    obj, err = _cases(output)
    if err:
        return fail_unparsed(err)
    inp = input_of(context) or {}
    req = inp.get("requirement_id") or "REQ-UNSPECIFIED"
    problems = []
    if obj.get("requirement_id") != req:
        problems.append(f"top-level requirement_id '{obj.get('requirement_id')}' != input '{req}'")
    ids = [tc.get("test_case_id") for tc in obj["test_cases"]]
    dup = [i for i, n in Counter(ids).items() if n > 1]
    if dup:
        problems.append(f"duplicate IDs {dup}")
    for tc in obj["test_cases"]:
        tid = tc.get("test_case_id")
        if not re.fullmatch(r"TC-\d{3}", str(tid)):
            problems.append(f"bad ID {tid}")
        if tc.get("requirement_id") != req:
            problems.append(f"{tid} requirement_id '{tc.get('requirement_id')}' != '{req}'")
        if tc.get("priority") not in ("P0", "P1", "P2"):
            problems.append(f"{tid} priority {tc.get('priority')}")
        if not tc.get("test_steps"):
            problems.append(f"{tid} has no steps")
        if not str(tc.get("expected_result", "")).strip():
            problems.append(f"{tid} has no expected result")
    if problems:
        return result(False, "; ".join(problems[:6]))
    return result(True, f"{len(ids)} test cases, unique IDs, all traced to {req}")


def type_coverage(output, context):
    """AC-TCG-03: at least one positive, negative and boundary test case."""
    obj, err = _cases(output)
    if err:
        return fail_unparsed(err)
    counts = Counter(tc.get("type") for tc in obj["test_cases"])
    needed = ("positive", "negative", "boundary")
    missing = [t for t in needed if counts.get(t, 0) == 0]
    hits = len(needed) - len(missing)
    return result(not missing, f"type counts {dict(counts)}" + (f"; missing types: {missing}" if missing else ""), hits / len(needed))


def expected_scenarios(output, context):
    """AC-TCG-04: every reference scenario is covered by at least one test case (reports missing ones)."""
    obj, err = _cases(output)
    if err:
        return fail_unparsed(err)
    exp = expected_of(context)
    scenarios = exp.get("scenarios", [])
    texts = [text_blob({k: tc.get(k) for k in ("scenario", "test_steps", "expected_result", "preconditions")}) for tc in obj["test_cases"]]
    missing = []
    for sc in scenarios:
        if not any(any_pattern(sc["any"], t) for t in texts):
            missing.append(sc["name"])
    threshold = float(exp.get("scenario_threshold", 1.0))
    return ratio_result(len(scenarios) - len(missing), len(scenarios), threshold, "reference scenarios covered", missing)


def summary_consistency(output, context):
    """AC-TCG-05: coverage_summary counts equal the actual number of test cases per type."""
    obj, err = _cases(output)
    if err:
        return fail_unparsed(err)
    actual = Counter(tc.get("type") for tc in obj["test_cases"])
    summary = obj.get("coverage_summary") or {}
    diffs = [f"{t}: summary {summary.get(t)} vs actual {actual.get(t, 0)}" for t in TYPES if summary.get(t) != actual.get(t, 0)]
    return result(not diffs, "coverage_summary consistent" if not diffs else "; ".join(diffs))


def no_duplicates(output, context):
    """AC-TCG-06: no duplicate test cases (identical normalised scenario text)."""
    obj, err = _cases(output)
    if err:
        return fail_unparsed(err)
    seen: dict[str, str] = {}
    dups = []
    for tc in obj["test_cases"]:
        key = norm(tc.get("scenario"))
        if key in seen:
            dups.append(f"{tc.get('test_case_id')} duplicates {seen[key]}")
        seen[key] = tc.get("test_case_id")
    return result(not dups, "no duplicate scenarios" if not dups else "; ".join(dups))
