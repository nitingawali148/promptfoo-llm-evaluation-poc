"""Build the POC presentation page from real project data.

    .venv\\Scripts\\python.exe scripts\\build_presentation.py

Reads the specs, datasets, unit-test count, provider catalogue and the stored evaluation
results (SQLite), embeds them as JSON in scripts/presentation_template.html and writes
POC_Presentation.html at the repository root. Screenshots are taken from docs/images/.
Nothing on the page is typed in by hand: every number comes from this data.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from qa_framework import config  # noqa: E402
from qa_framework.evaluation.regression import compare_runs  # noqa: E402
from qa_framework.llm.providers import PROVIDERS, catalogue, provider_status  # noqa: E402
from qa_framework.reporting import data  # noqa: E402
from qa_framework.sdd.spec_loader import all_spec_documents, load_all_agent_specs  # noqa: E402
from qa_framework.storage import db  # noqa: E402

TEMPLATE = ROOT / "scripts" / "presentation_template.html"
OUTPUT = ROOT / "POC_Presentation.html"
IMAGES = ROOT / "docs" / "images"
GROQ_LABEL = "groq:openai/gpt-oss-20b"
BASELINE_PROVIDERS = ("rule_based", "mock")

SCREENSHOTS = [
    ("01-overview.jpg", "Overview", "KPIs, SDD lifecycle status, pass rate and outcomes per agent"),
    ("02-sdd.jpg", "SDD Management", "Spec register, versions, review and approval, traceability"),
    ("03-agents.jpg", "Agent Management", "Spec, ACs and system prompt per agent; run it on any provider"),
    ("04-evaluation.jpg", "Agent Evaluation", "Promptfoo runs with filters, per-test assertions and AC status"),
    ("05-monitoring.jpg", "Live Monitoring", "LangGraph run: node events, agent cards and timeline"),
    ("06-comparison.jpg", "Model Comparison", "Same tests on every provider: pass rate, score, latency, tokens"),
    ("07-providers.jpg", "Providers and models", "Every provider with its live model catalogue"),
    ("08-regression.jpg", "Regression Testing", "Baseline vs current per test and per AC, with the spec diff"),
    ("09-reports.jpg", "Reports", "Agent, consolidated, SDD, regression, security and provider reports"),
]


def unit_test_count() -> int:
    out = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q"], cwd=ROOT, capture_output=True, text=True).stdout
    per_file = re.findall(r"^\S+\.py: (\d+)$", out, re.M)  # -q prints "tests/test_x.py: 31" per file
    if per_file:
        return sum(int(n) for n in per_file)
    m = re.search(r"(\d+) tests? collected", out)
    return int(m.group(1)) if m else 0


def agents_block() -> list[dict]:
    out = []
    for spec in load_all_agent_specs():
        role = spec.section("Agent Role").split("\n\n")[0].strip()
        acs = [{"id": a.id, "description": a.description, "dimension": a.dimension, "critical": a.critical} for a in spec.acceptance_criteria]
        out.append({"id": spec.agent_id, "name": spec.agent_name, "prefix": spec.prefix, "spec_id": spec.spec_id, "version": spec.version, "role": role, "depends_on": spec.depends_on, "acs": acs})
    order = {a: i for i, a in enumerate(config.AGENT_ORDER)}
    return sorted(out, key=lambda a: order.get(a["id"], 99))


def run_row(r: dict | None) -> dict | None:
    if not r:
        return None
    return {k: r.get(k) for k in ("eval_run_id", "spec_version", "passed", "failed", "errors", "total_tests", "pass_rate", "compliance_pct", "compliant", "label")}


def results_block() -> dict:
    baseline, latest, verdicts = {}, {}, []
    for agent_id in config.AGENT_ORDER:
        b = db.query_one("SELECT * FROM evaluation_runs WHERE agent_id=? AND eval_type='agent' AND status='completed' AND label LIKE 'baseline%' ORDER BY started_at DESC LIMIT 1", [agent_id])
        rows = db.query("SELECT * FROM evaluation_runs WHERE agent_id=? AND eval_type IN ('agent','regression') AND status='completed' ORDER BY started_at DESC", [agent_id])
        # Latest full-dataset Groq run; runs cut short by provider errors (rate limits) are skipped when a clean one exists.
        full = [r for r in rows if GROQ_LABEL in data._target_labels(r["targets_json"]) and (not b or (r["total_tests"] or 0) >= (b["total_tests"] or 0))]
        cur = next((r for r in full if not r.get("errors")), full[0] if full else None)
        baseline[agent_id], latest[agent_id] = run_row(b), run_row(cur)
        if b and cur and b["eval_run_id"] != cur["eval_run_id"]:
            cmp = compare_runs(b["eval_run_id"], cur["eval_run_id"])
            verdicts.append({
                "agent_id": agent_id, "verdict": cmp["verdict"],
                "spec": f"{cmp['baseline']['spec_version']} → {cmp['current']['spec_version']}",
                "resolved": cmp["violations_resolved"], "introduced": cmp["violations_introduced"],
                "errors": cur.get("errors") or 0,
            })
    wf = data.latest_eval_run("workflow", ("workflow",))
    return {"baseline": baseline, "latest": latest, "verdicts": verdicts, "workflow": run_row(wf)}


def comparison_block() -> dict:
    """Per provider:model across agents: the latest all-provider comparison, the Ollama run and Groq's latest runs."""
    runs = data.comparison_runs()
    main_ids = [r["eval_run_id"] for r in runs if (r.get("label") or "").startswith("all providers")]
    ollama_ids = [r["eval_run_id"] for r in runs if (r.get("label") or "").startswith("ollama")]
    groq_ids = [r["eval_run_id"] for r in (results_block_cache["latest"].values()) if r]
    rows = []
    rows += data.provider_comparison(None, main_ids) if main_ids else []
    rows += [r for r in (data.provider_comparison(None, ollama_ids) if ollama_ids else []) if r["provider_label"].startswith("ollama:")]
    rows += [r for r in (data.provider_comparison(None, groq_ids) if groq_ids else []) if r["provider_label"] == GROQ_LABEL]
    by_label: dict[str, dict] = {}
    for r in rows:
        agg = by_label.setdefault(r["provider_label"], {"label": r["provider_label"], "tests": 0, "passed": 0, "errors": 0, "lat": 0.0, "tok": 0.0, "agents": set(), "score": 0.0})
        agg["tests"] += r["tests"]
        agg["passed"] += r["passed"]
        agg["errors"] += r["errors"]
        agg["lat"] += (r["avg_latency_ms"] or 0) * r["tests"]
        agg["tok"] += (r["avg_tokens"] or 0) * r["tests"]
        agg["score"] += (r["avg_score"] or 0) * r["tests"]
        agg["agents"].add(r["agent_id"])
    order = list(PROVIDERS)
    out = []
    for lbl, a in by_label.items():
        prov = lbl.split(":", 1)[0]
        out.append({
            "label": lbl, "provider": prov, "model": lbl.split(":", 1)[1], "name": PROVIDERS[prov].display_name if prov in PROVIDERS else prov,
            "kind": PROVIDERS[prov].kind if prov in PROVIDERS else "cloud",
            "tests": a["tests"], "passed": a["passed"], "errors": a["errors"], "agents": len(a["agents"]),
            "pass_rate": round(100 * a["passed"] / a["tests"], 1) if a["tests"] else None,
            "avg_score": round(100 * a["score"] / a["tests"], 1) if a["tests"] else None,
            "latency_s": round(a["lat"] / a["tests"] / 1000, 1) if a["tests"] else None,
            "tokens": round(a["tok"] / a["tests"]) if a["tests"] else None,
            "source": "comparison run" if prov not in ("groq", "ollama") else ("latest per-agent runs" if prov == "groq" else "Requirement Analysis only"),
        })
    out.sort(key=lambda r: (order.index(r["provider"]) if r["provider"] in order else 99, r["label"]))
    started = [r["started_at"] for r in runs if r["eval_run_id"] in main_ids]
    return {"rows": out, "main_runs": len(main_ids), "main_started": min(started) if started else None}


