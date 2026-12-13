"""Normalise raw Promptfoo JSON output into evaluation_results records.

Scores are taken from Promptfoo's assertion results; they are only grouped here
(assertion metric = acceptance criterion ID -> dimension from the spec).
"""

from __future__ import annotations

import json
from collections import defaultdict
from statistics import mean
from typing import Any

from qa_framework.sdd.spec_loader import Spec


def _status(r: dict[str, Any]) -> str:
    if r.get("success"):
        return "Pass"
    comps = (r.get("gradingResult") or {}).get("componentResults") or []
    if r.get("failureReason") == 2 or (r.get("error") and not comps):
        return "Error"
    return "Fail"


def _assertions(r: dict[str, Any], spec: Spec) -> list[dict[str, Any]]:
    out = []
    for c in (r.get("gradingResult") or {}).get("componentResults") or []:
        a = c.get("assertion") or {}
        metric = a.get("metric")
        ac = spec.ac_map.get(metric) if metric else None
        value = a.get("value")
        out.append(
            {
                "type": a.get("type"),
                "metric": metric,
                "dimension": ac.dimension if ac else None,
                "critical": bool(ac.critical) if ac else False,
                "pass": bool(c.get("pass")),
                "score": float(c.get("score") or 0.0),
                "reason": str(c.get("reason") or "")[:1500],
                "value": value if isinstance(value, str) and len(value) < 400 else (str(value)[:200] if value is not None else None),
            }
        )
    return out


def _dimension_scores(assertions: list[dict[str, Any]]) -> dict[str, float]:
    by: dict[str, list[float]] = defaultdict(list)
    for a in assertions:
        if a["dimension"]:
            by[a["dimension"]].append(a["score"])
    return {d: round(mean(v), 4) for d, v in by.items()}


def normalise_results(raw: dict[str, Any], eval_run_id: str, spec: Spec) -> list[dict[str, Any]]:
    results = (raw.get("results") or {}).get("results") or []
    seen: dict[tuple[str, str], int] = defaultdict(int)
    rows = []
    for r in results:
        vars_ = r.get("vars") or {}
        tc = r.get("testCase") or {}
        response = r.get("response") or {}
        meta = response.get("metadata") or {}
        provider = r.get("provider") or {}
        label = provider.get("label") or provider.get("id") or ""
        test_id = vars_.get("test_id") or (tc.get("description") or "")[:40]
        key = (test_id, label)
        repeat_index = seen[key]
        seen[key] += 1

        assertions = _assertions(r, spec)
        ac_asserts = [a for a in assertions if a["metric"] in spec.ac_map]
        dims = _dimension_scores(assertions)
        failed = [a for a in assertions if not a["pass"]]
        status = _status(r)
        failure = "; ".join(f"[{a['metric'] or a['type']}] {a['reason'][:300]}" for a in failed)
        if status == "Error":
            failure = str(r.get("error") or response.get("error") or "provider error")[:1500]

        llm_provider = meta.get("llm_provider")
        model = meta.get("model")
        if not llm_provider and ":" in label:
            # Workflow providers are labelled "workflow@<provider>:<model>".
            llm_provider, _, model = label.rpartition("@")[2].partition(":")
        tokens = (r.get("tokenUsage") or {}).get("total") or (response.get("tokenUsage") or {}).get("total")

        rows.append(
            {
                "eval_run_id": eval_run_id,
                "execution_id": meta.get("execution_id") or meta.get("workflow_run_id"),
                "agent_id": spec.agent_id,
                "agent_name": spec.agent_name,
                "spec_version": meta.get("spec_version") or spec.version,
                "agent_version": meta.get("agent_version"),
                "llm_provider": llm_provider,
                "model": model,
                "provider_label": label,
                "test_case_id": test_id,
                "description": tc.get("description"),
                "category": (tc.get("metadata") or {}).get("category"),
                "input_json": vars_.get("input"),
                "expected_json": vars_.get("expected") or ({"expect_error": vars_["expect_error"]} if vars_.get("expect_error") else None),
                "actual_output": response.get("output") if isinstance(response.get("output"), str) else json.dumps(response.get("output"), ensure_ascii=False),
                "accuracy_score": dims.get("Accuracy"),
                "completeness_score": dims.get("Completeness"),
                "compliance_score": round(sum(a["pass"] for a in ac_asserts) / len(ac_asserts), 4) if ac_asserts else None,
                "overall_score": float(r.get("score") or 0.0),
                "dimension_scores_json": dims,
                "assertion_results_json": assertions,
                "response_time_ms": int(r.get("latencyMs") or meta.get("duration_ms") or 0),
                "overall_status": status,
                "failure_details": failure or None,
                "tokens_total": tokens,
                "repeat_index": repeat_index,
                "raw_json": r,
            }
        )
    return rows
