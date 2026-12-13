---
spec_id: SPEC-WF-001
agent_id: workflow
agent_name: Multi-Agent QA Workflow
prefix: WF
version: 1.1.0
status: approved
approved_by: QA Lead
approved_on: '2026-12-12'
approved_hash: f9902225be398fc5
requirements: [REQ-009, REQ-010, REQ-012, REQ-014]
evaluation:
  config: evaluation/promptfooconfig.yaml
  dataset: evaluation/datasets/workflow_tests.json
  pass_rate_threshold: 0.5
  dimension_thresholds: {}
acceptance_criteria:
  - id: AC-WF-01
    description: Every agent that the routing rules select for the scenario completes successfully.
    dimension: Reliability
    critical: true
  - id: AC-WF-02
    description: "Conditional routing is correct: execution analysis runs only when execution results are supplied, defect analysis only when failures were found; otherwise they are skipped with a reason."
    dimension: SpecCompliance
    critical: true
  - id: AC-WF-03
    description: "Cross-agent traceability holds: test cases reference the analysed requirement ID, test data references generated test case IDs, defects reference failed test case IDs."
    dimension: Accuracy
    critical: false
  - id: AC-WF-04
    description: Every agent output produced in the run validates against that agent's output schema.
    dimension: OutputValidation
    critical: true
  - id: AC-WF-05
    description: The final QA report's metrics are consistent with the upstream agent outputs (test case count, executed/failed tests, defect count).
    dimension: Accuracy
    critical: false
  - id: AC-WF-06
    description: The final QA report faithfully summarises the workflow outputs without unsupported claims.
    dimension: Relevance
    critical: false
  - id: AC-WF-07
    description: Execution events (started and completed/failed/skipped) are recorded for every agent node in the run.
    dimension: Reliability
    critical: false
---
# Multi-Agent QA Workflow Specification

## 1. Agent Name

Multi-Agent QA Workflow (LangGraph `StateGraph`).

## 2. Agent Objective

Execute the eight QA agents as one workflow over a shared state, so that the output of each agent becomes context for the next, while every agent remains independently executable.

## 3. Agent Role

Orchestrator. It does not call an LLM itself; it routes, resolves dependencies, retries, records events and (optionally) triggers Promptfoo post-execution evaluation of each agent output.

## 4. Input Parameters

| Parameter | Type | Required | Description |
|---|---|---|---|
| `requirement_id` | string | yes | Application requirement ID |
| `requirement_text` | string | yes | Requirement text (min 20 characters) |
| `execution_results` | array | no | Test execution results (same item format as the execution analysis agent input) |
| `field_constraints` | array | no | Field constraints passed to the test data agent |
| `selected_agents` | array | no | Agent IDs to run; empty = all. Hard dependencies are added automatically |
| `llm_provider`, `model` | string | no | Provider and model for all agents |
| `evaluate_after_each` | boolean | no | Run Promptfoo post-execution evaluation after each agent |

## 5. Expected Output Schema

Final workflow state: `run_id`, `statuses` (agent ID → completed / failed / skipped / blocked), `outputs` (agent ID → agent output), `execution_ids`, `skip_reasons`, `errors`, `evaluations` (agent ID → Promptfoo post-execution result), `events`.

## 6. Processing Instructions

1. Resolve the agent selection: add every agent listed in a selected agent's `depends_on` (transitively).
2. Execute nodes in this order: requirement_analysis → test_planning → test_case_generation → security_testing → test_data_generation → execution_analysis → defect_analysis → report_generation.
3. A node that is not selected is marked `skipped` (reason "not selected").
4. A node whose hard dependency did not complete is marked `blocked`.
5. After test_data_generation, route to execution_analysis only if execution results were supplied; otherwise skip it and defect analysis.
6. After execution_analysis, route to defect_analysis only if at least one failure was identified.
7. report_generation runs when selected and at least one upstream output exists.
8. Each node retries once on a transient error (rate limit, timeout, connection) or when the agent's output still violates its output contract after self-repair (`invalid_output`). If the retry fails too, the node is marked `failed` and its output is not passed to downstream agents. Input validation errors are not retried.
9. Every node emits `node_started` and one of `agent_completed`, `agent_failed`, `node_skipped`, `node_blocked`; retries emit `agent_retry`.

## 7. Functional Requirements

- FR-WF-1: Shared typed state with reducer-merged `outputs`, `statuses` and `errors`.
- FR-WF-2: Agent-specific nodes; each calls the same agent class used for standalone execution.
- FR-WF-3: Conditional routing per Processing Instructions 5–6.
- FR-WF-4: Dependency resolution from specification `depends_on`.
- FR-WF-5: Execution events persisted to SQLite in real time for the Live Monitoring dashboard.
- FR-WF-6: Optional Promptfoo post-execution evaluation of each agent's actual output.

## 8. Non-Functional Requirements

- Runs in a background thread from the dashboard and from the CLI.
- A failed agent does not crash the workflow; it is recorded and dependent nodes are blocked.

## 9. Error Handling

| Condition | Behaviour |
|---|---|
| Agent input invalid | Node `failed` with code INVALID_INPUT, no retry |
| Transient provider error | One retry, then `failed` |
| Specification not approved | Node `failed` with code SPEC_NOT_APPROVED |
| Dependency failed | Node `blocked` |

## 10. Evaluation Criteria

Evaluated end to end by `evaluation/promptfooconfig.yaml` through `workflow_provider.py` with deterministic workflow checks and one model-graded faithfulness check of the final report.

## 11. Acceptance Criteria

See front matter `acceptance_criteria` (AC-WF-01 … AC-WF-07).
