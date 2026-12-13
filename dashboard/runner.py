"""Runs dashboard cards through the real Promptfoo pipeline and reads their results.

A card run is an ordinary framework evaluation (``run_agent_evaluation``) limited
to the card's acceptance criterion and the selected test cases: Promptfoo calls
the real agent through ``evaluation/providers/agent_provider.py``, the results are
normalised, validated against the spec and stored. Several cards of one agent
(``Run all visible``) share one Promptfoo run, so the agent is called once per
test case instead of once per card.

A card's verdict is the stored acceptance-criterion rollup (``ac_results``, written
by ``spec_validation``): pass rate of the criterion's Promptfoo assertions, Met at
100% for critical criteria and 80% otherwise. Nothing here grades an output.
"""

from __future__ import annotations

import json
import threading
import time
from functools import lru_cache
from pathlib import Path
from statistics import mean
from typing import Any

import yaml

from dashboard import catalog
from qa_framework import config
from qa_framework.evaluation import judges
from qa_framework.evaluation.promptfoo_runner import promptfoo_version, run_agent_evaluation
from qa_framework.llm.providers import get_provider, provider_status, resolve_model
from qa_framework.reporting import data
from qa_framework.sdd.spec_loader import load_agent_spec
from qa_framework.sdd.spec_registry import approval_state
from qa_framework.storage import db

# Promptfoo runs one at a time: the free provider tiers are rate limited per minute.
RUN_LOCK = threading.Lock()

# Runs whose rows are a fair record of an agent on one provider:model (not replays, not whole-workflow runs).
CARD_SOURCES = ("criterion", "agent", "regression", "comparison")
KIND_NOTE = {"baseline": "baseline, no LLM", "local": "local LLM", "cloud": "cloud LLM"}


# ---------------------------------------------------------------------------
# token meter (this server process)
# ---------------------------------------------------------------------------
class TokenMeter:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.reset()

    def reset(self) -> None:
        with getattr(self, "_lock", threading.Lock()):
            self.target = self.judge = self.calls = 0

    def record(self, tokens: dict[str, Any]) -> None:
        with self._lock:
            self.target += tokens["target"]["total"]
            self.judge += tokens["judge"]["total"]
            self.calls += tokens["calls"]

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {"total": self.target + self.judge, "calls": self.calls, "target": {"total": self.target}, "judge": {"total": self.judge}}


METER = TokenMeter()


# ---------------------------------------------------------------------------
# models, judges and status
# ---------------------------------------------------------------------------
def default_model() -> str:
    return ":".join(resolve_model(None, None))


def model_options() -> list[dict[str, Any]]:
    out = []
    for p in provider_status(live=False):
        for m in dict.fromkeys([p["default_model"], *p["models"]]):
            note = KIND_NOTE.get(p["kind"], p["kind"])
            out.append(
                {
                    "value": f"{p['provider']}:{m}",
                    "label": f"{p['provider']} · {m}" + ("" if p["kind"] == "cloud" else f" ({note})"),
                    "available": p["available"],
                }
            )
    return out


def parse_model(value: str | None) -> tuple[str, str]:
    provider, _, model = (value or "").partition(":")
    return resolve_model(provider or None, model or None)


_PF_VERSION: dict[str, Any] = {}


def promptfoo_info() -> dict[str, Any]:
    """Promptfoo CLI version, read once per server process (the CLI is slow to start)."""
    if "version" not in _PF_VERSION:
        _PF_VERSION["version"] = promptfoo_version()
    return {"found": bool(_PF_VERSION["version"]), "version": _PF_VERSION["version"]}


def status(agent: str, model: str | None, judge: str | None) -> dict[str, Any]:
    agent_ids = config.AGENT_ORDER if agent in (None, "", "all") else [agent]
    specs = [load_agent_spec(a) for a in agent_ids]
    states = [(s, *approval_state(s)) for s in specs]
    approved = sum(1 for _, ok, _ in states if ok)
    if len(specs) == 1:
        s, ok, reason = states[0]
        spec_label = f"{s.spec_id} v{s.version} · {'approved' if ok else 'not approved'}"
    else:
        spec_label = f"{approved} / {len(specs)} specs approved"
        reason = "; ".join(r for _, ok, r in states if not ok) or "approved"
    provider, model_name = parse_model(model)
    info = get_provider(provider)
    j = judges.info(judge)
    return {
        "agents": {"up": approved == len(specs), "label": spec_label, "detail": reason},
        "model": {"up": info.available, "label": f"{provider} · {model_name}", "kind": KIND_NOTE.get(info.kind, info.kind), "hint": "" if info.available else info.setup_hint},
        "judge": {"up": j["configured"], "label": f"{j['judge']} · {j['model']}"},
        "promptfoo": promptfoo_info(),
    }


