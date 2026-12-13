"""Promptfoo card dashboard (catalog, card verdicts, API), judge selection and the review fixes.

No test calls an LLM or the Promptfoo CLI: card results are built from hand-written
Promptfoo-shaped records stored in a temporary database.
"""

from __future__ import annotations

import pytest

from qa_framework import config
from qa_framework.evaluation import config_builder, judges
from qa_framework.evaluation.normalizer import normalise_results
from qa_framework.evaluation.regression import compare_runs, is_full_run, latest_run
from qa_framework.evaluation.spec_validation import validate
from qa_framework.sdd.spec_loader import load_agent_spec
from qa_framework.storage import db
from tests.test_evaluation_pipeline import ALL_PASS, LABEL, SPEC, WITH_FAILURE, _component, _raw, _record


def _store(eval_run_id, records, started, *, eval_type="agent", metrics=None, targets=None):
    rows = normalise_results(_raw(records), eval_run_id, SPEC)
    verdict = validate(SPEC, rows)
    passed = sum(r["overall_status"] == "Pass" for r in rows)
    db.insert(
        "evaluation_runs",
        {
            "eval_run_id": eval_run_id, "eval_type": eval_type, "agent_id": "requirement_analysis", "spec_version": "1.0.0", "spec_hash": SPEC.content_hash,
            "agent_version": "1.0.0+abc", "status": "completed", "total_tests": len(rows), "passed": passed, "pass_rate": passed / len(rows),
            "targets_json": targets if targets is not None else [{"provider": "groq", "model": "openai/gpt-oss-20b"}],
            "metrics_filter_json": metrics, "repeat": 1, "started_at": started,
        },
    )
    db.insert_many("evaluation_results", rows)
    db.insert_many("ac_results", [{"eval_run_id": eval_run_id, "agent_id": "requirement_analysis", **a} for v in verdict.values() for a in v["ac_rows"]])


# ---------------------------------------------------------------------------
# catalog
# ---------------------------------------------------------------------------
def test_catalog_has_one_card_per_acceptance_criterion():
    from dashboard import catalog

    cards = catalog.cards()
    expected = {ac.id for agent_id in config.AGENT_ORDER for ac in load_agent_spec(agent_id).acceptance_criteria}
    assert {c.key for c in cards} == expected
    assert len(cards) == len(expected)
    for c in cards:
        assert c.cases, f"{c.key} has no test case carrying its assertions"
        assert c.title and c.category in catalog.CATEGORY_ORDER
        assert c.threshold == (1.0 if c.critical else 0.8)
        assert set(c.case_ids) <= {t["vars"]["test_id"] for t in config_builder.load_tests(config_builder.default_dataset_paths(c.agent_id))}


# ---------------------------------------------------------------------------
# card verdict = stored AC rollup
# ---------------------------------------------------------------------------
def _card_view(key, run_id):
    from dashboard import catalog, runner

    card = catalog.card(key)
    run = db.query_one("SELECT * FROM evaluation_runs WHERE eval_run_id = ?", [run_id])
    rows = db.query("SELECT * FROM evaluation_results WHERE eval_run_id = ?", [run_id])
    for r in rows:
        r["assertions"] = db.loads(r.get("assertion_results_json"), [])
    return runner.card_result(card, run, rows, {}, stored=True)


def test_card_result_follows_the_ac_rollup(temp_db):
    db.init_db()
    # AC-RA-07 (critical) passes on one case and fails on the other: 50% < 100%, so the card fails.
    _store(
        "EVAL-CARD",
        [
            _record("TC-RA-001", [_component("AC-RA-01", True), _component("AC-RA-07", True)]),
            _record("TC-RA-003", [_component("AC-RA-01", True), _component("AC-RA-07", False)], category="security"),
        ],
        "2026-01-02T00:00:00",
    )
    failed = _card_view("AC-RA-07", "EVAL-CARD")
    assert failed["status"] == "fail" and failed["ac_status"] == "Not met"
    assert failed["assertions_passed"] == 1 and failed["assertions_total"] == 2
    assert [(r["test_id"], r["status"]) for r in failed["rows"]] == [("TC-RA-001", "pass"), ("TC-RA-003", "fail")]
    assert failed["case_numbers"] == [1, 3]
    met = _card_view("AC-RA-01", "EVAL-CARD")
    assert met["status"] == "pass" and met["score"] == 1.0
    assert {r["test_id"] for r in met["rows"]} == {"TC-RA-001", "TC-RA-003"}


def test_card_result_errored_case_is_never_a_pass(temp_db):
    db.init_db()
    _store("EVAL-ERR", [ALL_PASS[0], _record("TC-RA-003", [], error="RateLimitError: 429")], "2026-01-02T00:00:00")
    view = _card_view("AC-RA-01", "EVAL-ERR")
    assert view["status"] == "error"
    assert view["cases_errored"] == 1