def providers_block() -> list[dict]:
    out = []
    for p in provider_status(live=True):
        cat = catalogue(p["provider"]) if p["available"] else []
        out.append({"key": p["provider"], "name": p["name"], "kind": p["kind"], "available": p["available"], "default": p["default_model"],
                    "chat_models": sum(1 for m in cat if m["chat"]) or len(p["models"]), "all_models": len(cat) or len(p["models"]), "description": p["description"]})
    return out


def counts_block() -> dict:
    docs = all_spec_documents()
    one = lambda sql: (db.query_one(sql) or {}).get("n", 0)  # noqa: E731
    tests = sum(len(json.loads(p.read_text(encoding="utf-8"))) for p in config.EVAL_DATASET_DIR.glob("*.json"))
    return {
        "spec_documents": len(docs), "specs_approved": sum(1 for d in docs if d.status == "approved"),
        "spec_versions": one("SELECT COUNT(*) AS n FROM spec_versions"),
        "dataset_tests": tests, "datasets": len(list(config.EVAL_DATASET_DIR.glob("*.json"))),
        "eval_runs": one("SELECT COUNT(*) AS n FROM evaluation_runs WHERE status='completed'"),
        "results": one("SELECT COUNT(*) AS n FROM evaluation_results"),
        "executions": one("SELECT COUNT(*) AS n FROM agent_executions"),
        "workflow_runs": one("SELECT COUNT(*) AS n FROM workflow_runs"),
        "unit_tests": unit_test_count(),
    }


