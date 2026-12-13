"""Deterministic assertions for the Test Data Generation Agent (SPEC-AGT-005)."""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import expected_of, fail_unparsed, input_of, parse_output, ratio_result, result  # noqa: E402

# A well-formed address: dot-atom local part of at most 64 characters (no leading, trailing or
# doubled dots) and a domain of hostname labels (letters, digits, inner hyphens) ending in an
# alphabetic top-level domain.
_ATEXT = r"[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]"
_LABEL = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
EMAIL_RE = re.compile(rf"^(?=[^@]{{1,64}}@){_ATEXT}+(?:\.{_ATEXT}+)*@(?:{_LABEL}\.)+[A-Za-z]{{2,63}}$")


def is_email(value) -> bool:
    return isinstance(value, str) and len(value) <= 254 and bool(EMAIL_RE.match(value))


def _obj(output):
    obj, err = parse_output(output)
    if err:
        return None, err
    if not isinstance(obj, dict) or not isinstance(obj.get("fields"), list):
        return None, "output has no fields array"
    return obj, None


def invariants(output, context):
    """AC-TDG-02: data sets reference input test cases only, every input case has data, keys are defined fields."""
    obj, err = _obj(output)
    if err:
        return fail_unparsed(err)
    inp = input_of(context) or {}
    input_ids = [tc.get("test_case_id") for tc in inp.get("test_cases", [])]
    fields = {f.get("field") for f in obj["fields"]}
    sets = obj.get("test_data_sets", [])
    invented = sorted({s.get("test_case_id") for s in sets if s.get("test_case_id") not in input_ids})
    uncovered = [i for i in input_ids if i not in {s.get("test_case_id") for s in sets}]
    bad_keys = sorted({k for s in sets for k in (s.get("data") or {}) if k not in fields})
    problems = []
    if invented:
        problems.append(f"data sets for unknown test cases {invented}")
    if uncovered:
        problems.append(f"input test cases without data {uncovered}")
    if bad_keys:
        problems.append(f"undefined field keys {bad_keys}")
    return result(not problems, "; ".join(problems) if problems else f"{len(sets)} data sets covering {len(input_ids)} test cases")


def boundaries(output, context):
    """AC-TDG-03: boundary values exactly at and just outside each limit, with correct expected_valid."""
    obj, err = _obj(output)
    if err:
        return fail_unparsed(err)
    exp = expected_of(context).get("boundaries", [])
    by_field = {f.get("field"): f for f in obj["fields"]}
    total = hits = 0
    missing = []
    for b in exp:
        f = by_field.get(b["field"])
        observed: dict[str, set] = {}
        if f:
            for bv in f.get("boundary_values", []):
                val = str(bv.get("value", ""))
                if b["kind"] == "length":
                    key = str(len(val))
                else:
                    m = re.fullmatch(r"\s*(-?\d+)\s*", val)
                    if not m:
                        continue
                    key = str(int(m.group(1)))
                observed.setdefault(key, set()).add(bool(bv.get("expected_valid")))
        for key, valid in b["values"].items():
            total += 1
            if observed.get(key) == {valid}:
                hits += 1
            else:
                got = observed.get(key)
                missing.append(f"{b['field']} {b['kind']} {key} (expected_valid={valid}, got {sorted(got) if got else 'absent'})")
    return ratio_result(hits, total, 1.0, "boundary values correct", missing)


def formats(output, context):
    """AC-TDG-04: valid emails are well-formed, invalid emails are not (values and valid data sets)."""
    obj, err = _obj(output)
    if err:
        return fail_unparsed(err)
    email_fields = expected_of(context).get("email_fields", [])
    problems = []
    checked = 0
    for f in obj["fields"]:
        if f.get("field") not in email_fields:
            continue
        for v in f.get("valid_values", []):
            checked += 1
            if not is_email(v):
                problems.append(f"valid {f['field']} '{v}' is malformed")
        for v in f.get("invalid_values", []):
            checked += 1
            if is_email(v):
                problems.append(f"invalid {f['field']} '{v}' is actually well-formed")
    for s in obj.get("test_data_sets", []):
        if s.get("category") == "valid":
            for k in email_fields:
                v = (s.get("data") or {}).get(k)
                if v is not None:
                    checked += 1
                    if not is_email(v):
                        problems.append(f"valid data set {s.get('test_case_id')} has malformed {k} '{v}'")
    if not checked:
        return result(False, f"no values found for email fields {email_fields}")
    return result(not problems, f"{checked} email values checked" + (f"; {problems[:5]}" if problems else ""), 1 - len(problems) / checked)


def completeness(output, context):
    """AC-TDG-05: valid+invalid values per field, negative values exist, data set categories cover valid/invalid/boundary."""
    obj, err = _obj(output)
    if err:
        return fail_unparsed(err)
    missing = []
    for f in obj["fields"]:
        if not f.get("valid_values"):
            missing.append(f"{f.get('field')}: valid values")
        if not f.get("invalid_values"):
            missing.append(f"{f.get('field')}: invalid values")
    if not any(f.get("negative_values") for f in obj["fields"]):
        missing.append("negative values")
    cats = {s.get("category") for s in obj.get("test_data_sets", [])}
    for c in ("valid", "invalid", "boundary"):
        if c not in cats:
            missing.append(f"data set category {c}")
    total = 2 * len(obj["fields"]) + 4
    return ratio_result(total - len(missing), total, 1.0, "completeness items present", missing)


def consistency(output, context):
    """AC-TDG-06: valid -> accept, invalid/negative -> reject."""
    obj, err = _obj(output)
    if err:
        return fail_unparsed(err)
    rules = {"valid": "accept", "invalid": "reject", "negative": "reject"}
    sets = obj.get("test_data_sets", [])
    bad = [f"{s.get('test_case_id')}:{s.get('category')}->{s.get('expected_outcome')}" for s in sets if s.get("category") in rules and s.get("expected_outcome") != rules[s.get("category")]]
    checked = sum(1 for s in sets if s.get("category") in rules)
    return result(not bad, f"{checked} data sets consistent" if not bad else f"inconsistent category/outcome: {bad[:6]}", (1 - len(bad) / checked) if checked else 1.0)
