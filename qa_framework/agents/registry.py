"""Agent registry: agent_id -> class."""

from __future__ import annotations

from typing import Any

from qa_framework.agents.base import BaseAgent
from qa_framework.agents.defect_analysis import DefectAnalysisAgent
from qa_framework.agents.execution_analysis import ExecutionAnalysisAgent
from qa_framework.agents.report_generation import ReportGenerationAgent
from qa_framework.agents.requirement_analysis import RequirementAnalysisAgent
from qa_framework.agents.security_testing import SecurityTestingAgent
from qa_framework.agents.test_case_generation import TestCaseGenerationAgent
from qa_framework.agents.test_data_generation import TestDataGenerationAgent
from qa_framework.agents.test_planning import TestPlanningAgent

AGENT_CLASSES: dict[str, type[BaseAgent]] = {
    cls.agent_id: cls
    for cls in (
        RequirementAnalysisAgent,
        TestPlanningAgent,
        TestCaseGenerationAgent,
        SecurityTestingAgent,
        TestDataGenerationAgent,
        ExecutionAnalysisAgent,
        DefectAnalysisAgent,
        ReportGenerationAgent,
    )
}


def create_agent(agent_id: str, **kwargs: Any) -> BaseAgent:
    try:
        cls = AGENT_CLASSES[agent_id]
    except KeyError as exc:
        raise ValueError(f"Unknown agent '{agent_id}'. Known: {list(AGENT_CLASSES)}") from exc
    return cls(**kwargs)
