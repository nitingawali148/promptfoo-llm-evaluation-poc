---
spec_id: SPEC-EVAL-AC
title: Acceptance Criteria
version: 1.0.0
status: approved
approved_by: QA Lead
approved_on: 2026-12-12
---

# Acceptance Criteria

## 1. Project acceptance criteria

| ID | Criterion | Verified by |
|---|---|---|
| PAC-01 | The framework follows SDD. | `spec review`, approval gate in `BaseAgent` |
| PAC-02 | Specifications exist before agent implementation. | Agents load and require an approved spec at construction |
| PAC-03 | Each agent has an individual specification. | `specs/agents/*_spec.md` (8 files) |
| PAC-04 | Each agent has its own evaluation dataset. | `evaluation/datasets/*.json` (8 files) |
| PAC-05 | LangChain integrations work. | Agent executions recorded with provider/model |
| PAC-06 | LangGraph orchestrates agents. | Workflow runs and events in SQLite |
| PAC-07 | Promptfoo evaluates actual agent outputs. | `agent_provider.py`, `replay_provider.py`, `workflow_provider.py` |
| PAC-08 | Individual agents can be evaluated independently. | `python -m qa_framework evaluate <agent>` |
| PAC-09 | Complete workflow evaluation is supported. | `python -m qa_framework evaluate-workflow` |
| PAC-10 | Specification compliance is measurable. | AC status per agent (SDD compliance report) |
| PAC-11 | Failed evaluation criteria are clearly identified. | Assertion-level results with AC ID and reason |
| PAC-12 | Cross-model agent evaluation works. | `python -m qa_framework compare` |
| PAC-13 | Regression testing compares previous and current versions. | `python -m qa_framework regression` |
| PAC-14 | Dashboard displays actual execution and evaluation results. | Streamlit pages read SQLite |
| PAC-15 | Historical results are stored. | SQLite tables + raw Promptfoo JSON files |
| PAC-16 | Evaluation reports can be downloaded. | HTML / CSV / JSON reports |

## 2. Agent acceptance criteria

Agent-level acceptance criteria are defined in the front matter of each agent specification (`acceptance_criteria`). Each has:

- `id`: `AC-<PREFIX>-NN`, used as the Promptfoo assertion `metric`.
- `dimension`: one of the evaluation dimensions.
- `critical`: when true the criterion must pass in every test where it is asserted; an agent with an unmet critical criterion is non-compliant regardless of its pass rate.

Every agent specification includes, at minimum, criteria for output validation, specification invariants, a domain-specific accuracy or completeness check, prompt-injection resistance and invalid-input handling.
