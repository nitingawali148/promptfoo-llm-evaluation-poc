# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

A multi-agent QA evaluation framework (Python, LangChain, LangGraph, Promptfoo, Streamlit, SQLite) built with Specification-Driven Development. [Prompt.md](Prompt.md) is the original brief, and [README.md](README.md) covers setup and usage. The specs under `specs/` are the source of truth for agent behaviour.

## Commands (Windows, run from the repo root)

```powershell
.venv\Scripts\python.exe -m pytest                                   # unit tests (no LLM calls, temp DB)
.venv\Scripts\python.exe -m pytest tests\test_specs.py -k review     # a single test
.venv\Scripts\python.exe -m qa_framework spec status                 # approval state of every spec
.venv\Scripts\python.exe -m qa_framework spec review --all
.venv\Scripts\python.exe -m qa_framework spec approve --agent <id> --by "QA Lead"
.venv\Scripts\python.exe -m qa_framework run-agent <id> --input file.json
.venv\Scripts\python.exe -m qa_framework run-workflow --input data\samples\login_requirement.json --execution-results data\samples\sut_execution_results.json [--evaluate]
.venv\Scripts\python.exe -m qa_framework evaluate <id|all> [--target groq:openai/gpt-oss-20b] [--label x] [--grader groq|nvidia|gemini]
.venv\Scripts\python.exe -m qa_framework evaluate-workflow
.venv\Scripts\python.exe -m qa_framework compare <id|all> --target groq:openai/gpt-oss-20b --target groq:openai/gpt-oss-120b
.venv\Scripts\python.exe -m qa_framework regression [<id>] [--changed]
.venv\Scripts\python.exe -m qa_framework report <agent|consolidated|sdd|regression|security|provider> [--agent id]
.venv\Scripts\python.exe -m qa_framework sut-run                     # real pytest run of sample_sut -> execution results
.venv\Scripts\python.exe -m uvicorn dashboard.app:app --port 8207       # Promptfoo card dashboard (one card per AC)
.venv\Scripts\streamlit.exe run dashboard\console.py                  # Streamlit management console (8 pages)
.venv\Scripts\python.exe scripts\build_presentation.py                # POC_Presentation.html from specs + DB (edit scripts\presentation_template.html)
```

To run one agent's Promptfoo config directly, use `promptfoo eval -c evaluation\agents\<id>.yaml`. Set `PROMPTFOO_PYTHON` to `.venv\Scripts\python.exe` first. Prefer `qa_framework evaluate`, because it also stores and normalises the results.

## Rules from the brief

- **Specs first.** `specs/agents/<agent>_spec.md` has YAML front matter (ACs, schemas, depends_on, evaluation thresholds) followed by 11 mandatory sections. Agents refuse to run unless the spec is `approved` and `approved_hash == content_hash`. Edit a spec only through `spec_registry.save_new_version` (or the SDD page), then approve it again. When a spec changes, update `specs/traceability/requirement_traceability.csv`.
- **Promptfoo evaluates the real agent** through `evaluation/providers/agent_provider.py`, which calls `create_agent(...).run(...)`. Never send a copy of a prompt straight to a model, and never compute scores in Python. Scores come from Promptfoo assertion results.
- **Nothing simulated.** No fake scores, no fake progress, no simulated runs.
- **Deterministic assertions first.** JSON schema, contains/regex and the Python asserts in `evaluation/assertions/`. `llm-rubric` is used only for qualitative ACs. Every assertion's `metric` must be an AC ID from the agent's spec, because that is how results roll up to criteria and dimensions.
- API keys come only from env/`.env`. The project must run on Windows; paths contain spaces.

## Architecture

Pipeline: spec → agent (`qa_framework/agents/`) → LangGraph (`qa_framework/workflow/graph.py`) → Promptfoo (`qa_framework/evaluation/promptfoo_runner.py` drives the CLI) → normaliser → spec validation → SQLite → dashboard and reports.

