"""LangGraph routing/selection, agent input validation (no LLM call) and the JUnit adapter."""

from __future__ import annotations

from qa_framework import config
from qa_framework.agents.execution_analysis import execution_summary
from qa_framework.agents.registry import create_agent
from qa_framework.integrations.junit import junit_to_execution_results
from qa_framework.workflow.graph import build_graph, resolve_selection, route_after_execution_analysis, route_after_test_data


def test_selection_adds_hard_dependencies_in_workflow_order():
    assert resolve_selection(None) == config.AGENT_ORDER
    assert resolve_selection(["test_data_generation"]) == ["requirement_analysis", "test_case_generation", "test_data_generation"]
    assert resolve_selection(["defect_analysis"]) == ["execution_analysis", "defect_analysis"]
    assert resolve_selection(["security_testing"]) == ["security_testing"]


def test_routing_skips_execution_analysis_without_results():
    state = {"selected_agents": config.AGENT_ORDER, "execution_results": None, "outputs": {}, "statuses": {}}
    assert route_after_test_data(state) == "report_generation"
    state["execution_results"] = [{"test_case_id": "TC-1", "status": "passed"}]
    assert route_after_test_data(state) == "execution_analysis"


def test_routing_skips_defect_analysis_without_failures():
    no_fail = {"selected_agents": config.AGENT_ORDER, "outputs": {"execution_analysis": {"failures": []}}, "statuses": {"execution_analysis": "completed"}}
    assert route_after_execution_analysis(no_fail) == "report_generation"
    with_fail = {"selected_agents": config.AGENT_ORDER, "outputs": {"execution_analysis": {"failures": [{"test_case_id": "TC-3"}]}}, "statuses": {"execution_analysis": "completed"}}
    assert route_after_execution_analysis(with_fail) == "defect_analysis"


def test_graph_compiles_with_one_node_per_agent():
    nodes = set(build_graph().get_graph().nodes)
    assert set(config.AGENT_ORDER) <= nodes


def test_invalid_input_is_rejected_without_an_llm_call():
    agent = create_agent("requirement_analysis", persist=False)
    result = agent.run({"requirement_text": ""})
    assert result.status == "rejected"
    assert result.attempts == 0
    assert result.output["error"]["code"] == "INVALID_INPUT"


def test_execution_summary_counts():
    s = execution_summary([{"status": "passed"}, {"status": "failed"}, {"status": "error"}, {"status": "skipped"}])
    assert s == {"total": 4, "passed": 1, "failed": 1, "errors": 1, "skipped": 1, "pass_rate": 25.0}


def test_junit_conversion(tmp_path):
    xml = tmp_path / "junit.xml"
    xml.write_text(
        """<?xml version="1.0"?><testsuites><testsuite name="s">
        <testcase classname="t" name="test_tc001_valid_login" time="0.01"/>
        <testcase classname="t" name="test_tc003_password_max_length" time="0.02"><failure message="AssertionError: expected False but got True">trace</failure></testcase>
        <testcase classname="t" name="test_tc009_reset_email" time="0.0"><error message="ConnectionRefusedError">trace</error></testcase>
        <testcase classname="t" name="test_tc011_sso" time="0.0"><skipped message="not implemented"/></testcase>
        </testsuite></testsuites>""",
        encoding="utf-8",
    )
    res = junit_to_execution_results(xml, "APP-REQ-101")
    by_id = {r["test_case_id"]: r for r in res}
    assert [r["status"] for r in res] == ["passed", "failed", "error", "skipped"]
    assert by_id["TC-003"]["expected"] == "False" and by_id["TC-003"]["actual"] == "True"
    assert all(r["requirement_id"] == "APP-REQ-101" for r in res)


class _StubChatModel:
    """Stands in for a provider in framework tests: always answers with the same text."""

    def __init__(self, text):
        self.text, self.calls = text, 0

    def invoke(self, messages):
        from langchain_core.messages import AIMessage

        self.calls += 1
        return AIMessage(self.text)


def test_output_still_invalid_after_repair_is_not_completed(monkeypatch):
    import qa_framework.agents.base as base

    stub = _StubChatModel("Sure! Here is the analysis you asked for.")
    monkeypatch.setattr(base, "get_chat_model", lambda *a, **k: stub)
    agent = create_agent("requirement_analysis", persist=False)
    result = agent.run({"requirement_id": "R-1", "requirement_text": "Users can export their order history as a CSV file."})
    assert stub.calls == 2  # first attempt + one self-repair
    assert result.status == "invalid_output"
    assert result.output is None and result.raw_text.startswith("Sure!")
    assert result.validation_errors


def test_workflow_marks_invalid_output_failed_after_one_retry(monkeypatch, temp_db):
    import qa_framework.agents.base as base
    from qa_framework.workflow.runner import run_workflow

    stub = _StubChatModel("not json")
    monkeypatch.setattr(base, "get_chat_model", lambda *a, **k: stub)
    state = run_workflow({"requirement_id": "R-1", "requirement_text": "Users can export their order history as a CSV file."}, selected_agents=["requirement_analysis"])
    assert state["statuses"]["requirement_analysis"] == "failed"
    assert stub.calls == 4  # node retry: 2 executions x (attempt + repair)
    assert "requirement_analysis" not in (state.get("outputs") or {})
    assert any(e["code"] == "OUTPUT_INVALID" for e in state["errors"])


def test_test_case_generation_derives_coverage_summary_from_test_cases():
    agent = create_agent("test_case_generation", persist=False)
    output = {
        "test_cases": [{"type": "positive"}, {"type": "negative"}, {"type": "negative"}, {"type": "edge"}],
        "coverage_summary": {"positive": 3, "negative": 3, "boundary": 2, "edge": 1},  # model miscount
    }
    derived = agent.derive(output, {})
    assert derived["coverage_summary"] == {"positive": 1, "negative": 2, "boundary": 0, "edge": 1}
    assert output["coverage_summary"]["positive"] == 3  # the model's output object is not mutated
