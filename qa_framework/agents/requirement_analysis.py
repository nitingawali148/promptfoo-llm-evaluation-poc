"""Agent 1 - Requirement Analysis Agent (spec: specs/agents/requirement_analysis_spec.md)."""

from __future__ import annotations

from typing import Any

from qa_framework.agents.base import BaseAgent


class RequirementAnalysisAgent(BaseAgent):
    agent_id = "requirement_analysis"
    VERSION = "1.0.0"

    def prepare_payload(self, payload: dict[str, Any]) -> dict[str, Any]:
        out = {"requirement_id": payload.get("requirement_id", "REQ-UNSPECIFIED"), "requirement_text": payload["requirement_text"]}
        if payload.get("context"):
            out["context"] = payload["context"]
        return out
