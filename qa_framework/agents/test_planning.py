"""Agent 2 - Test Planning Agent (spec: specs/agents/test_planning_spec.md)."""

from __future__ import annotations

from typing import Any

from qa_framework.agents.base import BaseAgent


def condense_analysis(analysis: dict[str, Any] | None) -> dict[str, Any] | None:
    """Keep the parts of a requirement analysis that downstream agents need."""
    if not isinstance(analysis, dict):
        return None
    return {
        "requirement_id": analysis.get("requirement_id"),
        "functional_requirements": analysis.get("functional_requirements", []),
        "non_functional_requirements": analysis.get("non_functional_requirements", []),
        "acceptance_criteria": [
            {"id": a.get("id"), "description": a.get("description")} for a in analysis.get("acceptance_criteria", []) if isinstance(a, dict)
        ],
    }


def known_reference_ids(payload: dict[str, Any]) -> list[str]:
    ids = [payload.get("requirement_id") or "REQ-UNSPECIFIED"]
    analysis = payload.get("requirement_analysis") or {}
    for key in ("functional_requirements", "non_functional_requirements"):
        for item in analysis.get(key, []) or []:
            if isinstance(item, dict) and item.get("id"):
                ids.append(item["id"])
    return ids


class TestPlanningAgent(BaseAgent):
    agent_id = "test_planning"
    VERSION = "1.0.0"

    def prepare_payload(self, payload: dict[str, Any]) -> dict[str, Any]:
        out: dict[str, Any] = {
            "requirement_id": payload.get("requirement_id", "REQ-UNSPECIFIED"),
            "requirement_text": payload["requirement_text"],
        }
        analysis = condense_analysis(payload.get("requirement_analysis"))
        if analysis:
            out["requirement_analysis"] = analysis
        return out

    def facts(self, payload: dict[str, Any]) -> dict[str, Any]:
        return {"allowed_requirement_refs": known_reference_ids(payload)}
