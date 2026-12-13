"""Agent 6 - Test Execution Analysis Agent (spec: specs/agents/execution_analysis_spec.md).

Summary counts are computed deterministically by the framework (spec NFR) and
given to the model as FACTS; the evaluation verifies the model reports them
unchanged and correctly identifies/categorises the failures.
"""

from __future__ import annotations

from typing import Any

from qa_framework.agents.base import BaseAgent

_MAX_FIELD = 600


def execution_summary(results: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(results)
    counts = {s: sum(1 for r in results if r.get("status") == s) for s in ("passed", "failed", "error", "skipped")}
    return {
        "total": total,
        "passed": counts["passed"],
        "failed": counts["failed"],
        "errors": counts["error"],
        "skipped": counts["skipped"],
        "pass_rate": round(counts["passed"] / total * 100, 1) if total else 0.0,
    }


class ExecutionAnalysisAgent(BaseAgent):
    agent_id = "execution_analysis"
    VERSION = "1.0.0"

    def prepare_payload(self, payload: dict[str, Any]) -> dict[str, Any]:
        trimmed = []
        for r in payload["execution_results"]:
            item = {}
            for k, v in r.items():
                item[k] = v[:_MAX_FIELD] + "...[truncated]" if isinstance(v, str) and len(v) > _MAX_FIELD else v
            trimmed.append(item)
        out: dict[str, Any] = {"execution_results": trimmed}
        if payload.get("run_id"):
            out["run_id"] = payload["run_id"]
        return out

    def facts(self, payload: dict[str, Any]) -> dict[str, Any]:
        results = payload["execution_results"]
        return {
            "summary": execution_summary(results),
            "failed_or_error_test_case_ids": [r["test_case_id"] for r in results if r.get("status") in ("failed", "error")],
        }
