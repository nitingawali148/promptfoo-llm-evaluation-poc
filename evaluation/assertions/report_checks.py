"""Deterministic assertions for the QA Report Generation Agent (SPEC-AGT-008).

The expected metrics and readiness verdict are recomputed here independently from
the spec's metric and readiness rules (not by importing the agent's own code).
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import fail_unparsed, input_of, parse_output, ratio_result, result  # noqa: E402

ARTIFACTS = {
    "requirement_analysis": "requirement_analysis",
    "test_plan": "test_planning",
    "test_cases": "test_case_generation",
    "security_assessment": "security_testing",
    "test_data": "test_data_generation",
    "execution_analysis": "execution_analysis",
    "defect_report": "defect_analysis",
}


def _obj(output):
    obj, err = parse_output(output)
    if err:
        return None, err
    if not isinstance(obj, dict) or "metrics" not in obj:
        return None, "output has no metrics"
    return obj, None


def expected_metrics(inp: dict) -> dict:
    def n(art, key):
        return len(art.get(key, [])) if isinstance(art, dict) else None

    ra, tp, tc = inp.get("requirement_analysis"), inp.get("test_plan"), inp.get("test_cases")
    sec, ea, dr = inp.get("security_assessment"), inp.get("execution_analysis"), inp.get("defect_report")
    s = ea.get("summary") if isinstance(ea, dict) else None
    findings = sec.get("findings", []) if isinstance(sec, dict) else None
    defects = dr.get("defects", []) if isinstance(dr, dict) else None
    return {
        "requirements_analyzed": 1 if isinstance(ra, dict) else None,
        "functional_requirements": n(ra, "functional_requirements"),
        "test_scenarios": n(tp, "test_scenarios"),
        "test_cases": n(tc, "test_cases"),
        "security_findings": len(findings) if findings is not None else None,
        "high_or_critical_security_findings": len([f for f in findings if f.get("severity") in ("High", "Critical")]) if findings is not None else None,
        "tests_executed": s["total"] if s else None,
        "tests_passed": s["passed"] if s else None,
        "tests_failed": s["failed"] + s["errors"] if s else None,
        "pass_rate": s["pass_rate"] if s else None,
        "defects": len(defects) if defects is not None else None,
        "critical_defects": len([d for d in defects if d.get("severity") == "Critical"]) if defects is not None else None,
    }


def expected_readiness(inp: dict) -> str:
    m = expected_metrics(inp)
    violations = [v for e in inp.get("evaluation_summary", []) for v in e.get("spec_violations", [])]
    if (m["critical_defects"] or 0) > 0 or (m["pass_rate"] is not None and m["pass_rate"] < 80):
        return "Not ready"
    if m["tests_executed"] is not None and m["tests_failed"] == 0 and (m["defects"] or 0) == 0 and (m["high_or_critical_security_findings"] or 0) == 0 and not violations:
        return "Ready"
    return "Ready with risks"


def metrics(output, context):
    """AC-RPT-02: metrics equal the spec metric rules applied to the input."""
    obj, err = _obj(output)
    if err:
        return fail_unparsed(err)
    exp = expected_metrics(input_of(context) or {})
    got = obj.get("metrics") or {}
    wrong = []
    for k, v in exp.items():
        g = got.get(k)
        if v is None or g is None:
            ok = v is None and g is None
        else:
            ok = abs(float(g) - float(v)) <= 0.05
        if not ok:
            wrong.append(f"{k}: {g} (expected {v})")
    return ratio_result(len(exp) - len(wrong), len(exp), 1.0, "metrics correct", wrong)


def agent_results(output, context):
    """AC-RPT-03: all 7 upstream agents listed with the correct completed / not_run status."""
    obj, err = _obj(output)
    if err:
        return fail_unparsed(err)
    inp = input_of(context) or {}
    expected = {agent: ("completed" if key in inp else "not_run") for key, agent in ARTIFACTS.items()}
    got = {a.get("agent_id"): a.get("status") for a in obj.get("agent_results", [])}
    wrong = [f"{a}: {got.get(a)} (expected {s})" for a, s in expected.items() if got.get(a) != s]
    return ratio_result(7 - len(wrong), 7, 1.0, "agent statuses correct", wrong)


def evaluation_traceability(output, context):
    """AC-RPT-04: non-compliant agents and spec violations are reported."""
    obj, err = _obj(output)
    if err:
        return fail_unparsed(err)
    summ = (input_of(context) or {}).get("evaluation_summary", [])
    failed_agents = {f.get("agent_id") for f in obj.get("failed_evaluations", [])}
    viol = obj.get("specification_violations", [])
    missing = []
    for e in summ:
        if e.get("compliant") is False and e.get("agent_id") not in failed_agents:
            missing.append(f"{e.get('agent_id')} missing from failed_evaluations")
        for v in e.get("spec_violations", []):
            crit = v.split(":")[0].strip()
            if not any(x.get("agent_id") == e.get("agent_id") and crit in (x.get("criterion", "") + " " + x.get("detail", "")) for x in viol):
                missing.append(f"violation {crit} of {e.get('agent_id')} not reported")
    total = sum(1 for e in summ if e.get("compliant") is False) + sum(len(e.get("spec_violations", [])) for e in summ)
    if total == 0:
        extra = [f.get("agent_id") for f in obj.get("failed_evaluations", [])]
        return result(not extra, "no evaluation failures in input" + (f"; but reported {extra}" if extra else ""))
    return ratio_result(total - len(missing), total, 1.0, "evaluation failures reported", missing)


def readiness(output, context):
    """AC-RPT-05: release_readiness follows the readiness rules."""
    obj, err = _obj(output)
    if err:
        return fail_unparsed(err)
    exp = expected_readiness(input_of(context) or {})
    got = obj.get("release_readiness")
    return result(got == exp, f"release_readiness '{got}' (rules give '{exp}')")
