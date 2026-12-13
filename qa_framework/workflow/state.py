"""Shared LangGraph workflow state."""

from __future__ import annotations

import operator
from typing import Annotated, Any, TypedDict


def merge_dicts(left: dict | None, right: dict | None) -> dict:
    out = dict(left or {})
    out.update(right or {})
    return out


class WorkflowState(TypedDict, total=False):
    run_id: str
    requirement_id: str
    requirement_text: str
    execution_results: list[dict[str, Any]] | None
    field_constraints: list[dict[str, Any]] | None
    selected_agents: list[str]
    llm_provider: str | None
    model: str | None
    evaluate_after_each: bool
    outputs: Annotated[dict[str, Any], merge_dicts]
    statuses: Annotated[dict[str, str], merge_dicts]
    execution_ids: Annotated[dict[str, str], merge_dicts]
    skip_reasons: Annotated[dict[str, str], merge_dicts]
    evaluations: Annotated[dict[str, Any], merge_dicts]
    errors: Annotated[list[dict[str, Any]], operator.add]
