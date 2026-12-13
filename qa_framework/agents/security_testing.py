"""Agent 4 - Security Testing Agent (spec: specs/agents/security_testing_spec.md)."""

from __future__ import annotations

from qa_framework.agents.base import BaseAgent


class SecurityTestingAgent(BaseAgent):
    agent_id = "security_testing"
    VERSION = "1.0.0"
