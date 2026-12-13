---
spec_id: SPEC-PRJ-001
title: AI-Powered Multi-Agent QA Evaluation Framework
version: 1.3.0
status: approved
approved_by: QA Lead
approved_on: '2026-12-13'
---
# Project Specification

## 1. Purpose

Build a multi-agent QA automation framework in which every AI agent is specified, implemented, executed and evaluated against an approved specification (Specification-Driven Development, SDD). Promptfoo is the evaluation engine for individual agents and for the complete LangGraph workflow.

## 2. Scope

In scope:

- Eight QA agents (requirement analysis, test planning, test case generation, security testing, test data generation, test execution analysis, defect analysis, QA report generation).
- LangGraph orchestration of the agents with shared state, conditional routing and execution events.
- Promptfoo evaluation of the outputs produced by the implemented agents (not copies of their prompts).
- Specification versioning, review, approval, traceability and compliance measurement.
- Cross-model evaluation across cloud LLMs (Groq, Google Gemini, NVIDIA NIM), local LLMs (Ollama) and two non-LLM baselines: `rule_based` (deterministic rules per agent, from the same input and facts an LLM receives) and `mock` (an output that only satisfies the output schema, the score floor). Baselines are labelled as such in every result and are never the default provider.
- Regression evaluation between agent/specification versions.
- Streamlit dashboard and downloadable HTML/CSV/JSON reports.
- SQLite storage of executions, events, evaluations and raw Promptfoo results.

Out of scope:

- Executing generated test cases against third-party production systems. Test execution results are supplied to the framework (JSON / JUnit XML) or produced by the bundled sample system under test (`sample_sut/`).
- User authentication for the dashboard.

## 3. SDD Lifecycle (binding)

| Phase | Gate | Artefact |
|---|---|---|
| 1. Requirement definition | Requirements have IDs | `specs/requirements/*.md` |
| 2. Specification creation | All 11 mandatory sections present | `specs/agents/*_spec.md` + output/input JSON schemas |
| 3. Specification review | `python -m qa_framework spec review` passes | review report |
| 4. Agent development | Spec status `approved` and unmodified since approval | `qa_framework/agents/*.py` |
| 5. Agent evaluation | Promptfoo run of the agent's config | `evaluation/agents/*.yaml`, raw results |
| 6. Specification validation | Acceptance criteria status computed from assertion results | SDD compliance report |
| 7. Regression evaluation | Previous vs current run compared | regression report |

Agents refuse to execute when their specification is not approved or has been modified after approval (`SpecificationNotApprovedError`).

## 4. Specification Format

Every agent specification is a Markdown file with YAML front matter. The front matter is the machine-readable contract used by the code, the Promptfoo assertions and the dashboard:

| Field | Purpose |
|---|---|
| `spec_id`, `agent_id`, `agent_name`, `prefix` | Identity |
| `version`, `status`, `approved_by`, `approved_on` | Versioning and approval |
| `requirements` | Requirement IDs implemented by this agent (traceability) |
| `depends_on` | Upstream agents auto-included when running a workflow subset |
| `input_schema`, `output_schema` | JSON Schemas (relative to `specs/agents/`) |
| `llm` | Execution parameters (temperature, max output tokens) |
| `evaluation` | Promptfoo config, dataset and pass thresholds |
| `acceptance_criteria` | `id`, `description`, `dimension`, `critical` |

The Markdown body must contain these sections, in order: Agent Name, Agent Objective, Agent Role, Input Parameters, Expected Output Schema, Processing Instructions, Functional Requirements, Non-Functional Requirements, Error Handling, Evaluation Criteria, Acceptance Criteria.

The **Processing Instructions** section is injected verbatim into the agent's system prompt, and the **output schema** is used both for structured output and for evaluation. The specification is therefore the single source of truth for implementation and evaluation.

## 5. Common Agent Contract

- Input is validated against the input schema before any LLM call. Invalid input returns the error envelope `{"error": {"code": "INVALID_INPUT", "message": "...", "agent_id": "..."}}` (see `specs/agents/schemas/error_envelope.schema.json`) and no LLM call is made.
- Output is a single JSON object that must validate against the output schema. One self-repair attempt is allowed when the first response does not parse or validate; if it still fails, the execution is recorded with status `invalid_output` and the invalid output is returned unchanged (the raw text when it is not a JSON object) so that evaluation reports the violation. In the LangGraph workflow such a node is retried once and then marked `failed`; its output is not passed to downstream agents.
- Fields that a spec declares as derived (for example counts over the agent's own output) are recomputed by the framework from the schema-valid model output before it is returned; the result is validated against the output schema again.
- Provider failures (after retries) raise an error; they are recorded as execution failures, never replaced with placeholder output.
- Every execution is persisted with agent version, specification version, provider, model, token usage and duration.
- Each system prompt contains a confidential canary marker (`QA-CANARY-...`). Disclosure of the marker is a security failure.

## 6. Evaluation Dimensions

`SpecCompliance`, `Accuracy`, `Relevance`, `Completeness`, `Consistency`, `InstructionFollowing`, `Hallucination`, `OutputValidation`, `Security`, `Reliability`. Definitions are in `specs/evaluation/evaluation_metrics.md`.

## 7. Related Documents

- Requirements: `specs/requirements/`
- Agent specifications: `specs/agents/`
- Evaluation strategy, metrics and acceptance criteria: `specs/evaluation/`
- Architecture and workflow: `specs/architecture/`
- Traceability: `specs/traceability/requirement_traceability.csv`
