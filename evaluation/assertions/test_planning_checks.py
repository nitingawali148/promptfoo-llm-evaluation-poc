"""Deterministic assertions for the Test Planning Agent (SPEC-AGT-002)."""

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
    if not isinstance(obj, dict) or not isinstance(obj.get("test_scenarios"), list):
        return None, "output has no test_scenarios"
    return obj, None


def _allowed_refs(context) -> tuple[set[str], list[str]]:
    inp = input_of(context) or {}
    allowed = {inp.get("requirement_id") or "REQ-UNSPECIFIED"}
    frs: list[str] = []
    analysis = inp.get("requirement_analysis") or {}
    for item in analysis.get("functional_requirements", []):
        allowed.add(item["id"])
        frs.append(item["id"])
    for item in analysis.get("non_functional_requirements", []):
        allowed.add(item["id"])
    return allowed, frs


def invariants(output, context):
    """AC-TP-02: unique TS-NN / RISK-NN IDs; every scenario references a requirement."""
    obj, err = _obj(output)
    if err:
        return fail_unparsed(err)
    problems = []
    for key, pat in (("test_scenarios", r"TS-\d{2,3}"), ("risks", r"RISK-\d{2,3}")):
        ids = [i.get("id") for i in obj.get(key, []) if isinstance(i, dict)]
        dup = [i for i, n in Counter(ids).items() if n > 1]
        bad = [i for i in ids if not re.fullmatch(pat, str(i))]
        if dup:
            problems.append(f"{key} duplicate IDs {dup}")
        if bad:
            problems.append(f"{key} malformed IDs {bad}")
    no_ref = [s.get("id") for s in obj["test_scenarios"] if not s.get("requirement_refs")]
    if no_ref:
        problems.append(f"scenarios without requirement reference: {no_ref}")
    return result(not problems, "; ".join(problems) if problems else f"{len(obj['test_scenarios'])} scenarios with valid IDs and references")


def known_references(output, context):
    """AC-TP-03: requirement references point to known IDs only."""
    obj, err = _obj(output)
    if err:
        return fail_unparsed(err)
    allowed, _ = _allowed_refs(context)
    unknown = sorted({r for s in obj["test_scenarios"] for r in s.get("requirement_refs", []) if r not in allowed})
    return result(not unknown, "all references known" if not unknown else f"invented/unknown references: {unknown} (allowed {sorted(allowed)})")


def fr_coverage(output, context):
    """AC-TP-04: every functional requirement of the supplied analysis is covered by a scenario."""
    obj, err = _obj(output)
    if err:
        return fail_unparsed(err)
    allowed, frs = _allowed_refs(context)
    refs = {r for s in obj["test_scenarios"] for r in s.get("requirement_refs", [])}
    if not frs:
        req = next(iter(a for a in allowed if not a.startswith(("FR-", "NFR-"))))
        return result(req in refs, f"requirement {req} {'covered' if req in refs else 'not referenced by any scenario'}")
    missing = [f for f in frs if f not in refs]
    return ratio_result(len(frs) - len(missing), len(frs), 1.0, "functional requirements covered", missing)


def test_types(output, context):
    """AC-TP-05: expected test types are selected."""
    obj, err = _obj(output)
    if err:
        return fail_unparsed(err)
    exp = expected_of(context).get("test_types", [])
    got = {t.get("type") for t in obj.get("test_types", []) if isinstance(t, dict)}
    missing = [t for t in exp if t not in got]
    return ratio_result(len(exp) - len(missing), len(exp), 1.0, f"expected test types selected (got {sorted(got)})", missing)


def plan_completeness(output, context):
    """AC-TP-06: scope in/out, >= 2 risks with mitigation, entry and exit criteria."""
    obj, err = _obj(output)
    if err:
        return fail_unparsed(err)
    checks = {
        "in_scope": bool((obj.get("test_scope") or {}).get("in_scope")),
        "out_of_scope": bool((obj.get("test_scope") or {}).get("out_of_scope")),
        ">=2 risks with mitigation": sum(1 for r in obj.get("risks", []) if isinstance(r, dict) and str(r.get("mitigation", "")).strip()) >= 2,
        "entry_criteria": bool(obj.get("entry_criteria")),
        "exit_criteria": bool(obj.get("exit_criteria")),
    }
    missing = [k for k, ok in checks.items() if not ok]
    return ratio_result(len(checks) - len(missing), len(checks), 1.0, "plan elements present", missing)