# ---------------------------------------------------------------------------
# card results
# ---------------------------------------------------------------------------
@lru_cache(maxsize=512)
def _run_judge(config_path: str | None) -> str:
    """The judge a run was graded with, from the run's stored Promptfoo config."""
    if not config_path:
        return ""
    path = config.ROOT / config_path
    try:
        cfg = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return ""
    provider = ((cfg.get("defaultTest") or {}).get("options") or {}).get("provider")
    if isinstance(provider, dict):
        return str(provider.get("id") or "")
    return str(provider or "")


def _pretty(value: Any, limit: int) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return value[:limit]
    text = json.dumps(value, ensure_ascii=False, indent=2)
    return text if len(text) <= limit else text[:limit] + "\n… (truncated)"


def _raw(row: dict[str, Any]) -> dict[str, Any]:
    return db.loads(row.get("raw_json"), {}) or {}


def _row_tokens(row: dict[str, Any], key: str, attempts: int) -> dict[str, int]:
    raw = _raw(row)
    target = int(((raw.get("tokenUsage") or {}).get("total")) or row.get("tokens_total") or 0)
    judge = judge_calls = 0
    for comp in (raw.get("gradingResult") or {}).get("componentResults") or []:
        if (comp.get("assertion") or {}).get("metric") != key:
            continue
        used = comp.get("tokensUsed") or {}
        if used.get("total"):
            judge += int(used["total"])
            judge_calls += int(used.get("numRequests") or 1)
    return {"target": target, "judge": judge, "calls": attempts + judge_calls}


def _reason_text(assertions: list[dict[str, Any]]) -> str:
    lines = []
    for a in assertions:
        mark = "✔" if a.get("pass") else "✖"
        lines.append(f"{mark} [{a.get('type')}] {a.get('reason') or ''}".rstrip())
    return "\n".join(lines)


def _summary_reason(details: list[dict[str, Any]], status: str) -> str:
    if status == "error":
        bad = next((d for d in details if d["status"] == "error"), None)
        return f"{bad['test_id']}: {bad['error']}" if bad else "No assertion for this criterion ran."
    # The most telling Promptfoo reason: the first failure, or the first informative pass.
    want_pass = status != "fail"
    for d in details:
        for a in d["assertions"]:
            if bool(a.get("pass")) == want_pass and a.get("reason") and a.get("reason") != "Assertion passed":
                return f"{d['test_id']}: {a['reason']}"
    passed = sum(1 for d in details for a in d["assertions"] if a.get("pass"))
    total = sum(len(d["assertions"]) for d in details)
    return f"{passed} of {total} assertions passed on {len(details)} case{'s' if len(details) != 1 else ''}."