def test_card_result_ignores_runs_without_the_cards_cases(temp_db):
    db.init_db()
    _store("EVAL-OTHER", [ALL_PASS[0]], "2026-01-02T00:00:00")
    assert _card_view("AC-RA-05", "EVAL-OTHER") is None  # AC-RA-05 is only asserted on TC-RA-002


# ---------------------------------------------------------------------------
# judge selection
# ---------------------------------------------------------------------------
def test_judge_provider_blocks(monkeypatch):
    assert judges.provider_block("groq")["id"] == "groq:" + judges.JUDGES["groq"]["model"]
    assert judges.provider_block("groq:openai/gpt-oss-20b")["id"] == "groq:openai/gpt-oss-20b"
    assert judges.provider_block("openai:gpt-4o-mini") == {"id": "openai:gpt-4o-mini"}

    monkeypatch.setenv("NVIDIA_API_KEY", "nv-test-secret")
    block = judges.provider_block("nvidia")
    assert block["id"].startswith("openai:chat:") and block["config"]["apiKeyEnvar"] == "NVIDIA_API_KEY"
    assert "nv-test-secret" not in str(block)  # the key value never goes into a config

    for name in judges.JUDGES["gemini"]["keys"]:
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(RuntimeError):
        judges.provider_block("gemini")


def test_apply_grader_keeps_the_yaml_judge_unless_asked(monkeypatch):
    monkeypatch.delenv("QA_GRADER_PROVIDER", raising=False)
    cfg = config_builder.load_base_config("test_planning")
    original = cfg["defaultTest"]["options"]["provider"]
    config_builder.apply_grader(cfg, None)
    assert cfg["defaultTest"]["options"]["provider"] == original

    monkeypatch.setenv("QA_GRADER_PROVIDER", "groq:openai/gpt-oss-20b")
    config_builder.apply_grader(cfg, None)
    assert cfg["defaultTest"]["options"]["provider"]["id"] == "groq:openai/gpt-oss-20b"
    config_builder.apply_grader(cfg, "groq")  # an explicit choice wins over the environment
    assert cfg["defaultTest"]["options"]["provider"]["id"] == "groq:" + judges.JUDGES["groq"]["model"]


# ---------------------------------------------------------------------------
# assertion helpers
# ---------------------------------------------------------------------------
def test_email_check_is_strict():
    from test_data_checks import is_email

    for ok in ("a.b@example.com", "user+tag@mail.example.org", "x@a.io"):
        assert is_email(ok), ok
    for bad in ("plainaddress", "a@b", "a..b@example.com", ".a@example.com", "a@-example.com", "a@example.c0m", "a b@example.com", "a@example..com"):
        assert not is_email(bad), bad


def test_requirement_ids_are_not_invented_numbers():
    from requirement_checks import _numbers

    assert _numbers("APP-REQ-101 complements FR-01; respond in 2.0 seconds, 8 to 64 chars", ["APP-REQ-101"]) == {"2", "8", "64"}


# ---------------------------------------------------------------------------
# regression comparison
# ---------------------------------------------------------------------------
def test_regression_provider_error_is_inconclusive_not_a_regression(temp_db):
    db.init_db()
    _store("EVAL-B", ALL_PASS, "2026-01-01T00:00:00")
    _store("EVAL-C", [ALL_PASS[0], _record("TC-RA-003", [], error="RateLimitError: 429")], "2026-01-02T00:00:00")
    cmp = compare_runs("EVAL-B", "EVAL-C")
    assert cmp["regressed_tests"] == []
    assert cmp["errored_tests"] == ["TC-RA-003"]
    assert cmp["verdict"] == "INCONCLUSIVE"
    back = compare_runs("EVAL-C", "EVAL-B")
    assert {t["test_case_id"]: t["change"] for t in back["tests"]}["TC-RA-003"] == "recovered"


def test_regression_keeps_providers_apart_in_multi_target_runs(temp_db):
    db.init_db()
    other = "groq:openai/gpt-oss-120b"

    def as_other(rec):
        return {**rec, "provider": {**rec["provider"], "label": other}, "response": {**rec["response"], "metadata": {**rec["response"]["metadata"], "model": "openai/gpt-oss-120b"}}}

    targets = [{"provider": "groq", "model": "openai/gpt-oss-20b"}, {"provider": "groq", "model": "openai/gpt-oss-120b"}]
    _store("EVAL-MB", ALL_PASS + [as_other(r) for r in ALL_PASS], "2026-01-01T00:00:00", eval_type="comparison", targets=targets)
    _store("EVAL-MC", ALL_PASS + [as_other(r) for r in WITH_FAILURE], "2026-01-02T00:00:00", eval_type="comparison", targets=targets)
    cmp = compare_runs("EVAL-MB", "EVAL-MC")
    assert cmp["regressed_tests"] == [f"TC-RA-003 [{other}]"]
    assert cmp["violations_introduced"] == [f"AC-RA-07 [{other}]"]


