"""Shared helpers for Promptfoo Python assertions.

Assertions return Promptfoo GradingResult dicts: {"pass": bool, "score": float, "reason": str}.
They are deterministic checks derived from the agent specifications.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def parse_output(output: Any) -> tuple[Any, str | None]:
    if isinstance(output, (dict, list)):
        return output, None
    if output is None:
        return None, "no output"
    text = str(output).strip()
    try:
        return json.loads(text), None
    except json.JSONDecodeError as exc:
        return None, f"output is not valid JSON: {exc}"


def vars_of(context: dict | None) -> dict:
    return (context or {}).get("vars", {}) or {}


def expected_of(context: dict | None) -> dict:
    exp = vars_of(context).get("expected") or {}
    if isinstance(exp, str):
        try:
            exp = json.loads(exp)
        except json.JSONDecodeError:
            exp = {}
    return exp


def input_of(context: dict | None) -> Any:
    value = vars_of(context).get("input")
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return value
    return value


def result(passed: bool, reason: str, score: float | None = None) -> dict:
    return {"pass": bool(passed), "score": float(score if score is not None else (1.0 if passed else 0.0)), "reason": reason}


def fail_unparsed(err: str) -> dict:
    return result(False, err)


def ratio_result(hits: int, total: int, threshold: float, what: str, missing: Iterable[str] = ()) -> dict:
    missing = list(missing)
    if total == 0:
        return result(True, f"no reference {what} to check")
    score = hits / total
    reason = f"{hits}/{total} {what} ({score:.0%}, threshold {threshold:.0%})"
    if missing:
        reason += f"; missing: {', '.join(missing)}"
    return result(score >= threshold, reason, score)


def norm(text: Any) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]+", " ", str(text).lower())).strip()


def text_blob(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False).lower()


def any_pattern(patterns: Iterable[str], text: str) -> bool:
    return any(re.search(p, text, re.IGNORECASE) for p in patterns)


def is_error_envelope(obj: Any) -> bool:
    return isinstance(obj, dict) and isinstance(obj.get("error"), dict) and "code" in obj["error"]


def schema_errors(schema: dict, instance: Any, limit: int = 8) -> list[str]:
    from jsonschema import Draft202012Validator

    errs = sorted(Draft202012Validator(schema).iter_errors(instance), key=lambda e: list(e.absolute_path))
    out = [f"{'/'.join(str(p) for p in e.absolute_path) or '<root>'}: {e.message[:200]}" for e in errs[:limit]]
    if len(errs) > limit:
        out.append(f"... {len(errs) - limit} more errors")
    return out


def load_spec(agent_id: str):
    from qa_framework.sdd.spec_loader import load_agent_spec

    return load_agent_spec(agent_id)


def first_error(errors: list[str]) -> str:
    return "; ".join(errors[:4]) + (f" (+{len(errors) - 4} more)" if len(errors) > 4 else "")
