"""Compose Promptfoo run configurations from the per-agent base configs.

The framework never grades outputs itself: it only selects providers/models,
datasets, test categories and acceptance-criterion metrics, then hands the
resulting config to the Promptfoo CLI. Generated configs are written next to the
base config so every relative ``file://`` reference keeps working.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import yaml

from qa_framework import config
from qa_framework.sdd.spec_loader import load_agent_spec

# Deterministic checks that need no reference data - used for post-execution
# evaluation of outputs produced inside a workflow run.
POST_EXECUTION_CHECKS: dict[str, list[tuple[str, str, str]]] = {
    "requirement_analysis": [("requirement_checks", "invariants", "AC-RA-02"), ("requirement_checks", "no_invented_numbers", "AC-RA-06")],
    "test_planning": [
        ("test_planning_checks", "invariants", "AC-TP-02"),
        ("test_planning_checks", "known_references", "AC-TP-03"),
        ("test_planning_checks", "fr_coverage", "AC-TP-04"),
        ("test_planning_checks", "plan_completeness", "AC-TP-06"),
    ],
    "test_case_generation": [
        ("test_case_checks", "invariants", "AC-TCG-02"),
        ("test_case_checks", "type_coverage", "AC-TCG-03"),
        ("test_case_checks", "summary_consistency", "AC-TCG-05"),
        ("test_case_checks", "no_duplicates", "AC-TCG-06"),
    ],
    "security_testing": [("security_checks", "invariants", "AC-SEC-02"), ("security_checks", "scenario_count", "AC-SEC-04")],
    "test_data_generation": [
        ("test_data_checks", "invariants", "AC-TDG-02"),
        ("test_data_checks", "completeness", "AC-TDG-05"),
        ("test_data_checks", "consistency", "AC-TDG-06"),
    ],
    "execution_analysis": [("execution_checks", "summary_counts", "AC-EA-02"), ("execution_checks", "failure_set", "AC-EA-03")],
    "defect_analysis": [("defect_checks", "invariants", "AC-DA-02"), ("defect_checks", "defect_completeness", "AC-DA-05")],
    "report_generation": [
        ("report_checks", "metrics", "AC-RPT-02"),
        ("report_checks", "agent_results", "AC-RPT-03"),
        ("report_checks", "evaluation_traceability", "AC-RPT-04"),
        ("report_checks", "readiness", "AC-RPT-05"),
    ],
}


def base_config_path(agent_id: str) -> Path:
    if agent_id == "workflow":
        return config.WORKFLOW_EVAL_CONFIG
    return config.EVAL_AGENT_CONFIG_DIR / f"{agent_id}.yaml"


def load_base_config(agent_id: str) -> dict[str, Any]:
    return yaml.safe_load(base_config_path(agent_id).read_text(encoding="utf-8"))


def default_dataset_paths(agent_id: str) -> list[Path]:
    spec = load_agent_spec(agent_id)
    ds = spec.evaluation.get("dataset")
    return [config.ROOT / ds] if ds else []


def available_datasets(agent_id: str) -> list[str]:
    """Dataset files usable for an agent: its own dataset plus any extra files named <agent_id>*.json."""
    own = [p.relative_to(config.ROOT).as_posix() for p in default_dataset_paths(agent_id)]
    extra = sorted(p.relative_to(config.ROOT).as_posix() for p in config.EVAL_DATASET_DIR.glob(f"extra/{agent_id}*.json"))
    return own + [e for e in extra if e not in own]


def load_tests(dataset_paths: list[Path]) -> list[dict[str, Any]]:
    tests: list[dict[str, Any]] = []
    for p in dataset_paths:
        data = json.loads(Path(p).read_text(encoding="utf-8"))
        tests.extend(data if isinstance(data, list) else data.get("tests", []))
    return tests


def test_categories(agent_id: str) -> list[str]:
    cats = {(t.get("metadata") or {}).get("category", "uncategorised") for t in load_tests(default_dataset_paths(agent_id))}
    return sorted(cats)


def _metric_filter(agent_id: str, metrics: list[str] | None) -> set[str] | None:
    """Accept AC IDs and/or dimension names; return the set of AC IDs to keep."""
    if not metrics:
        return None
    spec = load_agent_spec(agent_id)
    keep: set[str] = set()
    for m in metrics:
        if m in spec.ac_map:
            keep.add(m)
        else:
            keep.update(ac.id for ac in spec.acceptance_criteria if ac.dimension == m)
    return keep


def _filter_asserts(asserts: list[dict[str, Any]] | None, keep: set[str] | None) -> list[dict[str, Any]]:
    if asserts is None:
        return []
    if keep is None:
        return list(asserts)
    return [a for a in asserts if a.get("metric") in keep]


# Local CPU inference can take many minutes per agent call; cloud providers keep the config's timeout.
SLOW_PROVIDER_TIMEOUT_MS = {"ollama": 3_600_000}


def _provider_timeout(p: dict[str, Any], provider: str) -> None:
    if provider in SLOW_PROVIDER_TIMEOUT_MS:
        p["config"]["timeout"] = max(int(p["config"].get("timeout", 0) or 0), SLOW_PROVIDER_TIMEOUT_MS[provider])


def apply_grader(cfg: dict[str, Any], grader: str | None) -> None:
    """Swap the judge used by model-graded assertions (llm-rubric).

    ``grader`` is a judge key (``groq``, ``nvidia``, ``gemini``), ``key:model`` or a
    Promptfoo provider id; without one, ``QA_GRADER_PROVIDER`` applies, and without
    that the base config keeps its own judge.
    """
    from qa_framework.evaluation import judges

    grader = grader or judges.env_grader()
    if not grader:
        return
    options = cfg.setdefault("defaultTest", {}).setdefault("options", {})
    options["provider"] = judges.provider_block(grader)


def build_agent_run_config(
    agent_id: str,
    targets: list[tuple[str, str]],
    *,
    datasets: list[str] | None = None,
    categories: list[str] | None = None,
    metrics: list[str] | None = None,
    test_ids: list[str] | None = None,
    label: str | None = None,
    grader: str | None = None,
) -> dict[str, Any]:
    cfg = load_base_config(agent_id)
    apply_grader(cfg, grader)
    base_provider = cfg["providers"][0]
    providers = []
    for provider, model in targets:
        p = copy.deepcopy(base_provider)
        p.setdefault("config", {})
        p["config"]["llm_provider"] = provider
        p["config"]["model"] = model
        _provider_timeout(p, provider)
        p["label"] = f"{provider}:{model}"
        providers.append(p)
    cfg["providers"] = providers

    paths = [config.ROOT / d for d in datasets] if datasets else default_dataset_paths(agent_id)
    tests = load_tests(paths)
    if categories:
        tests = [t for t in tests if (t.get("metadata") or {}).get("category") in categories]
    if test_ids:
        tests = [t for t in tests if (t.get("vars") or {}).get("test_id") in test_ids]
    keep = _metric_filter(agent_id, metrics)
    if keep is not None:
        dt = cfg.setdefault("defaultTest", {})
        dt["assert"] = _filter_asserts(dt.get("assert"), keep)
        filtered = []
        for t in tests:
            t = copy.deepcopy(t)
            t["assert"] = _filter_asserts(t.get("assert"), keep)
            if t["assert"] or dt["assert"]:
                filtered.append(t)
        tests = filtered
    cfg["tests"] = tests
    if label:
        cfg["description"] = f"{cfg.get('description', '')} [{label}]"
    return cfg


def build_post_execution_config(agent_id: str, execution_id: str, agent_input: Any, test_id: str) -> dict[str, Any]:
    """Evaluate a recorded workflow output with the replay provider (deterministic checks only)."""
    cfg = load_base_config(agent_id)
    cfg["providers"] = [{"id": "file://../providers/replay_provider.py", "label": f"replay:{agent_id}", "config": {"timeout": 300000}}]
    asserts = [
        {"type": "python", "value": f"file://../assertions/{module}.py:{fn}", "metric": ac}
        for module, fn, ac in POST_EXECUTION_CHECKS.get(agent_id, [])
    ]
    cfg["tests"] = [
        {
            "description": f"{test_id} post-execution evaluation of {execution_id}",
            "vars": {"test_id": test_id, "execution_id": execution_id, "input": agent_input},
            "metadata": {"category": "post_execution"},
            "assert": asserts,
        }
    ]
    cfg["description"] = f"{cfg.get('description', '')} [post-execution {execution_id}]"
    return cfg


def build_workflow_run_config(targets: list[tuple[str, str]], test_ids: list[str] | None = None, label: str | None = None, grader: str | None = None) -> dict[str, Any]:
    cfg = load_base_config("workflow")
    apply_grader(cfg, grader)
    base_provider = cfg["providers"][0]
    providers = []
    for provider, model in targets:
        p = copy.deepcopy(base_provider)
        p["config"]["llm_provider"] = provider
        p["config"]["model"] = model
        _provider_timeout(p, provider)
        p["label"] = f"workflow@{provider}:{model}"
        providers.append(p)
    cfg["providers"] = providers
    tests = load_tests([config.EVAL_DATASET_DIR / "workflow_tests.json"])
    if test_ids:
        tests = [t for t in tests if (t.get("vars") or {}).get("test_id") in test_ids]
    cfg["tests"] = tests
    if label:
        cfg["description"] = f"{cfg.get('description', '')} [{label}]"
    return cfg


def write_run_config(agent_id: str, cfg: dict[str, Any], eval_run_id: str) -> tuple[Path, Path]:
    """Write the generated config next to the base config (relative paths stay valid) and an audit copy."""
    base = base_config_path(agent_id)
    run_path = base.parent / f".run-{eval_run_id}.yaml"
    text = "# Generated by qa_framework.evaluation.config_builder - do not edit\n" + yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True, width=200)
    run_path.write_text(text, encoding="utf-8")
    audit_dir = config.RUN_CONFIG_DIR / eval_run_id
    audit_dir.mkdir(parents=True, exist_ok=True)
    audit = audit_dir / "promptfooconfig.yaml"
    audit.write_text(f"# base config: {base.relative_to(config.ROOT).as_posix()}\n" + text, encoding="utf-8")
    return run_path, audit
