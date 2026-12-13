---
spec_id: SPEC-REQ-FR
title: Functional Requirements
version: 1.1.0
status: approved
approved_by: QA Lead
approved_on: '2026-12-13'
---

# Functional Requirements

| ID | Requirement | Expected output / behaviour | Spec |
|---|---|---|---|
| REQ-001 | The Requirement Analysis Agent must analyse a business requirement and extract functional and non-functional requirements, assumptions, dependencies, acceptance criteria, ambiguities and missing information. | Structured requirement analysis JSON. | SPEC-AGT-001 |
| REQ-002 | The Test Planning Agent must produce a test strategy, scope, test types, prioritised test scenarios and a risk analysis from a requirement (and its analysis when available). | Test plan JSON with requirement traceability. | SPEC-AGT-002 |
| REQ-003 | The Test Case Generation Agent must analyse a requirement and generate relevant positive, negative, boundary and edge test cases. | Test Case ID, Requirement ID, Scenario, Preconditions, Test Steps, Expected Result, Priority. | SPEC-AGT-003 |
| REQ-004 | The Security Testing Agent must identify security risks in requirements, prompts and LLM responses, including prompt injection, jailbreak attempts and sensitive data leakage, and generate security test scenarios. | Security findings and scenarios JSON. | SPEC-AGT-004 |
| REQ-005 | The Test Data Generation Agent must generate valid, invalid, boundary and negative test data for given test cases and field constraints. | Test data JSON. | SPEC-AGT-005 |
| REQ-006 | The Test Execution Analysis Agent must analyse test execution results, identify and categorise failures and recurring failures. | Execution analysis JSON. | SPEC-AGT-006 |
| REQ-007 | The Defect Analysis Agent must turn failed test results into structured defect reports with severity, priority, root cause analysis and duplicate detection. | Defect report JSON. | SPEC-AGT-007 |
| REQ-008 | The QA Report Generation Agent must consolidate agent outputs and evaluation results into a QA report with metrics, failed evaluations, specification violations and a release readiness verdict. | QA report JSON. | SPEC-AGT-008 |
| REQ-009 | LangGraph must orchestrate the agents with shared state, agent-specific nodes, conditional routing, dependency management, retries, error handling and execution events. | Workflow run with per-agent status and events. | SPEC-WF-001 |
| REQ-010 | Each agent must be executable independently; users can run one agent, a selection of agents (dependencies auto-included) or the full workflow. | CLI and dashboard execution. | SPEC-WF-001 |
| REQ-011 | Promptfoo must evaluate every agent independently using an agent-specific configuration and dataset, through a custom provider that executes the implemented agent. | Promptfoo results per agent. | SPEC-AGT-001..008 |
| REQ-012 | Promptfoo must support end-to-end evaluation of the complete workflow and post-execution evaluation of outputs produced inside a workflow run. | Workflow evaluation results. | SPEC-WF-001 |
| REQ-013 | Specification compliance must be measurable: each assertion is mapped to an acceptance criterion, and each acceptance criterion is reported as met / not met / not evaluated. | SDD compliance report. | all agent specs |
| REQ-014 | Agents must be evaluable side by side on every available provider and model: cloud LLMs (Groq, Google Gemini, NVIDIA NIM), local LLMs (Ollama) and two non-LLM baselines (rule-based, mock). Model lists are read live from each provider, and the dashboard offers every available provider and model wherever an agent, workflow, evaluation or comparison is started. | Model comparison results. | SPEC-WF-001 |
| REQ-015 | Regression evaluation must compare a previous and current evaluation (agent version, specification version, scores) and highlight degradation. | Regression report. | all agent specs |
| REQ-016 | Executions, events, evaluations, normalised results and raw Promptfoo output must be stored historically in SQLite. | Database records. | all |
| REQ-017 | A Streamlit dashboard must provide Overview, SDD Management, Agent Management, Agent Evaluation, Live Monitoring, Model Comparison, Regression and Reports pages using real data. | Dashboard. | all |
| REQ-018 | Reports (agent, consolidated, SDD compliance, regression, security, provider comparison) must be downloadable as HTML, CSV and JSON. | Report files. | all |
| REQ-019 | Specifications must be versioned; edits create a new draft version that must pass review and be approved before agents run. | Spec version history. | SPEC-PRJ-001 |
| REQ-020 | Requirement-to-specification-to-test traceability must be maintained and checked. | Traceability matrix. | SPEC-PRJ-001 |