def card_result(card: catalog.Card, run: dict[str, Any], rows: list[dict[str, Any]], attempts: dict[str, int], *, stored: bool) -> dict[str, Any] | None:
    """The card's view of one evaluation run, or None when the run did not cover the card's test cases."""
    order = {tid: i for i, tid in enumerate(card.case_ids)}
    case_rows = sorted((r for r in rows if r["test_case_id"] in order), key=lambda r: (order[r["test_case_id"]], r.get("repeat_index") or 0))
    base = {
        "key": card.key,
        "threshold": card.threshold,
        "critical": card.critical,
        "cases_total": len(card.cases),
        "eval_run_id": run["eval_run_id"],
        "eval_type": run.get("eval_type"),
        "promptfoo_eval_id": run.get("promptfoo_eval_id"),
        "judge": _run_judge(run.get("config_path")),
        "at": run.get("completed_at") or run.get("started_at"),
        "stored": stored,
        "pf_type": ", ".join(card.pf_types),
    }
    if run.get("status") == "failed":
        return {**base, "status": "error", "score": None, "reason": (run.get("error") or "Promptfoo run failed")[:1200], "latency_ms": run.get("duration_ms") or 0,
                "case_numbers": [], "cases_run": 0, "cases_errored": 0, "rows": [], "model": ", ".join(data._target_labels(run.get("targets_json"))),
                "tokens": None, "ac_status": None, "assertions_passed": 0, "assertions_total": 0}
    if not case_rows:
        return None

    label = case_rows[0]["provider_label"]
    details, tokens = [], {"target": 0, "judge": 0, "calls": 0}
    for r in case_rows:
        mine = [a for a in r.get("assertions") or [] if a.get("metric") == card.key]
        if r["overall_status"] == "Error":
            row_status = "error"
        elif mine:
            row_status = "pass" if all(a.get("pass") for a in mine) else "fail"
        else:
            row_status = "error"
        t = _row_tokens(r, card.key, attempts.get(r.get("execution_id") or "", 0))
        for k in tokens:
            tokens[k] += t[k]
        details.append(
            {
                "case": order[r["test_case_id"]] + 1,
                "test_id": r["test_case_id"],
                "label": r.get("description") or r["test_case_id"],
                "status": row_status,
                "passed": row_status == "pass",
                # Display only: the mean of Promptfoo's own assertion scores for this criterion on this case.
                "score": round(mean(float(a.get("score") or 0) for a in mine), 4) if mine else None,
                "assertions": mine,
                "reason": _reason_text(mine) if mine else "",
                "error": (r.get("failure_details") or "no assertion for this criterion ran")[:1500] if row_status == "error" else "",
                "actual_output": _pretty(r.get("actual_output"), 6000),
                "input": _pretty(r.get("input_json"), 4000),
                "latency_ms": r.get("response_time_ms") or 0,
            }
        )

    ac = db.query_one("SELECT * FROM ac_results WHERE eval_run_id = ? AND ac_id = ? AND provider_label = ?", [run["eval_run_id"], card.key, label])
    errored = [d for d in details if d["status"] == "error"]
    if not ac or ac["status"] == "Not evaluated":
        status, score = "error", None
    else:
        score = ac["pass_rate"]
        status = "pass" if ac["status"] == "Met" else "fail"
        if errored:  # the criterion was not evaluated on every selected case
            status = "error"
    numbers = sorted({d["case"] for d in details})
    return {
        **base,
        "status": status,
        "score": score,
        "ac_status": ac["status"] if ac else "Not evaluated",
        "assertions_passed": ac["assertions_passed"] if ac else 0,
        "assertions_total": ac["assertions_total"] if ac else 0,
        "reason": _summary_reason(details, status),
        "latency_ms": sum(d["latency_ms"] for d in details),
        "case_numbers": numbers,
        "cases_run": len(numbers),
        "cases_errored": len({d["case"] for d in errored}),
        "model": label,
        "tokens": {"total": tokens["target"] + tokens["judge"], "target": {"total": tokens["target"]}, "judge": {"total": tokens["judge"]}, "calls": tokens["calls"]},
        "rows": details,
    }


def _attempts(eval_run_id: str) -> dict[str, int]:
    rows = db.query("SELECT execution_id, attempts FROM agent_executions WHERE eval_run_id = ?", [eval_run_id])
    return {r["execution_id"]: int(r["attempts"] or 0) for r in rows}


def _run_tokens(rows: list[dict[str, Any]], attempts: dict[str, int]) -> dict[str, Any]:
    target = judge = judge_calls = 0
    for r in rows:
        usage = _raw(r).get("tokenUsage") or {}
        target += int(usage.get("total") or 0)
        judge += int((usage.get("assertions") or {}).get("total") or 0)
        judge_calls += int((usage.get("assertions") or {}).get("numRequests") or 0)
    return {"target": {"total": target}, "judge": {"total": judge}, "calls": sum(attempts.values()) + judge_calls}


# ---------------------------------------------------------------------------
# running cards
# ---------------------------------------------------------------------------
def _error_all(keys: list[str], message: str) -> dict[str, Any]:
    return {"status": "error", "error": message, "results": {k: {"key": k, "status": "error", "score": None, "reason": message, "latency_ms": 0, "case_numbers": [], "cases_run": 0, "rows": [], "tokens": None} for k in keys}}