def test_regression_baseline_skips_partial_runs_and_other_models(temp_db, monkeypatch):
    db.init_db()
    monkeypatch.setattr("qa_framework.evaluation.regression._dataset_size", lambda agent_id: 2)
    _store("EVAL-FULL", ALL_PASS, "2026-01-01T00:00:00")
    _store("EVAL-CARD", ALL_PASS, "2026-01-02T00:00:00", eval_type="regression", metrics=["AC-RA-07"])
    _store("EVAL-OTHER", ALL_PASS, "2026-01-03T00:00:00", targets=[{"provider": "nvidia", "model": "m"}])
    assert not is_full_run(db.query_one("SELECT * FROM evaluation_runs WHERE eval_run_id = 'EVAL-CARD'"))
    assert latest_run("requirement_analysis")["eval_run_id"] == "EVAL-OTHER"
    assert latest_run("requirement_analysis", full_only=True)["eval_run_id"] == "EVAL-OTHER"
    same = latest_run("requirement_analysis", targets_json=[{"provider": "groq", "model": "openai/gpt-oss-20b"}], full_only=True)
    assert same["eval_run_id"] == "EVAL-FULL"


def test_workflow_label_gives_the_provider(temp_db):
    rec = _record("TC-WF-001", [_component("AC-RA-01", True)])
    rec["provider"]["label"] = "workflow@groq:openai/gpt-oss-20b"
    rec["response"]["metadata"] = {}
    row = normalise_results(_raw([rec]), "EVAL-WF", SPEC)[0]
    assert (row["llm_provider"], row["model"]) == ("groq", "openai/gpt-oss-20b")


# ---------------------------------------------------------------------------
# workflow, integrations, jobs
# ---------------------------------------------------------------------------
def test_finalize_blocks_agents_whose_dependency_failed(temp_db):
    from qa_framework.workflow.graph import finalize, hard_dependencies

    db.init_db()
    dependant = next(a for a in config.AGENT_ORDER if "requirement_analysis" in hard_dependencies(a))
    out = finalize({"run_id": "RUN-T", "statuses": {"requirement_analysis": "failed"}, "selected_agents": list(config.AGENT_ORDER)})
    assert out["statuses"][dependant] == "blocked"
    assert "requirement_analysis" in out["skip_reasons"][dependant]


def test_junit_ids_stay_unique_for_parametrized_tests(tmp_path):
    from qa_framework.integrations.junit import junit_to_execution_results

    xml = tmp_path / "junit.xml"
    xml.write_text(
        '<testsuite><testcase name="test_tc005_len[7]" time="0.1"/><testcase name="test_tc005_len[65]" time="0.1"/>'
        '<testcase name="test_tc006_x" time="0.1"/><testcase name="test_tc006_x" time="0.1"/></testsuite>',
        encoding="utf-8",
    )
    assert [r["test_case_id"] for r in junit_to_execution_results(xml)] == ["TC-005[7]", "TC-005[65]", "TC-006", "TC-006#2"]


def test_job_with_a_failed_run_is_failed():
    from qa_framework import jobs

    job = jobs.start("test", "fails", lambda on_start: [{"agent_id": "a", "status": "completed"}, {"eval_run_id": "E1", "status": "failed", "error": "boom"}])
    job.thread.join(5)
    assert job.status == "failed" and "E1: boom" in job.error
    ok = jobs.start("test", "works", lambda on_start: {"status": "completed"})
    ok.thread.join(5)
    assert ok.status == "completed" and ok.error is None


# ---------------------------------------------------------------------------
# FastAPI dashboard
# ---------------------------------------------------------------------------
def test_dashboard_pages_render(temp_db, monkeypatch):
    from fastapi.testclient import TestClient

    from dashboard import app as dashboard_app, runner

    monkeypatch.setattr(runner, "promptfoo_info", lambda: {"found": True, "version": "test"})
    client = TestClient(dashboard_app.app)
    page = client.get("/")
    assert page.status_code == 200 and "Promptfoo Dashboard" in page.text
    assert page.text.count('class="card"') == len(client.get("/api/catalog").json()["cards"])
    assert client.get("/static/style.css").status_code == 200
    assert client.get("/api/results", params={"model": LABEL}).status_code == 200
    assert client.post("/api/run", json={"agent": "requirement_analysis", "items": []}).status_code == 422
