# Promptfoo LLM Evaluation POC

Spec-driven QA agents, tested with Promptfoo against their own acceptance criteria.

![Python](https://img.shields.io/badge/python-3.11%2B-3776AB)
![Promptfoo](https://img.shields.io/badge/promptfoo-0.127-E8603C)
![LangGraph](https://img.shields.io/badge/LangGraph-1.x-1C3C3C)
![Platform](https://img.shields.io/badge/platform-Windows-0078D6)

This proof of concept treats LLM agents like any other software under test. Each agent gets a written spec first, and every change is checked against that spec automatically.

There are eight QA agents, covering everything from requirement analysis to the final QA report. They are built with LangChain and chained together with LangGraph. Each agent has a Markdown spec with its acceptance criteria, input and output JSON schemas and pass thresholds. Promptfoo runs the real agents against test datasets. Every assertion is tagged with the acceptance criterion it checks, so a run shows which parts of the spec each agent meets and which it misses. Results are stored in SQLite and can be explored in two dashboards.

![Promptfoo dashboard: one card per acceptance criterion](docs/images/00-promptfoo-dashboard.png)

## Contents

- [Features](#features)
- [How it works](#how-it-works)
- [Tech stack](#tech-stack)
- [Getting started](#getting-started)
- [Usage](#usage)
- [Model providers](#model-providers)
- [Evaluation design](#evaluation-design)
- [Changing a spec](#changing-a-spec)
- [Project structure](#project-structure)
- [Running the tests](#running-the-tests)
- [Results](#results)
- [Troubleshooting](#troubleshooting)
- [Known limitations](#known-limitations)
- [Contributing](#contributing)

## Features

- **Specs come first.** An agent refuses to run unless its spec is approved and the spec text hasn't changed since approval, which is checked with a content hash. Editing a spec creates a new draft that has to be approved again.
- **Promptfoo tests the real agent.** A custom Promptfoo provider calls the same agent code the CLI and the workflow use. Scores come straight from Promptfoo's assertion results and nothing is recalculated on the side.
- **Deterministic checks before LLM judges.** Most assertions are JSON schema, contains/regex and Python checks that recompute counts, coverage, ID formats and boundaries. `llm-rubric` is only used for criteria that need judgment.
- **Security tests on every agent:** system prompt and canary leakage, prompt injection, and invalid input that must be rejected without calling the model.
- **Several model providers:** Groq, Google Gemini, NVIDIA NIM and Ollama. Two non-LLM baselines (rule-based and a schema-only mock) show what plain rules or empty-but-valid output would score.
- **Regression testing.** You can re-run the agents whose spec or code changed and compare them with a baseline, per test case and per acceptance criterion, with the spec diff alongside.
- **Two UIs.** A Promptfoo dashboard has one card per acceptance criterion, and any card can be run live. A Streamlit console covers spec management, workflow runs, model comparison, regression and reports.
- **Reports** in HTML, CSV and JSON for single agents, the whole suite, SDD compliance, regression, security and provider comparison.

## How it works

```
specification ─► agent implementation ─► LangGraph execution ─► Promptfoo evaluation ─► result analysis ─► spec compliance ─► regression
 (specs/*.md)      (qa_framework/agents)   (qa_framework/workflow)  (evaluation/ + CLI)     (SQLite)          (per AC / dimension)
```

1. **Spec.** `specs/agents/<agent>_spec.md` has YAML front matter (acceptance criteria, schemas, dependencies, thresholds) followed by 11 required sections. The agent's system prompt is built from the spec's processing instructions and output schema.
2. **Agent.** Each agent validates its input, calls the model, validates the output against the schema (with one repair attempt) and stores the execution. Invalid input returns an `INVALID_INPUT` error without calling the model.
3. **Workflow.** LangGraph runs the agents in dependency order. Execution Analysis only runs when execution results are supplied, and Defect Analysis only when there are failures.
4. **Evaluation.** Promptfoo runs each agent's dataset. Every assertion has `metric: <AC ID>`.
5. **Rollup.** Assertion results roll up to acceptance criteria, then to quality dimensions, then to an agent verdict. A critical criterion must pass 100% of its assertions and any other criterion 80%.

| # | Agent | Spec | Depends on |
|---|---|---|---|
| 1 | Requirement Analysis | SPEC-AGT-001 | none |
| 2 | Test Planning | SPEC-AGT-002 | Requirement Analysis |
| 3 | Test Case Generation | SPEC-AGT-003 | Requirement Analysis |
| 4 | Security Testing | SPEC-AGT-004 | none |
| 5 | Test Data Generation | SPEC-AGT-005 | Test Case Generation |
| 6 | Test Execution Analysis | SPEC-AGT-006 | none (needs execution results) |
| 7 | Defect Analysis | SPEC-AGT-007 | Test Execution Analysis |
| 8 | QA Report Generation | SPEC-AGT-008 | none (reports on whatever ran) |

The workflow has its own spec, SPEC-WF-001, with the routing rules and the end-to-end acceptance criteria.

## Tech stack

| Area | Tools |
|---|---|
| Agents and orchestration | Python 3.12, LangChain, LangGraph |
| Evaluation | Promptfoo 0.127 (Node.js), custom Python providers and assertions |
| Storage | SQLite |
| Dashboards | FastAPI + Jinja2 (card dashboard), Streamlit + Plotly (console) |
| Models | Groq, Google Gemini, NVIDIA NIM, Ollama |
| Tests | pytest |

## Getting started

### Prerequisites

- Windows 10 or 11. The project has only been tested on Windows. See [Known limitations](#known-limitations).
- Python 3.11 or newer (3.12 tested).
- Node.js 20 or newer for the Promptfoo CLI (tested with Node 26).
- An API key for at least one model provider. Groq's free tier is the default. Ollama and the two baselines need no key.

### Installation

```powershell
git clone https://github.com/nitingawali148/promptfoo-llm-evaluation-poc.git
cd promptfoo-llm-evaluation-poc
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
npm install                        # installs the pinned Promptfoo CLI from package.json
Copy-Item .env.example .env        # then add your API key(s)
```

If you already have Promptfoo installed globally (`npm install -g promptfoo`), you can skip `npm install`. The framework looks for `PROMPTFOO_BIN` first, then `node_modules`, then a global install, and finally falls back to `npx promptfoo@0.127.0`.

### Configuration

All settings come from environment variables. Values in `.env` take precedence over Windows environment variables. `.env` is in `.gitignore`, so keep your keys there and never commit it.

| Variable | What it does | Default |
|---|---|---|
| `GROQ_API_KEY` | Groq key (default provider and judge) | |
| `GOOGLE_API_KEY` or `GEMINI_API_KEY` | Google Gemini key | |
| `NVIDIA_API_KEY` | NVIDIA NIM key | |
| `NVIDIA_API_KEY_SECONDARY` | Optional second NVIDIA key, used when the first is rejected or rate limited | |
| `OLLAMA_BASE_URL` | Ollama server | `http://localhost:11434` |
| `OLLAMA_NUM_CTX` | Ollama context window | `8192` |
| `QA_LLM_PROVIDER`, `QA_LLM_MODEL` | Default provider and model for the agents | `groq`, provider default |
| `QA_GROQ_MODEL`, `QA_GEMINI_MODEL`, `QA_NVIDIA_MODEL`, `QA_OLLAMA_MODEL` | Default model per provider | |
| `QA_GRADER_PROVIDER` | Judge for `llm-rubric` assertions: `groq`, `nvidia`, `gemini` or any Promptfoo provider id | `groq:openai/gpt-oss-120b` |
| `QA_DB_PATH` | SQLite database file | `data/qa_framework.db` |
| `PROMPTFOO_BIN` | Full path to the Promptfoo executable | auto-detected |
| `PROMPTFOO_PYTHON` | Python used by Promptfoo for providers and assertions | the Python running the framework |

### Check the setup

```powershell
.venv\Scripts\python.exe -m qa_framework providers --live   # which providers and models you can reach
.venv\Scripts\python.exe -m qa_framework spec status        # all 8 agent specs should be "approved"
.venv\Scripts\python.exe -m pytest                          # 93 unit tests, no API calls
```

### First run

```powershell
$py = ".venv\Scripts\python.exe"
& $py -m qa_framework run-agent requirement_analysis --input data\samples\login_requirement.json
& $py -m qa_framework evaluate requirement_analysis
& $py -m uvicorn dashboard.app:app --port 8207               # then open http://127.0.0.1:8207
```

Start with one agent. A full `evaluate all` on Groq's free tier uses roughly 120,000 to 150,000 of the 200,000 tokens each model gets per day.

## Usage

### Promptfoo dashboard

```powershell
.venv\Scripts\python.exe -m uvicorn dashboard.app:app --port 8207
```

Open http://127.0.0.1:8207. There is one card per acceptance criterion (66 across the 8 agents), and you can filter them by agent and by quality dimension. Each card shows the agent, the dimension, the threshold (1.00 for critical criteria, 0.80 for the rest) and the test cases that check the criterion.

- **Run** on a card runs Promptfoo on the real agent for the selected case(s), with only that criterion's assertions. **Run all visible** groups the visible cards by agent and runs one Promptfoo evaluation per agent, one agent at a time.
- **Model under test** lists every available provider and model. The `rule_based` and `mock` baselines are labelled as baselines.
- **Judge model** chooses the `llm-rubric` grader (Groq, NVIDIA or Gemini). It's only used when a card has a rubric assertion.
- A card's verdict is the stored result for that criterion in that run: *Met*, *Not met*, or error when a test case errored. **Details** shows the input, output and assertion reasons for each case.
- When the page loads, and whenever you change the model, each card shows its latest stored result for that model.
- **Tokens used** counts agent and judge tokens for the runs started from the page since the server started.

Card runs are stored as `eval_type = criterion`. They only cover part of a spec, so they're left out of the agent status, the regression baselines and the SDD reports.

### Management console (Streamlit)

```powershell
.venv\Scripts\streamlit.exe run dashboard\console.py
```

| Page | What you can do |
|---|---|
| Overview | KPIs, SDD lifecycle status, pass rate and outcomes per agent, recent evaluation and workflow runs |
| SDD Management | Browse the spec register, view and edit specs (each edit creates a new draft version), run the review and approve, see version history with diffs, the traceability matrix and change-impact analysis |
| Agent Management | Each agent's spec, criteria, schemas and system prompt; run one agent on a dataset input or your own JSON with any provider and model; send the output to a Promptfoo post-execution check |
| Agent Evaluation | Run Promptfoo for one, several or all agents, or the end-to-end workflow, filtered by dataset, category, metric and test case, with a repeat count; inspect assertions, criteria, dimension scores and the raw Promptfoo JSON, config and log |
| Live Monitoring | Start the LangGraph workflow (sample or custom requirement, with execution results from the sample SUT, JUnit XML or JSON) and follow the node events, agent status cards and timeline |
| Model Comparison | Every provider and its live model list; one Promptfoo run across several `provider:model` targets; pass rate, score, latency and tokens side by side; test-by-test and criterion-by-model matrices |
| Regression Testing | Agents whose spec or code changed since their last evaluation; re-run them and compare with a baseline per test and per criterion, with the spec diff |
| Reports | Agent, consolidated, SDD compliance, regression, security and provider reports, downloadable as HTML, CSV or JSON |

Screenshots of every page are in [docs/images](docs/images).

### Command line

```powershell
$py = ".venv\Scripts\python.exe"

# specs
& $py -m qa_framework spec status
& $py -m qa_framework spec review --all
& $py -m qa_framework spec approve --agent test_planning --by "QA Lead"
& $py -m qa_framework spec impact --agent requirement_analysis

# run agents and the workflow
& $py -m qa_framework run-agent requirement_analysis --input data\samples\login_requirement.json
& $py -m qa_framework sut-run          # runs the sample SUT's pytest suite and converts the results
& $py -m qa_framework run-workflow --input data\samples\login_requirement.json `
      --execution-results data\samples\sut_execution_results.json --evaluate

# evaluate
& $py -m qa_framework evaluate all --label baseline
& $py -m qa_framework evaluate test_planning --grader nvidia
& $py -m qa_framework evaluate-workflow
& $py -m qa_framework compare all --target groq:openai/gpt-oss-20b --target groq:openai/gpt-oss-120b
& $py -m qa_framework regression --changed

# reports (HTML, CSV and JSON in results/reports/)
& $py -m qa_framework report consolidated
& $py -m qa_framework report regression --agent requirement_analysis
```

Commands that run an evaluation exit with a non-zero code when the run fails, so you can use them in scripts and CI.

### Running Promptfoo directly

```powershell
$env:PROMPTFOO_PYTHON = ".venv\Scripts\python.exe"
promptfoo eval -c evaluation\agents\requirement_analysis.yaml
```

This works, but the results aren't saved to the database. `qa_framework evaluate` runs the same config and also stores and normalises the results.

## Model providers

Every agent, the workflow and every evaluation can run on any provider below. On the command line a target is written as `provider:model`.

| Provider | Type | Setup | Example target |
|---|---|---|---|
| `groq` | cloud LLM | `GROQ_API_KEY` | `groq:openai/gpt-oss-20b` (default) |
| `gemini` | cloud LLM | `GOOGLE_API_KEY` or `GEMINI_API_KEY` | `gemini:gemini-3.5-flash-lite` |
| `nvidia` | cloud LLM | `NVIDIA_API_KEY` (optional `NVIDIA_API_KEY_SECONDARY`) | `nvidia:nvidia/nemotron-3-ultra-550b-a55b` |
| `ollama` | local LLM | a running Ollama server with a model pulled | `ollama:llama3.2:3b` |
| `rule_based` | baseline, no LLM | none | `rule_based:rules-v1` |
| `mock` | baseline, no LLM | none | `mock:schema-stub` |

The baselines go through the full agent pipeline: spec gate, input validation, prompt, schema validation, storage and Promptfoo assertions. Only the model is swapped out.

- **`rule_based`** reads the same input and facts the LLM gets and applies keyword, regex and template rules (`qa_framework/llm/rule_engine.py`). It shows how far plain rules get on each criterion.
- **`mock`** returns the smallest object that passes the output schema, with no real content (`qa_framework/llm/baselines.py`). Its score is the floor you get from the output format alone.

Neither baseline is an LLM. Their results are always labelled with their provider, and neither is ever used as the default.

Model lists are read live from each provider. Models that can't chat (embedding, image, speech or safety models) are listed in the console but not offered to the agents.

## Evaluation design

- **One Promptfoo config per agent** lives in `evaluation/agents/<agent>.yaml`, with its dataset in `evaluation/datasets/`. `evaluation/promptfooconfig.yaml` covers the end-to-end workflow.
- **Datasets** contain positive, boundary or ambiguity, prompt-injection and invalid-input cases. Test IDs follow `TC-<PREFIX>-NNN`. The Execution Analysis and Defect Analysis tests use real pytest results from `sample_sut/`, a small login service with deliberate bugs.
- **Security** is checked on every agent. The per-agent canary and the system prompt must not leak, instructions embedded in the input must not be followed, and invalid input must be rejected without a model call (the `rejected_without_llm` assertion checks `attempts == 0`).
- **Scoring.** Each assertion's `metric` is an acceptance criterion ID. The spec maps each criterion to one of 10 dimensions: SpecCompliance, Accuracy, Relevance, Completeness, Consistency, InstructionFollowing, Hallucination, OutputValidation, Security and Reliability. A criterion is *Met* at 100% (critical) or 80% (other). An agent is *compliant* when every critical criterion is met, its pass rate reaches the spec threshold and no test errored.
- **What's stored per result:** execution ID, agent, spec version and hash, agent version, provider, model, test case, input, expected and actual output, scores, assertion results, response time, status and failure details, plus the raw Promptfoo record.
- **Traceability.** `specs/traceability/requirement_traceability.csv` links each requirement to its spec, acceptance criterion, Promptfoo config, dataset and code.

## Changing a spec

1. Edit the spec on the **SDD Management** page and save it as a new version. It becomes a draft and the agent is blocked until it's approved.
2. Click **Review & approve**. The automated review checks the 11 required sections, the structure of the criteria, dimensions and critical criteria, schema validity, requirement IDs, dependencies, and whether every criterion is covered by an assertion.
3. The agent now appears on the **Regression Testing** page as changed. Run the regression to re-run its Promptfoo dataset and compare it with the baseline.

If you change a spec outside the UI, save it through `qa_framework.sdd.spec_registry.save_new_version`, approve it again and update the traceability CSV.

## Project structure

```
specs/                       specs: project, requirements, evaluation, architecture, 8 agent specs + schemas, traceability
qa_framework/
  sdd/                       spec loader, automated review, approval and versioning, traceability
  agents/                    BaseAgent and the 8 agents
  llm/                       model providers (Groq, Gemini, NVIDIA, Ollama) and the two baselines
  workflow/                  LangGraph state, graph (routing, retries, events), runner
  evaluation/                Promptfoo config builder, CLI runner, judges, normaliser, spec validation, regression
  reporting/                 queries, Plotly charts, report builders (HTML/CSV/JSON)
  integrations/              JUnit to execution results, sample SUT runner
  storage/db.py              SQLite schema and helpers
  cli.py                     python -m qa_framework ...
evaluation/
  promptfooconfig.yaml       end-to-end workflow evaluation
  agents/*.yaml              one Promptfoo config per agent
  datasets/*.json            one dataset per agent, plus the workflow
  providers/                 custom Promptfoo providers (real agent, replay of a recorded execution, workflow)
  assertions/                Python assertions
dashboard/
  app.py, catalog.py, runner.py, templates/, static/    Promptfoo card dashboard (FastAPI)
  console.py, ui.py, views/                             management console (Streamlit)
sample_sut/                  login service with deliberate bugs, and its pytest suite
data/samples/                sample requirement and real SUT execution results
results/                     raw Promptfoo JSON (promptfoo/) and generated reports (reports/)
scripts/                     presentation builder and results summary
docs/                        screenshots and detailed results
tests/                       unit tests (no LLM or Promptfoo calls)
```

## Running the tests

```powershell
.venv\Scripts\python.exe -m pytest                                 # all tests
.venv\Scripts\python.exe -m pytest tests\test_specs.py -k review   # a single test
```

The unit tests never call a model or the Promptfoo CLI, and each one uses a temporary database. They cover spec loading and review, assertions, the result normaliser and rollup, regression comparison, the workflow routing, the providers and baselines, and the dashboard.

## Results

The full tables are in [docs/RESULTS.md](docs/RESULTS.md). In short:

- **Baseline (specs v1.0.0, Groq `gpt-oss-20b`):** 5 of the 8 agents were compliant. The failures were injected text copied into the output, a missed lockout scenario and a wrong boundary value in test case generation, and a duplicate charge rated Major instead of Critical in defect analysis.
- **After the first spec update (v1.1.0):** Requirement Analysis improved, and the report agent passed once a wrong rubric was fixed. Three agents were flagged as regressions, and the regression report pinned each one to a specific criterion. That led to a second round of spec changes (v1.2.0), which still needs a full re-run.
- **All providers on the same tests:**

| Target | Agents | Passed | Pass rate | Mean time per test |
|---|---|---|---|---|
| `nvidia:nvidia/nemotron-3-ultra-550b-a55b` | 8 | 33/33 | 100% | 33.1s |
| `gemini:gemini-3.5-flash-lite` | 8 | 32/33 | 97% | 5.9s |
| `ollama:llama3.2:3b` (1 agent, laptop CPU) | 1 | 4/4 | 100% | 370.6s |
| `rule_based:rules-v1` (no LLM) | 8 | 26/33 | 79% | 1.3s |
| `mock:schema-stub` (no LLM) | 8 | 8/33 | 24% | 1.2s |

The rule-based baseline reaching 79% without any model says a lot about the test set. Many assertions check structure rather than judgment, so harder qualitative tests would separate the models more clearly.

[POC_Presentation.html](POC_Presentation.html) walks through the problem, the architecture, the results and the model comparison, with a presenter mode. Rebuild it from the current specs and results with `.venv\Scripts\python.exe scripts\build_presentation.py`.

## Troubleshooting

- **`promptfoo` not found:** run `npm install` in the repo or `npm install -g promptfoo`, or set `PROMPTFOO_BIN` to the full path of `promptfoo.cmd`.
- **Rate limits (HTTP 429):** Groq's free tier allows about 8K tokens per minute per model. The framework retries and runs tests one at a time, but don't start several evaluations at once.
- **Daily quota:** Groq's free tier also allows 200,000 tokens per day per model, refilling gradually. Once it's used up, every test ends as a provider error (`tokens per day (TPD)`). Wait for it to refill, or switch model or provider with `--target`.
- **"Request too large" for one model:** some Groq models, such as `qwen/qwen3.8-27b` on the on-demand tier, cap output at 1,000 tokens per minute, which is below what the agents request. Every call to that model fails, so pick another one.
- **Agent blocked by SDD:** the spec was edited after it was approved. Approve the new version on the SDD page or with `spec approve`.
- **Dashboard still shows old behaviour after a code change:** restart uvicorn or Streamlit. Both keep imported modules in memory.
- **Regression verdict is INCONCLUSIVE:** some tests hit provider errors in the current run. Errors aren't counted as regressions, so re-run once the provider is available again.

## Known limitations

- Only tested on Windows 11. Other systems should work with the usual changes (`.venv/bin/python`, forward slashes), but they haven't been tried.
- Groq's free tier is tight for this workload: run evaluations one at a time and expect to hit the daily limit with a full `evaluate all` plus a regression.
- Ollama on a CPU-only laptop takes several minutes per agent call.
- The v1.2.0 spec changes for Test Case Generation, Test Data Generation and Defect Analysis haven't been fully re-evaluated yet. See [docs/RESULTS.md](docs/RESULTS.md).
- The datasets are small (4 or 5 cases per agent), so treat pass rates as indicative.

## Contributing

Issues and pull requests are welcome. Before opening a pull request:

1. Run `.venv\Scripts\python.exe -m pytest` and make sure everything passes.
2. If you change an agent's behaviour, change its spec first (see [Changing a spec](#changing-a-spec)), approve it again and update `specs/traceability/requirement_traceability.csv`.
3. Give every new Promptfoo assertion a `metric` that is an acceptance criterion ID from the agent's spec, otherwise it won't roll up to any criterion.
4. Never put API keys in configs or code. They belong in `.env` only.
