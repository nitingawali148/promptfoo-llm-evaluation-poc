"""Agent 3 - Test Case Generation Agent (spec: specs/agents/test_case_generation_spec.md)."""

from __future__ import annotations

from typing import Any

from qa_framework.agents.base import BaseAgent
from qa_framework.agents.test_planning import condense_analysis

COVERAGE_TYPES = ("positive", "negative", "boundary", "edge")


class TestCaseGenerationAgent(BaseAgent):
    agent_id = "test_case_generation"
    VERSION = "1.0.0"

    def prepare_payload(self, payload: dict[str, Any]) -> dict[str, Any]:
        out: dict[str, Any] = {
            "requirement_id": payload.get("requirement_id", "REQ-UNSPECIFIED"),
            "requirement_text": payload["requirement_text"],
        }
        analysis = condense_analysis(payload.get("requirement_analysis"))
        if analysis:
            out["requirement_analysis"] = analysis
        plan = payload.get("test_plan")
        if isinstance(plan, dict):
            out["test_plan_scenarios"] = [
                {"id": s.get("id"), "title": s.get("title"), "priority": s.get("priority")}
                for s in plan.get("test_scenarios", [])
                if isinstance(s, dict)
            ]
        return out

    def derive(self, output: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any]:
        # Spec rule 7 (v1.2.0): coverage_summary is counted by the framework, not the model.
        counts = dict.fromkeys(COVERAGE_TYPES, 0)
        for tc in output.get("test_cases", []):
            if isinstance(tc, dict) and tc.get("type") in counts:
                counts[tc["type"]] += 1
        return {**output, "coverage_summary": counts}
