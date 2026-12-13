"""Requirement -> specification -> acceptance criterion -> Promptfoo assertion -> result traceability."""

from __future__ import annotations

import csv
import json
from collections import Counter
from pathlib import Path
from typing import Any

import yaml

from qa_framework import config
from qa_framework.sdd.spec_loader import Spec, load_all_agent_specs, load_workflow_spec


def read_traceability_csv() -> list[dict[str, str]]:
    with open(config.TRACEABILITY_CSV, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def _collect_metrics(node: Any, counter: Counter) -> None:
    if isinstance(node, dict):
        if "type" in node and isinstance(node.get("metric"), str):
            counter[node["metric"]] += 1
        for v in node.values():
            _collect_metrics(v, counter)
    elif isinstance(node, list):
        for v in node:
            _collect_metrics(v, counter)


def assertion_metric_counts(config_path: Path, dataset_paths: list[Path]) -> Counter:
    counter: Counter = Counter()
    if config_path.exists():
        cfg = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
        _collect_metrics(cfg.get("defaultTest", {}), counter)
        _collect_metrics(cfg.get("tests", []) if isinstance(cfg.get("tests"), list) else [], counter)
    for dp in dataset_paths:
        if dp.exists():
            _collect_metrics(json.loads(dp.read_text(encoding="utf-8")), counter)
    return counter


def ac_assertion_coverage(spec: Spec) -> dict[str, int]:
    """Number of Promptfoo assertions that carry each acceptance criterion ID as metric."""
    ev = spec.evaluation
    cfg = config.ROOT / ev["config"] if ev.get("config") else Path("__missing__")
    ds = [config.ROOT / ev["dataset"]] if ev.get("dataset") else []
    counts = assertion_metric_counts(cfg, ds)
    return {ac.id: counts.get(ac.id, 0) for ac in spec.acceptance_criteria}


def traceability_matrix() -> list[dict[str, Any]]:
    """One row per acceptance criterion with its requirement links, test coverage and latest status."""
    from qa_framework.storage import db

    rows: list[dict[str, Any]] = []
    specs = load_all_agent_specs() + [load_workflow_spec()]
    for spec in specs:
        coverage = ac_assertion_coverage(spec)
        latest = db.query_one(
            "SELECT eval_run_id FROM evaluation_runs WHERE agent_id = ? AND status = 'completed' "
            "AND eval_type IN ('agent','workflow') ORDER BY started_at DESC LIMIT 1",
            [spec.agent_id],
        )
        ac_status: dict[str, dict] = {}
        if latest:
            for r in db.query("SELECT * FROM ac_results WHERE eval_run_id = ?", [latest["eval_run_id"]]):
                # keep the worst status when several provider labels exist
                prev = ac_status.get(r["ac_id"])
                if prev is None or (prev["status"] == "Met" and r["status"] != "Met"):
                    ac_status[r["ac_id"]] = r
        for ac in spec.acceptance_criteria:
            st = ac_status.get(ac.id)
            rows.append(
                {
                    "requirement_ids": ", ".join(spec.requirements),
                    "spec_id": spec.spec_id,
                    "spec_version": spec.version,
                    "agent_id": spec.agent_id,
                    "ac_id": ac.id,
                    "dimension": ac.dimension,
                    "critical": ac.critical,
                    "description": ac.description,
                    "assertions": coverage.get(ac.id, 0),
                    "dataset": spec.evaluation.get("dataset"),
                    "latest_eval_run": latest["eval_run_id"] if latest else None,
                    "latest_status": st["status"] if st else ("Not evaluated" if latest else "No evaluation yet"),
                    "latest_pass_rate": st["pass_rate"] if st else None,
                }
            )
    return rows
