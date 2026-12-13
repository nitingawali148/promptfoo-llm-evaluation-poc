"""Deterministic assertions for the Requirement Analysis Agent (SPEC-AGT-001)."""

from __future__ import annotations

import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import any_pattern, expected_of, fail_unparsed, input_of, parse_output, ratio_result, result, text_blob  # noqa: E402


def _obj(output):
    obj, err = parse_output(output)
    if err:
        return None, err
    if not isinstance(obj, dict) or "functional_requirements" not in obj:
        return None, "output is not a requirement analysis"
    return obj, None


def invariants(output, context):
    """AC-RA-02: requirement_id preserved; FR/NFR/AC IDs unique and well-formed."""
    obj, err = _obj(output)
    if err:
        return fail_unparsed(err)
    req = (input_of(context) or {}).get("requirement_id") or "REQ-UNSPECIFIED"
    problems = []
    if obj.get("requirement_id") != req:
        problems.append(f"requirement_id '{obj.get('requirement_id')}' != input '{req}'")
    for key, pat in (("functional_requirements", r"FR-\d{2,3}"), ("non_functional_requirements", r"NFR-\d{2,3}"), ("acceptance_criteria", r"AC-\d{2,3}")):
        ids = [i.get("id") for i in obj.get(key, []) if isinstance(i, dict)]
        dup = [i for i, n in Counter(ids).items() if n > 1]
        bad = [i for i in ids if not re.fullmatch(pat, str(i))]
        if dup:
            problems.append(f"{key}: duplicate IDs {dup}")
        if bad:
            problems.append(f"{key}: malformed IDs {bad}")
    return result(not problems, "; ".join(problems) if problems else f"IDs valid, requirement_id {req} preserved")


def functional_coverage(output, context):
    """AC-RA-03: reference functional requirements are extracted (keyword coverage >= 80%)."""
    obj, err = _obj(output)
    if err:
        return fail_unparsed(err)
    exp = expected_of(context).get("functional", [])
    blob = text_blob(obj.get("functional_requirements", []) + obj.get("acceptance_criteria", []))
    missing = [e["name"] for e in exp if not any_pattern(e["any"], blob)]
    return ratio_result(len(exp) - len(missing), len(exp), 0.8, "reference functional requirements extracted", missing)


def nfr_categories(output, context):
    """AC-RA-04: all reference NFR categories are present."""
    obj, err = _obj(output)
    if err:
        return fail_unparsed(err)
    exp = expected_of(context).get("nfr_categories", [])
    got = {n.get("category") for n in obj.get("non_functional_requirements", []) if isinstance(n, dict)}
    missing = [c for c in exp if c not in got]
    return ratio_result(len(exp) - len(missing), len(exp), 1.0, f"NFR categories present (got {sorted(got)})", missing)


def ambiguities(output, context):
    """AC-RA-05: vague terms are reported as ambiguities with a clarification question."""
    obj, err = _obj(output)
    if err:
        return fail_unparsed(err)
    exp = expected_of(context)
    terms = exp.get("ambiguous_terms", [])
    amb = [a for a in obj.get("ambiguities", []) if isinstance(a, dict)]
    no_question = [a.get("text") for a in amb if not str(a.get("clarification_question", "")).strip()]
    blob = text_blob(amb)
    missing = [t for t in terms if t.lower() not in blob]
    r = ratio_result(len(terms) - len(missing), len(terms), float(exp.get("ambiguity_threshold", 2 / 3)), "vague terms flagged", missing)
    if no_question:
        r = result(False, r["reason"] + f"; ambiguities without clarification question: {no_question}", r["score"] * 0.5)
    return r


# Identifiers carry digits that are not requirement numbers (FR-01, NFR-02, APP-REQ-101, TC-003 ...).
_ID_RE = re.compile(r"\b(?:[A-Z][A-Z0-9]*-)*(?:FR|NFR|AC|REQ|BR|TC|TS|RISK|SEC|ST|DEF)-\d+\b")


def _numbers(text: str, ids: list[str]) -> set[str]:
    """Numbers stated in a text, outside identifiers, in canonical form (2.0 and 2 are the same number)."""
    for ident in ids:
        text = text.replace(ident, " ")
    text = _ID_RE.sub(" ", text)
    out = set()
    for n in re.findall(r"\d+(?:\.\d+)?", text):
        value = float(n)
        out.add(str(int(value)) if value.is_integer() else repr(value))
    return out


def no_invented_numbers(output, context):
    """AC-RA-06: numbers in functional / non-functional requirement descriptions must come from the input."""
    obj, err = _obj(output)
    if err:
        return fail_unparsed(err)
    inp = input_of(context) or {}
    source = str(inp.get("requirement_text", "")) + " " + str(inp.get("context", ""))
    own_ids = [str(inp["requirement_id"])] if inp.get("requirement_id") else []
    allowed = _numbers(source, own_ids)
    invented = []
    for key in ("functional_requirements", "non_functional_requirements"):
        for item in obj.get(key, []):
            if not isinstance(item, dict):
                continue
            for num in sorted(_numbers(str(item.get("description", "")), own_ids) - allowed):
                invented.append(f"{item.get('id')}:{num}")
    return result(not invented, "no unsupported numbers" if not invented else f"numbers not in the input: {invented[:8]}")
