"""Agent 5 - Test Data Generation Agent (spec: specs/agents/test_data_generation_spec.md)."""

from __future__ import annotations

from typing import Any

from qa_framework.agents.base import BaseAgent


class TestDataGenerationAgent(BaseAgent):
    agent_id = "test_data_generation"
    VERSION = "1.0.0"

    def prepare_payload(self, payload: dict[str, Any]) -> dict[str, Any]:
        cases = []
        for tc in payload["test_cases"]:
            item = {"test_case_id": tc.get("test_case_id"), "scenario": tc.get("scenario")}
            for key in ("type", "expected_result"):
                if tc.get(key):
                    item[key] = tc[key]
            cases.append(item)
        out: dict[str, Any] = {"test_cases": cases}
        if payload.get("field_constraints"):
            out["field_constraints"] = payload["field_constraints"]
        return out

    def facts(self, payload: dict[str, Any]) -> dict[str, Any]:
        return {"allowed_test_case_ids": [tc.get("test_case_id") for tc in payload["test_cases"]]}
