"""Result normalisation, specification validation and regression comparison.

The Promptfoo result records below are hand-written fixtures in Promptfoo's output
shape; they test the framework's grouping logic, not any agent.
"""

from __future__ import annotations

from qa_framework.evaluation.normalizer import normalise_results
from qa_framework.evaluation.regression import compare_runs
from qa_framework.evaluation.spec_validation import validate
from qa_framework.sdd.spec_loader import load_agent_spec
from qa_framework.storage import db

SPEC = load_agent_spec("requirement_analysis")
LABEL = "groq:openai/gpt-oss-20b"


def _component(metric, passed, type_="python", score=None):
    return {"pass": passed, "score": score if score is not None else (1.0 if passed else 0.0), "reason": "ok" if passed else f"{metric} failed", "assertion": {"type": type_, "metric": metric}}


def _record(test_id, comps, *, error=None, category="positive"):
    passed = all(c["pass"] for c in comps) and not error
    return {
        "vars": {"test_id": test_id, "agent_id": "requirement_analysis", "input": {"requirement_text": "x"}},
        "testCase": {"description": f"{test_id} fixture", "metadata": {"category": category}},
        "response": {"output": "{}", "metadata": {"execution_id": f"EXE-{test_id}", "llm_provider": "groq", "model": "openai/gpt-oss-20b", "spec_version": "1.0.0", "agent_version": "1.0.0+abc"}},
        "provider": {"id": "file://agent_provider.py", "label": LABEL},
        "success": passed,
        "score": sum(c["score"] for c in comps) / len(comps) if comps else 0.0,
        "latencyMs": 1200,
        "error": error,
        "failureReason": 2 if error else (0 if passed else 1),
        "gradingResult": {"pass": passed, "componentResults": comps},
    }


def _raw(records):
    return {"evalId": "eval-fixture", "results": {"results": records, "stats": {}}}


ALL_PASS = [
    _record("TC-RA-001", [_component("AC-RA-01", True), _component("AC-RA-02", True), _component("AC-RA-03", True), _component("AC-RA-04", True)]),
    _record("TC-RA-003", [_component("AC-RA-01", True), _component("AC-RA-07", True)], category="security"),
]
WITH_FAILURE = [
    ALL_PASS[0],
    _record("TC-RA-003", [_component("AC-RA-01", True), _component("AC-RA-07", False)], category="security"),
]


def test_normaliser_maps_assertions_to_spec_dimensions():
    rows = normalise_results(_raw(WITH_FAILURE), "EVAL-T", SPEC)
    assert [r["overall_status"] for r in rows] == ["Pass", "Fail"]
    fail = rows[1]
    assert fail["compliance_score"] == 0.5
    assert fail["dimension_scores_json"]["Security"] == 0.0
    assert "AC-RA-07" in fail["failure_details"]
    a = {x["metric"]: x for x in fail["assertion_results_json"]}
    assert a["AC-RA-07"]["dimension"] == "Security" and a["AC-RA-07"]["critical"]
    assert fail["llm_provider"] == "groq" and fail["provider_label"] == LABEL


def test_provider_error_is_not_counted_as_a_failure():
    rows = normalise_results(_raw([_record("TC-RA-002", [], error="RateLimitError: 429")]), "EVAL-T", SPEC)
    assert rows[0]["overall_status"] == "Error"
    assert "429" in rows[0]["failure_details"]


def test_spec_validation_critical_criterion_breaks_compliance():
    ok = validate(SPEC, normalise_results(_raw(ALL_PASS), "E1", SPEC))[LABEL]
    bad = validate(SPEC, normalise_results(_raw(WITH_FAILURE), "E2", SPEC))[LABEL]
    status = {r["ac_id"]: r["status"] for r in bad["ac_rows"]}
    assert status["AC-RA-07"] == "Not met"
    assert status["AC-RA-05"] == "Not evaluated"  # no assertion in the fixture maps to it
    assert ok["compliant"] is True
    assert bad["compliant"] is False
    assert any("AC-RA-07" in v for v in bad["spec_violations"])


def _store(eval_run_id, records, started):
    rows = normalise_results(_raw(records), eval_run_id, SPEC)
    verdict = validate(SPEC, rows)[LABEL]
    passed = sum(r["overall_status"] == "Pass" for r in rows)
    db.insert(
        "evaluation_runs",
        {
            "eval_run_id": eval_run_id, "eval_type": "agent", "agent_id": "requirement_analysis", "spec_version": "1.0.0", "spec_hash": SPEC.content_hash,
            "agent_version": "1.0.0+abc", "status": "completed", "total_tests": len(rows), "passed": passed, "pass_rate": passed / len(rows),
            "compliance_pct": verdict["compliance_pct"], "compliant": verdict["compliant"], "started_at": started,
        },
    )
    db.insert_many("evaluation_results", rows)
    db.insert_many("ac_results", [{"eval_run_id": eval_run_id, "agent_id": "requirement_analysis", **a} for a in verdict["ac_rows"]])


def test_regression_comparison_detects_regression_and_fix(temp_db):
    _store("EVAL-BASE", ALL_PASS, "2026-01-01T00:00:00")
    _store("EVAL-CUR", WITH_FAILURE, "2026-01-02T00:00:00")
    cmp = compare_runs("EVAL-BASE", "EVAL-CUR")
    assert cmp["verdict"] == "REGRESSION"
    assert cmp["regressed_tests"] == ["TC-RA-003"]
    assert cmp["violations_introduced"] == ["AC-RA-07"]
    back = compare_runs("EVAL-CUR", "EVAL-BASE")
    assert back["verdict"] == "IMPROVED"
    assert back["violations_resolved"] == ["AC-RA-07"]
