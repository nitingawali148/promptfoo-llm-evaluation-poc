"""Agent 7 - Defect Analysis Agent (spec: specs/agents/defect_analysis_spec.md)."""

from __future__ import annotations

from typing import Any

from qa_framework.agents.base import BaseAgent

_MAX_FIELD = 600


class DefectAnalysisAgent(BaseAgent):
    agent_id = "defect_analysis"
    VERSION = "1.0.0"

    def prepare_payload(self, payload: dict[str, Any]) -> dict[str, Any]:
        trimmed = []
        for r in payload["failed_results"]:
            trimmed.append({k: (v[:_MAX_FIELD] + "...[truncated]" if isinstance(v, str) and len(v) > _MAX_FIELD else v) for k, v in r.items()})
        out: dict[str, Any] = {"failed_results": trimmed}
        for key in ("existing_defects", "application"):
            if payload.get(key):
                out[key] = payload[key]
        return out

    def facts(self, payload: dict[str, Any]) -> dict[str, Any]:
        results = payload["failed_results"]
        return {
            "input_test_case_ids": [r["test_case_id"] for r in results],
            "input_requirement_ids": sorted({r["requirement_id"] for r in results if r.get("requirement_id")}),
            "existing_defect_ids": [d.get("defect_id") for d in payload.get("existing_defects", []) or []],
        }