def assertions_block() -> dict:
    """Count the assertion types each agent config applies to its dataset (defaultTest asserts apply to every test)."""
    types: dict[str, int] = {}
    for cfg in sorted(config.EVAL_AGENT_CONFIG_DIR.glob("*.yaml")):
        if cfg.name.startswith("."):  # per-run copies written by config_builder
            continue
        doc = yaml.safe_load(cfg.read_text(encoding="utf-8"))
        tests = json.loads((cfg.parent / doc["tests"].removeprefix("file://")).read_text(encoding="utf-8"))
        for a in (doc.get("defaultTest") or {}).get("assert", []):
            types[a["type"]] = types.get(a["type"], 0) + len(tests)
        for t in tests:
            for a in t.get("assert", []):
                types[a["type"]] = types.get(a["type"], 0) + 1
    total = sum(types.values())
    rubric = sum(n for t, n in types.items() if t in ("llm-rubric", "model-graded-closedqa", "g-eval", "factuality"))
    return {"types": types, "total": total, "rubric": rubric, "deterministic": total - rubric}


results_block_cache: dict = {}

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    results_block_cache.update(results_block())
    payload = {
        "built": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "agents": agents_block(),
        "results": results_block_cache,
        "comparison": comparison_block(),
        "providers": providers_block(),
        "counts": counts_block(),
        "assertions": assertions_block(),
        "screenshots": [{"src": f"docs/images/{f}", "title": t, "caption": c} for f, t, c in SCREENSHOTS if (IMAGES / f).exists()],
    }
    blob = json.dumps(payload, ensure_ascii=False, default=list).replace("</", "<\\/")
    html = TEMPLATE.read_text(encoding="utf-8").replace("/*__DATA__*/{}", blob)
    OUTPUT.write_text(html, encoding="utf-8")
    print(f"wrote {OUTPUT.relative_to(ROOT)}: {len(payload['agents'])} agents, {len(payload['comparison']['rows'])} provider rows, "
          f"{len(payload['screenshots'])} screenshots, {payload['counts']['unit_tests']} unit tests")