def run_cards(agent_id: str, items: list[dict[str, Any]], model: str | None, judge: str | None) -> dict[str, Any]:
    """Run the given cards of one agent in a single Promptfoo evaluation."""
    keys = [i["key"] for i in items]
    if agent_id not in config.AGENT_ORDER:
        return _error_all(keys, f"unknown agent '{agent_id}'")
    cards = []
    for item in items:
        c = catalog.card(item["key"])
        if c is None or c.agent_id != agent_id:
            return _error_all(keys, f"'{item['key']}' is not an acceptance criterion of {agent_id}")
        cards.append(c)

    try:
        provider, model_name = parse_model(model)
    except ValueError as exc:
        return _error_all(keys, str(exc))
    info = get_provider(provider)
    if not info.available:
        return _error_all(keys, f"{info.display_name} is not available: {info.setup_hint}.")
    ok, reason = approval_state(load_agent_spec(agent_id))
    if not ok:
        return _error_all(keys, f"The agent refuses to run: {reason}.")

    needs_judge = any("llm-rubric" in c.pf_types for c in cards)
    grader = None
    if needs_judge:
        j = judges.info(judge)
        if not j["configured"]:
            return _error_all(keys, f"The {j['name']} judge has no API key; pick another judge model.")
        grader = judge or None

    test_ids: list[str] = []
    for item, c in zip(items, cards):
        offset = max(0, int(item.get("offset") or 0))
        sample = max(1, int(item.get("sample") or 1))
        for tid in c.case_ids[offset: offset + sample]:
            if tid not in test_ids:
                test_ids.append(tid)
    if not test_ids:
        return _error_all(keys, "no test case selected")

    started = time.perf_counter()
    try:
        with RUN_LOCK:
            summary = run_agent_evaluation(
                agent_id,
                targets=[(provider, model_name)],
                metrics=keys,
                test_ids=test_ids,
                eval_type="criterion",
                label=f"dashboard: {', '.join(keys)}"[:200],
                grader=grader,
            )
    except Exception as exc:  # noqa: BLE001 - shown on the cards verbatim
        return _error_all(keys, f"{type(exc).__name__}: {exc}")

    eval_run_id = summary.get("eval_run_id")
    if not eval_run_id:
        return _error_all(keys, summary.get("error") or "the evaluation did not start")
    run = data.eval_run(eval_run_id) or {}
    rows = [r for r in db.query("SELECT * FROM evaluation_results WHERE eval_run_id = ? ORDER BY test_case_id, repeat_index", [eval_run_id])]
    for r in rows:
        r["assertions"] = db.loads(r.get("assertion_results_json"), [])
    attempts = _attempts(eval_run_id)
    METER.record(_run_tokens(rows, attempts))

    results = {}
    for c in cards:
        res = card_result(c, run, rows, attempts, stored=False)
        results[c.key] = res or {"key": c.key, "status": "error", "score": None, "reason": "The run produced no result for this card's test cases.", "latency_ms": 0, "case_numbers": [], "cases_run": 0, "rows": [], "tokens": None, "eval_run_id": eval_run_id}
    return {"status": summary.get("status"), "eval_run_id": eval_run_id, "elapsed_ms": int((time.perf_counter() - started) * 1000), "results": results}


# ---------------------------------------------------------------------------
# stored results (what the cards show on page load)
# ---------------------------------------------------------------------------
def stored_results(model: str | None) -> dict[str, Any]:
    """The latest stored result of every card on the given provider:model."""
    provider, model_name = parse_model(model)
    label = f"{provider}:{model_name}"
    runs = db.query(
        f"SELECT * FROM evaluation_runs WHERE eval_type IN ({','.join('?' for _ in CARD_SOURCES)}) "
        "AND status IN ('completed', 'failed') ORDER BY started_at DESC",
        list(CARD_SOURCES),
    )
    by_agent: dict[str, list[dict[str, Any]]] = {}
    for r in runs:
        if label in data._target_labels(r.get("targets_json")):
            by_agent.setdefault(r["agent_id"], []).append(r)

    out: dict[str, Any] = {}
    for agent_id in config.AGENT_ORDER:
        pending = {c.key: c for c in catalog.cards() if c.agent_id == agent_id}
        for run in by_agent.get(agent_id, []):
            if not pending:
                break
            metrics = set(db.loads(run.get("metrics_filter_json"), []) or [])
            rows: list[dict[str, Any]] | None = None
            attempts: dict[str, int] = {}
            for key in list(pending):
                if metrics and key not in metrics:
                    continue
                if rows is None and run["status"] == "completed":
                    rows = db.query("SELECT * FROM evaluation_results WHERE eval_run_id = ? AND provider_label = ? ORDER BY test_case_id, repeat_index", [run["eval_run_id"], label])
                    for r in rows:
                        r["assertions"] = db.loads(r.get("assertion_results_json"), [])
                    attempts = _attempts(run["eval_run_id"])
                res = card_result(pending[key], run, rows or [], attempts, stored=True)
                if res:
                    out[key] = res
                    del pending[key]
    return out
