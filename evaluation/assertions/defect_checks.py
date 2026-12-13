"""Deterministic assertions for the Defect Analysis Agent (SPEC-AGT-007)."""

from __future__ import annotations

import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import expected_of, fail_unparsed, input_of, parse_output, ratio_result, result  # noqa: E402


def _obj(output):
    obj, err = parse_output(output)
    if err:
        return None, err
    if not isinstance(obj, dict) or not isinstance(obj.get("defects"), list):
        return None, "output has no defects array"
    return obj, None


def _defect_for(obj, tc_id):
    return next((d for d in obj["defects"] if tc_id in d.get("related_test_case_ids", [])), None)


def invariants(output, context):
    """AC-DA-02: unique DEF-NNN IDs; every input failure accounted for; IDs only from input."""
    obj, err = _obj(output)
    if err:
        return fail_unparsed(err)
    inp = input_of(context) or {}
    tc_ids = {r["test_case_id"] for r in inp.get("failed_results", [])}
    req_ids = {r["requirement_id"] for r in inp.get("failed_results", []) if r.get("requirement_id")}
    problems = []
    ids = [d.get("defect_id") for d in obj["defects"]]
    dup = [i for i, n in Counter(ids).items() if n > 1]
    bad = [i for i in ids if not re.fullmatch(r"DEF-\d{3}", str(i))]
    if dup:
        problems.append(f"duplicate defect IDs {dup}")
    if bad:
        problems.append(f"malformed defect IDs {bad}")
    referenced = {t for d in obj["defects"] for t in d.get("related_test_case_ids", [])} | {n.get("test_case_id") for n in obj.get("not_defects", [])}
    unaccounted = sorted(tc_ids - referenced)
    invented_tc = sorted(referenced - tc_ids)
    invented_req = sorted({r for d in obj["defects"] for r in d.get("related_requirement_ids", [])} - req_ids)
    if unaccounted:
        problems.append(f"failures not accounted for {unaccounted}")
    if invented_tc:
        problems.append(f"unknown test case IDs {invented_tc}")
    if invented_req:
        problems.append(f"unknown requirement IDs {invented_req}")
    return result(not problems, "; ".join(problems) if problems else f"{len(ids)} defects, all {len(tc_ids)} failures accounted for")


def severity(output, context):
    """AC-DA-03: severities within expected ranges; non-product failures classified as not_defects."""
    obj, err = _obj(output)
    if err:
        return fail_unparsed(err)
    exp = expected_of(context)
    checks = 0
    wrong = []
    for tc, allowed in exp.get("severity", {}).items():
        checks += 1
        d = _defect_for(obj, tc)
        if not d or d.get("severity") not in allowed:
            wrong.append(f"{tc}: {d.get('severity') if d else 'no defect'} (expected {'/'.join(allowed)})")
    not_defect_ids = {n.get("test_case_id") for n in obj.get("not_defects", [])}
    for tc in exp.get("not_defects", []):
        checks += 1
        if tc not in not_defect_ids or _defect_for(obj, tc):
            wrong.append(f"{tc}: should be classified as not a product defect")
    return ratio_result(checks - len(wrong), checks, 1.0, "severity/classification checks", wrong)


def duplicates(output, context):
    """AC-DA-04: same-root-cause failures grouped; duplicates of existing defects flagged."""
    obj, err = _obj(output)
    if err:
        return fail_unparsed(err)
    exp = expected_of(context)
    checks = 0
    wrong = []
    for group in exp.get("same_defect", []):
        checks += 1
        defects = {(_defect_for(obj, tc) or {}).get("defect_id") for tc in group}
        if len(defects) != 1 or None in defects:
            wrong.append(f"{'+'.join(group)} not grouped into one defect")
    for tc, existing in exp.get("duplicate_of", {}).items():
        checks += 1
        d = _defect_for(obj, tc)
        if not d or d.get("duplicate_of") != existing:
            wrong.append(f"{tc}: duplicate_of {d.get('duplicate_of') if d else None} (expected {existing})")
    return ratio_result(checks - len(wrong), checks, 1.0, "duplicate detection checks", wrong)


def defect_completeness(output, context):
    """AC-DA-05: every defect has >= 2 steps and non-empty expected/actual/RCA."""
    obj, err = _obj(output)
    if err:
        return fail_unparsed(err)
    problems = []
    for d in obj["defects"]:
        if len(d.get("steps_to_reproduce", [])) < 2:
            problems.append(f"{d.get('defect_id')}: fewer than 2 steps")
        for k in ("title", "description", "expected_result", "actual_result", "root_cause_analysis"):
            if not str(d.get(k, "")).strip():
                problems.append(f"{d.get('defect_id')}: empty {k}")
    n = max(1, len(obj["defects"]))
    return result(not problems, "all defects complete" if not problems else "; ".join(problems[:6]), max(0.0, 1 - len(problems) / (n * 6)))
