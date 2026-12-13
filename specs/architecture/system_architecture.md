---
spec_id: SPEC-ARCH-001
title: System Architecture
version: 1.1.0
status: approved
approved_by: QA Lead
approved_on: '2026-12-13'
---

# System Architecture

## 1. Flow

SDD → Specification → Agent Development → Agent Execution → Promptfoo Evaluation → Result Analysis → Specification Validation

```mermaid
flowchart LR
    subgraph SDD[specs/]
        S1[Agent specs<br/>front matter + 11 sections]
        S2[JSON schemas]
        S3[Traceability CSV]
    end
    subgraph Core[qa_framework/]
        A[Agents<br/>LangChain]
        W[Workflow<br/>LangGraph]
        L[Model providers<br/>Groq / Gemini / NVIDIA / Ollama<br/>+ rule-based and mock baselines]
        DB[(SQLite)]
        E[Evaluation<br/>config builder, runner,<br/>normaliser, spec validation,<br/>regression]
        R[Reports]
    end
    subgraph PF[evaluation/]
        C[Promptfoo configs]
        D[Datasets]
        P[Custom providers]
        AS[Python assertions]
    end
    UI[Streamlit dashboard]

    S1 --> A
    S2 --> A
    S2 --> AS
    A --> L
    W --> A
    A --> DB
    W --> DB
    E -->|promptfoo eval| C
    C --> P
    P --> A
    P --> W
    C --> D
    C --> AS
    E --> DB
    R --> DB
    UI --> W
    UI --> E
    UI --> R
    UI --> DB
```

## 2. Components

| Component | Location | Responsibility |
|---|---|---|
| Spec loader / review / registry | `qa_framework/sdd/` | Parse specs, check completeness, version history, approval, impact analysis, traceability |
| LLM providers | `qa_framework/llm/` | Build LangChain chat models for Groq, Gemini, NVIDIA (keys from environment) and Ollama (local server), plus the rule-based and mock baselines; read each provider's live model catalogue |
| Agents | `qa_framework/agents/` | `BaseAgent` (spec gate, input validation, prompt from spec, JSON structured output, self-repair, persistence) and eight agent subclasses |
| Workflow | `qa_framework/workflow/` | LangGraph `StateGraph`, routing, dependency resolution, event emission, optional post-execution evaluation |
| Storage | `qa_framework/storage/` | SQLite schema and repository functions |
| Evaluation | `qa_framework/evaluation/` | Promptfoo config builder, CLI runner, result normaliser, specification validation, regression comparison |
| Reporting | `qa_framework/reporting/` | Six report types in HTML, CSV and JSON |
| Promptfoo assets | `evaluation/` | Configs, datasets, custom providers, Python assertions |
| Dashboard | `dashboard/` | Eight Streamlit pages with Plotly charts |
| Sample system under test | `sample_sut/` | Small login/checkout service with a pytest suite whose real results feed the execution analysis agent |

## 3. Data stores

SQLite database `data/qa_framework.db`:

| Table | Content |
|---|---|
| `spec_versions` | Every specification version: content, hash, status, approver |
| `workflow_runs` | Workflow run header: input, selection, provider, status, timings |
| `agent_executions` | Each agent execution: input, output, status, versions, provider, model, tokens, duration |
| `execution_events` | LangGraph node events (started, completed, failed, retry, skipped, evaluation) |
| `evaluation_runs` | Each Promptfoo run: type, agent, versions, provider(s), counts, raw result path |
| `evaluation_results` | Normalised per-test results with scores, assertion results and raw Promptfoo record |
| `ac_results` | Per-run acceptance criterion status (specification validation) |

Raw Promptfoo outputs are also written to `results/promptfoo/<eval_run_id>.json`.
