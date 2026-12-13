"""Run Promptfoo evaluations and store the results.

Evaluation types
  agent          individual agent evaluation (agent config + dataset)
  criterion      dashboard card run: selected acceptance criteria on selected test cases
  comparison     same dataset against several provider/model targets
  regression     re-run of the existing dataset, compared with a baseline
  post_execution replay of an output produced inside a workflow run
  workflow       end-to-end LangGraph workflow evaluation
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import time
import uuid
from pathlib import Path
from statistics import mean
from typing import Any, Callable

from qa_framework import config
from qa_framework.evaluation import config_builder
from qa_framework.evaluation.normalizer import normalise_results
from qa_framework.evaluation.spec_validation import validate
from qa_framework.llm.providers import resolve_model
from qa_framework.sdd.spec_loader import load_agent_spec
from qa_framework.storage import db

log = logging.getLogger("qa_framework.evaluation")

PROMPTFOO_OK_EXIT_CODES = {0, 100}  # 100 = some tests failed (still a valid run)


class PromptfooNotFoundError(RuntimeError):
    pass


def new_eval_run_id(prefix: str = "EVAL") -> str:
    return f"{prefix}-{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"


PINNED_PROMPTFOO = "0.127.0"  # keep in step with package.json


def promptfoo_command() -> list[str]:
    """PROMPTFOO_BIN, then a local `npm install` (node_modules), then a global install, then npx (pinned)."""
    local = config.ROOT / "node_modules" / ".bin" / ("promptfoo.cmd" if os.name == "nt" else "promptfoo")
    exe = os.getenv("PROMPTFOO_BIN") or (str(local) if local.exists() else None) or shutil.which("promptfoo")
    if exe:
        return [exe]
    npx = shutil.which("npx")
    if npx:
        return [npx, "-y", f"promptfoo@{PINNED_PROMPTFOO}"]
    raise PromptfooNotFoundError("Promptfoo CLI not found: install it with `npm install -g promptfoo` or set PROMPTFOO_BIN")


def promptfoo_version() -> str | None:
    # The CLI writes UTF-8; decoding with the Windows code page (cp1252) crashed the reader and lost the version.
    env = dict(os.environ, PROMPTFOO_DISABLE_UPDATE="1", PROMPTFOO_DISABLE_TELEMETRY="1", NO_COLOR="1", FORCE_COLOR="0")
    try:
        out = subprocess.run(promptfoo_command() + ["--version"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120, env=env)
    except Exception:
        return None
    versions = re.findall(r"^\s*v?(\d+\.\d+\.\d+\S*)\s*$", out.stdout or "", re.MULTILINE)
    return versions[-1] if versions else None


def implementation_version(agent_id: str) -> str | None:
    if agent_id == "workflow":
        from qa_framework.workflow import graph

        import hashlib
        import inspect

        return "1.0.0+" + hashlib.sha1(inspect.getsource(graph).encode()).hexdigest()[:8]
    from qa_framework.agents.registry import create_agent

    try:
        return create_agent(agent_id, enforce_approval=False, persist=False).agent_version
    except Exception:
        return None


def _run_cli(config_path: Path, output_path: Path, log_path: Path, eval_run_id: str, repeat: int = 1, timeout_s: int = 4 * 3600) -> tuple[int, str]:
    cmd = promptfoo_command() + [
        "eval",
        "-c",
        str(config_path),
        "-o",
        str(output_path),
        "--no-cache",
        "--no-progress-bar",
        "-j",
        "1",
    ]
    if repeat > 1:
        cmd += ["--repeat", str(repeat)]
    env = dict(os.environ)
    env.update(
        {
            "PROMPTFOO_PYTHON": config.PYTHON_EXECUTABLE,
            "PROMPTFOO_DISABLE_TELEMETRY": "1",
            "PROMPTFOO_DISABLE_UPDATE": "1",
            "QA_EVAL_RUN_ID": eval_run_id,
            "PYTHONIOENCODING": "utf-8",
            "NO_COLOR": "1",
            "FORCE_COLOR": "0",
        }
    )
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with open(log_path, "w", encoding="utf-8", errors="replace") as fh:
        fh.write(f"$ {' '.join(cmd)}\n")
        fh.flush()
        proc = subprocess.run(cmd, cwd=str(config.ROOT), env=env, stdout=fh, stderr=subprocess.STDOUT, timeout=timeout_s)
    return proc.returncode, " ".join(cmd)


def _execute(
    *,
    agent_id: str,
    eval_type: str,
    cfg: dict[str, Any],
    targets: list[tuple[str, str]] | None,
    datasets: list[str] | None = None,
    metrics: list[str] | None = None,
    repeat: int = 1,
    label: str | None = None,
    workflow_run_id: str | None = None,
    eval_run_id: str | None = None,
    on_start: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    config.ensure_dirs()
    spec = load_agent_spec(agent_id)
    eval_run_id = eval_run_id or new_eval_run_id()
    run_cfg_path, audit_path = config_builder.write_run_config(agent_id, cfg, eval_run_id)
    raw_path = config.PROMPTFOO_RESULTS_DIR / f"{eval_run_id}.json"
    log_path = config.LOGS_DIR / f"{eval_run_id}.log"
    started = time.perf_counter()
    db.insert(
        "evaluation_runs",
        {
            "eval_run_id": eval_run_id,
            "eval_type": eval_type,
            "agent_id": agent_id,
            "agent_version": implementation_version(agent_id),
            "spec_version": spec.version,
            "spec_hash": spec.content_hash,
            "targets_json": [{"provider": p, "model": m} for p, m in (targets or [])],
            "datasets_json": datasets,
            "metrics_filter_json": metrics,
            "repeat": repeat,
            "workflow_run_id": workflow_run_id,
            "config_path": audit_path.relative_to(config.ROOT).as_posix(),
            "raw_result_path": raw_path.relative_to(config.ROOT).as_posix(),
            "status": "running",
            "started_at": db.now_iso(),
            "log_path": log_path.relative_to(config.ROOT).as_posix(),
            "label": label,
        },
    )
    if on_start:
        on_start(eval_run_id)
    error = None
    command = None
    try:
        code, command = _run_cli(run_cfg_path, raw_path, log_path, eval_run_id, repeat=repeat)
        if code not in PROMPTFOO_OK_EXIT_CODES or not raw_path.exists():
            tail = log_path.read_text(encoding="utf-8", errors="replace")[-1500:] if log_path.exists() else ""
            error = f"promptfoo exited with code {code}. {tail}"
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
    finally:
        try:
            run_cfg_path.unlink(missing_ok=True)
        except OSError:
            pass

    duration = int((time.perf_counter() - started) * 1000)
    if error:
        db.update("evaluation_runs", "eval_run_id", eval_run_id, {"status": "failed", "error": error[:4000], "completed_at": db.now_iso(), "duration_ms": duration, "command": command})
        return {"eval_run_id": eval_run_id, "agent_id": agent_id, "eval_type": eval_type, "status": "failed", "error": error[:1500]}

    try:
        raw = json.loads(raw_path.read_text(encoding="utf-8"))
        rows = normalise_results(raw, eval_run_id, spec)
        for r in rows:
            r["created_at"] = db.now_iso()
        verdicts = validate(spec, rows)
        ac_rows = []
        for label_, v in verdicts.items():
            for a in v["ac_rows"]:
                ac_rows.append({"eval_run_id": eval_run_id, "agent_id": agent_id, **a})
        db.insert_many("evaluation_results", rows)
        db.insert_many("ac_results", ac_rows)
    except Exception as exc:
        # Never leave a run stuck in 'running', and never keep half of its results.
        error = f"could not process the Promptfoo results: {type(exc).__name__}: {exc}"
        for table in ("evaluation_results", "ac_results"):
            db.execute(f"DELETE FROM {table} WHERE eval_run_id = ?", [eval_run_id])
        db.update("evaluation_runs", "eval_run_id", eval_run_id, {"status": "failed", "error": error[:4000], "completed_at": db.now_iso(), "duration_ms": duration, "command": command})
        return {"eval_run_id": eval_run_id, "agent_id": agent_id, "eval_type": eval_type, "status": "failed", "error": error[:1500]}

    total = len(rows)
    passed = sum(1 for r in rows if r["overall_status"] == "Pass")
    failed = sum(1 for r in rows if r["overall_status"] == "Fail")
    errors = sum(1 for r in rows if r["overall_status"] == "Error")
    comp_values = [v["compliance_pct"] for v in verdicts.values() if v["compliance_pct"] is not None]
    summary = {
        "eval_run_id": eval_run_id,
        "agent_id": agent_id,
        "eval_type": eval_type,
        "status": "completed",
        "promptfoo_eval_id": raw.get("evalId"),
        "total_tests": total,
        "passed": passed,
        "failed": failed,
        "errors": errors,
        "pass_rate": round(passed / total, 4) if total else None,
        "avg_score": round(mean(r["overall_score"] for r in rows), 4) if rows else None,
        "compliance_pct": round(mean(comp_values), 1) if comp_values else None,
        "compliant": all(v["compliant"] for v in verdicts.values()) if verdicts else False,
        "spec_violations": sorted({s for v in verdicts.values() for s in v["spec_violations"]}),
        "verdict_reasons": {k: v["verdict_reasons"] for k, v in verdicts.items()},
        "per_target": {k: {kk: v[kk] for kk in ("pass_rate", "compliance_pct", "compliant", "dimension_means")} for k, v in verdicts.items()},
        "raw_result_path": raw_path.relative_to(config.ROOT).as_posix(),
        "duration_ms": duration,
    }
    db.update(
        "evaluation_runs",
        "eval_run_id",
        eval_run_id,
        {
            "status": "completed",
            "promptfoo_eval_id": summary["promptfoo_eval_id"],
            "command": command,
            "total_tests": total,
            "passed": passed,
            "failed": failed,
            "errors": errors,
            "pass_rate": summary["pass_rate"],
            "avg_score": summary["avg_score"],
            "compliance_pct": summary["compliance_pct"],
            "compliant": summary["compliant"],
            "completed_at": db.now_iso(),
            "duration_ms": duration,
        },
    )
    return summary


def default_targets(targets: list[tuple[str, str | None]] | None) -> list[tuple[str, str]]:
    if not targets:
        return [resolve_model(None, None)]
    return [resolve_model(p, m) for p, m in targets]


def run_agent_evaluation(
    agent_id: str,
    *,
    targets: list[tuple[str, str | None]] | None = None,
    datasets: list[str] | None = None,
    categories: list[str] | None = None,
    metrics: list[str] | None = None,
    test_ids: list[str] | None = None,
    repeat: int = 1,
    eval_type: str = "agent",
    label: str | None = None,
    grader: str | None = None,
    eval_run_id: str | None = None,
    on_start: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    resolved = default_targets(targets)
    if len(resolved) > 1 and eval_type == "agent":
        eval_type = "comparison"
    cfg = config_builder.build_agent_run_config(agent_id, resolved, datasets=datasets, categories=categories, metrics=metrics, test_ids=test_ids, label=label, grader=grader)
    if not cfg["tests"]:
        return {"agent_id": agent_id, "status": "failed", "error": "no tests selected"}
    return _execute(agent_id=agent_id, eval_type=eval_type, cfg=cfg, targets=resolved, datasets=datasets, metrics=metrics, repeat=repeat, label=label, eval_run_id=eval_run_id, on_start=on_start)


def run_post_execution_evaluation(agent_id: str, execution_id: str, workflow_run_id: str | None = None, on_start: Callable[[str], None] | None = None) -> dict[str, Any]:
    row = db.query_one("SELECT input_json, llm_provider, model FROM agent_executions WHERE execution_id = ?", [execution_id])
    if not row:
        raise ValueError(f"execution {execution_id} not found")
    cfg = config_builder.build_post_execution_config(agent_id, execution_id, db.loads(row["input_json"]), f"POST-{execution_id}")
    return _execute(
        agent_id=agent_id,
        eval_type="post_execution",
        cfg=cfg,
        targets=[(row["llm_provider"], row["model"])],
        workflow_run_id=workflow_run_id,
        label=f"post-execution {execution_id}",
        on_start=on_start,
    )


def run_workflow_evaluation(
    *,
    targets: list[tuple[str, str | None]] | None = None,
    test_ids: list[str] | None = None,
    label: str | None = None,
    grader: str | None = None,
    eval_run_id: str | None = None,
    on_start: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    resolved = default_targets(targets)
    cfg = config_builder.build_workflow_run_config(resolved, test_ids=test_ids, label=label, grader=grader)
    return _execute(agent_id="workflow", eval_type="workflow", cfg=cfg, targets=resolved, label=label, eval_run_id=eval_run_id, on_start=on_start)
