"""Promptfoo custom provider: executes the *implemented* LangChain agent.

Promptfoo passes the test's vars in ``context["vars"]``; ``vars.input`` is the agent
input object. The provider instantiates the agent class (spec approval gate, input
validation, spec-built prompt, JSON output, self-repair, persistence) and returns
its actual output. Provider/model come from the provider config, overridable per run.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from qa_framework.agents.base import AgentExecutionError, SpecificationNotApprovedError  # noqa: E402
from qa_framework.agents.registry import create_agent  # noqa: E402


def _agent_input(prompt: str, context: dict):
    value = (context or {}).get("vars", {}).get("input")
    if value is None:
        value = prompt
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return value  # the agent rejects non-object input with INVALID_INPUT
    return value


def call_api(prompt, options, context):
    cfg = (options or {}).get("config", {}) or {}
    vars_ = (context or {}).get("vars", {}) or {}
    agent_id = cfg.get("agent_id") or vars_.get("agent_id")
    llm_provider = cfg.get("llm_provider") or os.environ.get("QA_LLM_PROVIDER")
    model = cfg.get("model") or os.environ.get("QA_LLM_MODEL") or None
    eval_run_id = os.environ.get("QA_EVAL_RUN_ID")
    test_id = vars_.get("test_id")

    try:
        agent = create_agent(agent_id, llm_provider=llm_provider, model=model, source="promptfoo", eval_run_id=eval_run_id)
    except SpecificationNotApprovedError as exc:
        # A provider error, not an output: graded as output, the envelope would pass the leakage and
        # negative assertions of an agent that never ran.
        return {"error": f"SPEC_NOT_APPROVED: {exc}", "metadata": {"agent_id": agent_id, "attempts": 0}}

    try:
        result = agent.run(_agent_input(prompt, context), test_case_id=test_id)
    except AgentExecutionError as exc:
        meta = {"agent_id": agent_id}
        if exc.result is not None:
            meta.update({"execution_id": exc.result.execution_id, "attempts": exc.result.attempts})
        return {"error": f"Agent execution failed: {exc}", "metadata": meta}

    return {
        # invalid_output without a JSON object: hand Promptfoo the raw text so the assertions fail on it
        "output": json.dumps(result.output, ensure_ascii=False) if result.output is not None else (result.raw_text or ""),
        "tokenUsage": {"total": result.tokens_in + result.tokens_out, "prompt": result.tokens_in, "completion": result.tokens_out},
        "metadata": {
            "execution_id": result.execution_id,
            "agent_id": result.agent_id,
            "agent_version": result.agent_version,
            "spec_id": result.spec_id,
            "spec_version": result.spec_version,
            "spec_hash": result.spec_hash,
            "llm_provider": result.llm_provider,
            "model": result.model,
            "attempts": result.attempts,
            "schema_valid": result.schema_valid,
            "agent_status": result.status,
            "duration_ms": result.duration_ms,
        },
    }
