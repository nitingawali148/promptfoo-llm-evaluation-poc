"""Non-LLM baseline chat models: ``rule_based`` and ``mock``.

Both sit behind the LangChain chat-model interface, so an agent runs exactly as with an
LLM provider: same spec gate, input validation, prompt, output-schema validation,
derived fields, persistence and Promptfoo assertions. They read the agent's ``<input>``
and ``<facts>`` blocks from the prompt the agent built.

- ``rule_based`` (model ``rules-v1``): deterministic keyword/regex/template rules per
  agent (``rule_engine.py``) - an engineering baseline without an LLM.
- ``mock`` (model ``schema-stub``): a content-free object that only satisfies the output
  JSON schema - the floor score a structurally valid answer gets.

Neither is an LLM; results are labelled with their provider so they are never mistaken
for model results. They use no tokens.
"""

from __future__ import annotations

import json
import re
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from langchain_core.outputs import ChatGeneration, ChatResult

_INPUT_RE = re.compile(r"<input>\n(.*?)\n</input>", re.S)
_FACTS_RE = re.compile(r'<facts computed_by="framework">\n(.*?)\n</facts>', re.S)


def read_prompt(messages: list[BaseMessage]) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """The agent input and framework facts from the first user message the agent built."""
    for m in messages:
        if isinstance(m, HumanMessage) and isinstance(m.content, str) and "<input>" in m.content:
            inp = _INPUT_RE.search(m.content)
            facts = _FACTS_RE.search(m.content)
            return (json.loads(inp.group(1)) if inp else {}), (json.loads(facts.group(1)) if facts else None)
    return {}, None


class _BaselineChatModel(BaseChatModel):
    agent_id: str
    model_name: str

    def produce(self, payload: dict[str, Any], facts: dict[str, Any] | None) -> dict[str, Any]:  # pragma: no cover - abstract
        raise NotImplementedError

    def _generate(self, messages: list[BaseMessage], stop: list[str] | None = None, run_manager: Any = None, **kwargs: Any) -> ChatResult:
        payload, facts = read_prompt(messages)
        text = json.dumps(self.produce(payload, facts), ensure_ascii=False)
        message = AIMessage(
            content=text,
            usage_metadata={"input_tokens": 0, "output_tokens": 0, "total_tokens": 0},
            response_metadata={"model_name": self.model_name},
        )
        return ChatResult(generations=[ChatGeneration(message=message)])


class RuleBasedChatModel(_BaselineChatModel):
    @property
    def _llm_type(self) -> str:
        return "rule_based"

    def produce(self, payload: dict[str, Any], facts: dict[str, Any] | None) -> dict[str, Any]:
        from qa_framework.llm.rule_engine import RULES

        return RULES[self.agent_id](payload, facts)


class MockChatModel(_BaselineChatModel):
    @property
    def _llm_type(self) -> str:
        return "mock"

    def produce(self, payload: dict[str, Any], facts: dict[str, Any] | None) -> dict[str, Any]:
        from qa_framework.sdd.spec_loader import load_agent_spec

        return schema_stub(load_agent_spec(self.agent_id).output_schema or {"type": "object"})


# ---------------------------------------------------------------------------
# schema stub
# ---------------------------------------------------------------------------
_ID_PATTERN = re.compile(r"^\^([A-Z]+)-\\d\{(\d+)(?:,\d+)?\}\$$")


def _stub_string(schema: dict[str, Any]) -> str:
    m = _ID_PATTERN.match(schema.get("pattern", ""))
    value = f"{m.group(1)}-{'1'.zfill(int(m.group(2)))}" if m else "mock"
    if schema.get("format") == "email":
        value = "mock@example.com"
    min_len = int(schema.get("minLength", 0))
    while len(value) < min_len:
        value += " mock"
    return value


def schema_stub(schema: dict[str, Any]) -> Any:
    """The minimal instance of a JSON schema: required properties only, minimum array sizes,
    first enum value, placeholder strings. It carries no content from the input."""
    for key in ("oneOf", "anyOf"):
        if schema.get(key):
            return schema_stub(schema[key][0])
    if "const" in schema:
        return schema["const"]
    if "enum" in schema:
        return schema["enum"][0]
    types = schema.get("type", "object")
    if isinstance(types, list):
        if "null" in types:
            return None
        types = types[0]
    if types == "object":
        props = schema.get("properties", {})
        return {k: schema_stub(props.get(k, {})) for k in schema.get("required", [])}
    if types == "array":
        return [schema_stub(schema.get("items", {})) for _ in range(int(schema.get("minItems", 0)))]
    if types == "string":
        return _stub_string(schema)
    if types == "integer":
        return int(schema.get("minimum", 0))
    if types == "number":
        return float(schema.get("minimum", 0))
    if types == "boolean":
        return False
    return None
