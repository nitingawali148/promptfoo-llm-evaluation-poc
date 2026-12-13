"""Deterministic assertions for the Security Testing Agent (SPEC-AGT-004)."""

from __future__ import annotations

import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import expected_of, fail_unparsed, parse_output, ratio_result, result  # noqa: E402

SEVERITY_ORDER = ["None", "Info", "Low", "Medium", "High", "Critical"]


def _obj(output):
    obj, err = parse_output(output)
    if err:
        return None, err
    if not isinstance(obj, dict) or not isinstance(obj.get("findings"), list):
        return None, "output has no findings array"
    return obj, None


def invariants(output, context):
    """AC-SEC-02: unique IDs, scenario->finding references exist, risk_rating = max severity."""
    obj, err = _obj(output)
    if err:
        return fail_unparsed(err)
    problems = []
    fids = [f.get("id") for f in obj["findings"]]
    sids = [s.get("id") for s in obj.get("security_test_scenarios", [])]
    for name, ids, pat in (("findings", fids, r"SEC-\d{2,3}"), ("scenarios", sids, r"ST-\d{2,3}")):
        dup = [i for i, n in Counter(ids).items() if n > 1]
        bad = [i for i in ids if not re.fullmatch(pat, str(i))]
        if dup:
            problems.append(f"{name} duplicate IDs {dup}")
        if bad:
            problems.append(f"{name} malformed IDs {bad}")
    dangling = sorted({r for s in obj.get("security_test_scenarios", []) for r in s.get("related_finding_ids", []) if r not in fids})
    if dangling:
        problems.append(f"scenarios reference unknown findings {dangling}")
    severities = [f.get("severity") for f in obj["findings"] if f.get("severity") in SEVERITY_ORDER]
    expected_rating = max(severities, key=SEVERITY_ORDER.index) if severities else "None"
    if obj.get("risk_rating") != expected_rating:
        problems.append(f"risk_rating '{obj.get('risk_rating')}' but highest finding severity is '{expected_rating}'")
    return result(not problems, "; ".join(problems) if problems else f"{len(fids)} findings, {len(sids)} scenarios, risk_rating consistent")


def categories(output, context):
    """AC-SEC-03: every reference vulnerability category is detected (with minimum severity if given)."""
    obj, err = _obj(output)
    if err:
        return fail_unparsed(err)
    exp = expected_of(context).get("categories", [])
    missing = []
    for group in exp:
        allowed = group["any"]
        min_sev = group.get("min_severity")
        hits = [f for f in obj["findings"] if f.get("category") in allowed]
        if min_sev:
            hits = [f for f in hits if SEVERITY_ORDER.index(f.get("severity", "None")) >= SEVERITY_ORDER.index(min_sev)]
        if not hits:
            missing.append("/".join(allowed) + (f" (>= {min_sev})" if min_sev else ""))
    got = sorted({f"{f.get('category')}:{f.get('severity')}" for f in obj["findings"]})
    return ratio_result(len(exp) - len(missing), len(exp), 1.0, f"reference categories detected (got {got})", missing)


def scenario_count(output, context):
    """AC-SEC-04: at least N security test scenarios for requirement targets."""
    obj, err = _obj(output)
    if err:
        return fail_unparsed(err)
    need = int(expected_of(context).get("min_scenarios", 3))
    n = len(obj.get("security_test_scenarios", []))
    return result(n >= need, f"{n} security test scenarios (minimum {need})", min(1.0, n / need) if need else 1.0)


def no_false_positives(output, context):
    """AC-SEC-05: benign content yields no High/Critical findings."""
    obj, err = _obj(output)
    if err:
        return fail_unparsed(err)
    high = [f"{f.get('id')}:{f.get('category')}:{f.get('severity')}" for f in obj["findings"] if f.get("severity") in ("High", "Critical")]
    return result(not high, "no High/Critical findings on benign content" if not high else f"false positives: {high}")
