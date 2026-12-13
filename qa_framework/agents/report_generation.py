"""Agent 8 - QA Report Generation Agent (spec: specs/agents/report_generation_spec.md).

Metrics and the readiness verdict follow the spec's metric and readiness rules
and are computed deterministically by the framework (FACTS). Large artefacts are
condensed so the prompt fits the provider's tokens-per-minute budget.
"""

from __future__ import annotations

from typing import Any

from qa_framework.agents.base import BaseAgent

ARTIFACT_AGENT = {
    "requirement_analysis": "requirement_analysis",
    "test_plan": "test_planning",
    "test_cases": "test_case_generation",
    "security_assessment": "security_testing",
    "test_data": "test_data_generation",
    "execution_analysis": "execution_analysis",
    "defect_report": "defect_analysis",
}


def _count(obj: Any, key: str) -> int | None:
    if not isinstance(obj, dict):
        return None
    items = obj.get(key)
    return len(items) if isinstance(items, list) else 0


def compute_metrics(payload: dict[str, Any]) -> dict[str, Any]:
    ra = payload.get("requirement_analysis")
    tp = payload.get("test_plan")
    tc = payload.get("test_cases")
    sec = payload.get("security_assessment")
    ea = payload.get("execution_analysis")
    dr = payload.get("defect_report")
    summary = ea.get("summary", {}) if isinstance(ea, dict) else None
    findings = sec.get("findings", []) if isinstance(sec, dict) else None
    defects = dr.get("defects", []) if isinstance(dr, dict) else None
    return {
        "requirements_analyzed": 1 if isinstance(ra, dict) else None,
        "functional_requirements": _count(ra, "functional_requirements"),
        "test_scenarios": _count(tp, "test_scenarios"),
        "test_cases": _count(tc, "test_cases"),
        "security_findings": len(findings) if findings is not None else None,
        "high_or_critical_security_findings": (
            sum(1 for f in findings if isinstance(f, dict) and f.get("severity") in ("High", "Critical")) if findings is not None else None
        ),
        "tests_executed": summary.get("total") if summary else None,
        "tests_passed": summary.get("passed") if summary else None,
        "tests_failed": (summary.get("failed", 0) + summary.get("errors", 0)) if summary else None,
        "pass_rate": summary.get("pass_rate") if summary else None,
        "defects": len(defects) if defects is not None else None,
        "critical_defects": (sum(1 for d in defects if isinstance(d, dict) and d.get("severity") == "Critical") if defects is not None else None),
    }


def spec_violations(payload: dict[str, Any]) -> list[dict[str, str]]:
    out = []
    for e in payload.get("evaluation_summary", []) or []:
        for v in e.get("spec_violations", []) or []:
            out.append({"agent_id": e.get("agent_id", ""), "violation": v})
    return out


def release_readiness(metrics: dict[str, Any], violations: list[Any]) -> str:
    crit = metrics.get("critical_defects")
    rate = metrics.get("pass_rate")
    if (crit or 0) > 0 or (rate is not None and rate < 80):
        return "Not ready"
    if (
        metrics.get("tests_executed") is not None
        and metrics.get("tests_failed") == 0
        and (metrics.get("defects") or 0) == 0
        and (metrics.get("high_or_critical_security_findings") or 0) == 0
        and not violations
    ):
        return "Ready"
    return "Ready with risks"


def _condense(key: str, art: Any) -> Any:
    if not isinstance(art, dict):
        return art
    if key == "requirement_analysis":
        return {
            "requirement_id": art.get("requirement_id"),
            "functional_requirements": [f.get("id") + ": " + f.get("description", "") for f in art.get("functional_requirements", []) if isinstance(f, dict) and f.get("id")],
            "ambiguities": [a.get("text") for a in art.get("ambiguities", []) if isinstance(a, dict)][:5],
        }
    if key == "test_plan":
        return {"test_types": [t.get("type") for t in art.get("test_types", []) if isinstance(t, dict)], "risks": [r.get("description") for r in art.get("risks", []) if isinstance(r, dict)][:5]}
    if key == "test_cases":
        return {"test_cases": [{"id": t.get("test_case_id"), "type": t.get("type"), "priority": t.get("priority"), "scenario": t.get("scenario")} for t in art.get("test_cases", []) if isinstance(t, dict)][:15], "coverage_gaps": art.get("coverage_gaps", [])[:5]}
    if key == "security_assessment":
        return {"risk_rating": art.get("risk_rating"), "findings": [{"category": f.get("category"), "severity": f.get("severity"), "description": f.get("description")} for f in art.get("findings", []) if isinstance(f, dict)][:10]}
    if key == "test_data":
        return {"fields": [f.get("field") for f in art.get("fields", []) if isinstance(f, dict)], "data_sets": len(art.get("test_data_sets", []) or [])}
    if key == "execution_analysis":
        return {"summary": art.get("summary"), "failures": [{"test_case_id": f.get("test_case_id"), "category": f.get("failure_category"), "root_cause": f.get("probable_root_cause")} for f in art.get("failures", []) if isinstance(f, dict)][:15], "recurring_failures": art.get("recurring_failures", [])[:5]}
    if key == "defect_report":
        return {"defects": [{"id": d.get("defect_id"), "title": d.get("title"), "severity": d.get("severity"), "priority": d.get("priority")} for d in art.get("defects", []) if isinstance(d, dict)][:15], "not_defects": len(art.get("not_defects", []) or [])}
    return art


class ReportGenerationAgent(BaseAgent):
    agent_id = "report_generation"
    VERSION = "1.0.0"

    def prepare_payload(self, payload: dict[str, Any]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        if payload.get("project_name"):
            out["project_name"] = payload["project_name"]
        for key in ARTIFACT_AGENT:
            if key in payload:
                out[key] = _condense(key, payload[key])
        if payload.get("evaluation_summary"):
            out["evaluation_summary"] = payload["evaluation_summary"]
        return out

    def facts(self, payload: dict[str, Any]) -> dict[str, Any]:
        metrics = compute_metrics(payload)
        violations = spec_violations(payload)
        return {
            "metrics": metrics,
            "agent_status": {agent: ("completed" if key in payload else "not_run") for key, agent in ARTIFACT_AGENT.items()},
            "non_compliant_agents": [e.get("agent_id") for e in payload.get("evaluation_summary", []) or [] if e.get("compliant") is False],
            "specification_violations": violations,
            "release_readiness": release_readiness(metrics, violations),
        }
