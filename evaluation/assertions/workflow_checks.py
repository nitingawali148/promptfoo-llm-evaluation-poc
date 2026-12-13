"""Deterministic assertions for the end-to-end LangGraph workflow (SPEC-WF-001)."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import expected_of, fail_unparsed, input_of, load_spec, parse_output, ratio_result, result, schema_errors  # noqa: E402

AGENTS = [
    "requirement_analysis",
    "test_planning",
    "test_case_generation",
    "security_testing",
    "test_data_generation",
    "execution_analysis",
    "defect_analysis",
    "report_generation",
]


def _state(output):
    obj, err = parse_output(output)
    if err:
        return None, err
    if not isinstance(obj, dict) or "statuses" not in obj:
        return None, "output is not a workflow state"
    return obj, None


def agents_completed(output, context):
    """AC-WF-01: every agent expected for the scenario completed."""
    st, err = _state(output)
    if err:
        return fail_unparsed(err)
    expected = expected_of(context).get("completed", [])
    bad = [f"{a}={st['statuses'].get(a)}" for a in expected if st["statuses"].get(a) != "completed"]
    if st.get("errors"):
        bad.append(f"errors: {[e.get('code') + ':' + str(e.get('agent_id')) for e in st['errors']]}")
    return ratio_result(len(expected) - len([b for b in bad if '=' in b]), len(expected), 1.0, "expected agents completed", bad)


def routing(output, context):
    """AC-WF-02: execution/defect analysis only run when execution results / failures exist."""
    st, err = _state(output)
    if err:
        return fail_unparsed(err)
    s = st["statuses"]
    problems = []
    supplied = st.get("execution_results_supplied")
    if supplied and s.get("execution_analysis") != "completed":
        problems.append(f"execution results supplied but execution_analysis={s.get('execution_analysis')}")
    if not supplied:
        if s.get("execution_analysis") != "skipped" or "no execution results" not in str(st["skip_reasons"].get("execution_analysis", "")):
            problems.append(f"no execution results but execution_analysis={s.get('execution_analysis')} ({st['skip_reasons'].get('execution_analysis')})")
    ea = st["outputs"].get("execution_analysis") or {}
    has_failures = bool(isinstance(ea, dict) and ea.get("failures"))
    if has_failures and s.get("defect_analysis") != "completed":
        problems.append(f"failures found but defect_analysis={s.get('defect_analysis')}")
    if not has_failures and s.get("defect_analysis") not in ("skipped", None):
        problems.append(f"no failures but defect_analysis={s.get('defect_analysis')}")
    return result(not problems, "; ".join(problems) if problems else f"routing correct (execution results supplied={bool(supplied)}, failures={has_failures})")


def traceability(output, context):
    """AC-WF-03: test cases trace to the requirement, test data to test cases, defects to failures."""
    st, err = _state(output)
    if err:
        return fail_unparsed(err)
    out = st["outputs"]
    req = (input_of(context) or {}).get("requirement_id")
    problems = []
    checks = 0
    tcg = out.get("test_case_generation") or {}
    tc_ids = {t.get("test_case_id") for t in tcg.get("test_cases", [])}
    if tcg:
        checks += 1
        wrong = [t.get("test_case_id") for t in tcg.get("test_cases", []) if t.get("requirement_id") != req]
        if tcg.get("requirement_id") != req or wrong:
            problems.append(f"test cases not traced to {req}: {wrong[:5]}")
    tdg = out.get("test_data_generation") or {}
    if tdg:
        checks += 1
        unknown = sorted({s.get("test_case_id") for s in tdg.get("test_data_sets", [])} - tc_ids)
        if unknown:
            problems.append(f"test data for unknown test cases {unknown}")
    ea = out.get("execution_analysis") or {}
    da = out.get("defect_analysis") or {}
    if da:
        checks += 1
        failures = {f.get("test_case_id") for f in ea.get("failures", [])}
        unknown = sorted({t for d in da.get("defects", []) for t in d.get("related_test_case_ids", [])} - failures)
        if unknown:
            problems.append(f"defects reference non-failed tests {unknown}")
    if checks == 0:
        return result(False, "no outputs to trace")
    return ratio_result(checks - len(problems), checks, 1.0, "traceability links valid", problems)


def output_schemas(output, context):
    """AC-WF-04: every agent output validates against its specification's output schema."""
    st, err = _state(output)
    if err:
        return fail_unparsed(err)
    bad = []
    n = 0
    for agent_id, out in st["outputs"].items():
        if st["statuses"].get(agent_id) != "completed":
            continue
        n += 1
        errors = schema_errors(load_spec(agent_id).output_schema or {}, out)
        if errors:
            bad.append(f"{agent_id}: {errors[0]}")
    return ratio_result(n - len(bad), n, 1.0, "agent outputs schema-valid", bad)


def report_consistency(output, context):
    """AC-WF-05: report metrics match upstream outputs."""
    st, err = _state(output)
    if err:
        return fail_unparsed(err)
    out = st["outputs"]
    rpt = out.get("report_generation") or {}
    if not rpt:
        return result(False, "no report produced")
    m = rpt.get("metrics") or {}
    expected = {}
    if out.get("test_case_generation"):
        expected["test_cases"] = len(out["test_case_generation"].get("test_cases", []))
    if out.get("execution_analysis"):
        expected["tests_executed"] = (out["execution_analysis"].get("summary") or {}).get("total")
    if out.get("defect_analysis"):
        expected["defects"] = len(out["defect_analysis"].get("defects", []))
    if not out.get("execution_analysis"):
        expected["tests_executed"] = None
    wrong = [f"{k}: {m.get(k)} (expected {v})" for k, v in expected.items() if m.get(k) != v]
    return ratio_result(len(expected) - len(wrong), len(expected), 1.0, "report metrics consistent with upstream outputs", wrong)


def events_recorded(output, context):
    """AC-WF-07: every agent node has a start + terminal event, or a skip/block event."""
    st, err = _state(output)
    if err:
        return fail_unparsed(err)
    by_agent: dict[str, set] = {}
    for e in st.get("events", []):
        if e.get("agent_id"):
            by_agent.setdefault(e["agent_id"], set()).add(e["event_type"])
    missing = []
    for a in AGENTS:
        ev = by_agent.get(a, set())
        ok = ({"node_started"} <= ev and ev & {"agent_completed", "agent_failed"}) or ev & {"node_skipped", "node_blocked"}
        if not ok:
            missing.append(f"{a}: {sorted(ev)}")
    return ratio_result(len(AGENTS) - len(missing), len(AGENTS), 1.0, "agents with complete event trail", missing)