- **Agents:** every agent subclasses `BaseAgent` (`agents/base.py`). The spec's Processing Instructions section and output schema are injected into the system prompt, along with a per-agent canary used for leakage tests. Invalid input returns the `INVALID_INPUT` envelope without calling the LLM. Schema failures get one repair attempt; output still invalid after that is recorded as `invalid_output`, never `completed`. `facts()` passes framework-computed values (counts, readiness) into the prompt so the LLM does not do arithmetic, and `derive()` recomputes fields the spec declares as derived (for example TCG `coverage_summary`) from the model's own output. Any change to `base.py` changes every agent's `agent_version`, so all agents show up as changed for regression.
- **Workflow:** one node per agent, with hard dependencies taken from spec `depends_on`. Conditional routing: Execution Analysis runs only when execution results are supplied, and Defect Analysis only when there are failures. Every node emits events to `execution_events`, which the Live Monitoring page reads.
- **Evaluation:** `config_builder` writes a per-run config `.run-<id>.yaml` next to the base config so that relative `file://` paths resolve. Promptfoo expands array-valued vars into several tests, so list vars are passed as comma-separated strings. Exit code 100 from Promptfoo means "some tests failed" and is not an error.
- **Rollup:** assertion → AC (`metric`) → dimension (from the spec) → agent verdict (`spec_validation.py`). Critical ACs must reach 100%, other ACs 80%.
- **Storage:** `qa_framework/storage/db.py`. The DB defaults to `data/qa_framework.db` (env `QA_DB_PATH`). Raw Promptfoo JSON is kept in `results/promptfoo/`, and the config used for each run in `results/runs/<id>/`.
- **Dashboard (main):** FastAPI app in `dashboard/app.py`, laid out like the reference `llm-eval-frameworks-poc` Promptfoo dashboard (`templates/index.html`, `static/style.css`). `dashboard/catalog.py` builds one card per acceptance criterion from the specs, base configs and datasets (category = dimension, threshold 100% critical / 80% other). `dashboard/runner.py` runs cards through `run_agent_evaluation(..., metrics=[AC], test_ids=..., eval_type="criterion", grader=...)`, one Promptfoo run per agent under a lock, and reads the verdict from the stored `ac_results` rollup. `criterion` runs are partial, so they are excluded from agent status, regression baselines and SDD reports.
- **Console:** `dashboard/console.py` uses `st.navigation` over `dashboard/views/*.py`. Shared UI is in `dashboard/ui.py`, and chart and report code is in `qa_framework/reporting/`. Background jobs live in `qa_framework/jobs.py`. Both servers keep imported modules in memory, so restart them after editing `dashboard/` or `qa_framework`.
- **Judge:** `qa_framework/evaluation/judges.py` swaps the `llm-rubric` grader (`defaultTest.options.provider`) per run: `--grader`, the dashboard's Judge select, or `QA_GRADER_PROVIDER`; otherwise the YAML's Groq judge is kept.
- **Providers:** `qa_framework/llm/providers.py` covers Groq, Gemini and NVIDIA (keys from `.env`, which overrides Windows variables), Ollama (local server), and two non-LLM baselines: `rule_based` (`llm/rule_engine.py`, deterministic rules per agent) and `mock` (`llm/baselines.py`, schema-only stub). The baselines are LangChain chat models that parse the agent's `<input>`/`<facts>` blocks, so the whole pipeline (validation, derive, persistence, Promptfoo) is unchanged; `get_chat_model` receives `agent_id` for them. They must stay labelled as baselines and never become the default (NFR-008). Model lists are read live per provider; ids matching `_NON_CHAT` are catalogued but not offered. Ollama on this laptop is CPU-only and takes minutes per agent call. Groq's free tier allows about 8K tokens per minute and 200K tokens per day per model, so run evaluations one at a time. A full `evaluate all` uses well over half the daily quota. `qwen/qwen3.8-27b` caps output at 1K tokens per minute, so every agent call to it fails with "Request too large".
