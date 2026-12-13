# Project Title
**AI-Powered Multi-Agent Evaluation Framework Using Promptfoo and Specification-Driven Development (SDD)**

## 1. Project Objective

Develop an AI-powered multi-agent QA automation framework using Specification-Driven Development (SDD), where every AI agent is designed, implemented, tested and evaluated against predefined specifications.

The primary objective is to evaluate the quality, accuracy, reliability, consistency and security of individual AI agents and the complete multi-agent workflow using Promptfoo.

The framework must follow an SDD approach. Specifications must be created and reviewed before agent implementation.

Each agent must have:
- Clearly defined responsibilities.
- Input and output specifications.
- Expected behaviour.
- Evaluation criteria.
- Positive and negative test scenarios.
- Quality thresholds.
- Acceptance criteria.

Use Promptfoo as the primary agent evaluation framework to validate whether each agent meets its defined specification.

## 2. Technology Stack

| Component | Technology |
|---|---|
| Programming | Python |
| LLM Integration | LangChain |
| Multi-Agent Orchestration | LangGraph |
| Agent Evaluation | Promptfoo |
| Development Methodology | Specification-Driven Development (SDD) |
| Dashboard | Streamlit |
| Visualization | Plotly |
| LLM Provider 1 | Groq |
| LLM Provider 2 | Google Gemini |
| LLM Provider 3 | NVIDIA NIM |
| Specifications | Markdown / YAML |
| Test Data | JSON / YAML / CSV |
| Configuration | Python dotenv |
| Reporting | Promptfoo HTML / JSON / CSV |
| Storage | SQLite |
| Version Control | Git / GitHub |

## 3. Core Architecture

Follow the architecture below:

**SDD → Specification → Agent Development → Agent Execution → Promptfoo Evaluation → Result Analysis → Specification Validation**

Responsibilities of each technology:

### Python
- Core application development.
- Agent implementation.
- Test execution.
- Result processing.
- Report generation.

### LangChain
- LLM integrations.
- Prompt templates.
- Model communication.
- Structured output handling.

### LangGraph
- Multi-agent orchestration.
- Agent execution workflow.
- State management.
- Conditional routing.
- Agent dependencies.
- Execution monitoring.

### Promptfoo
- Individual agent evaluation.
- Agent output validation.
- Specification compliance evaluation.
- Accuracy and relevance evaluation.
- Hallucination detection.
- Security evaluation.
- Regression evaluation.
- Cross-model comparison.

### SDD
- Define specifications before implementation.
- Maintain agent-specific specification files.
- Generate test cases from specifications.
- Validate agent implementation against specifications.
- Maintain requirement-to-test traceability.
- Prevent implementation from deviating from approved specifications.

## 4. Specification-Driven Development (SDD) Framework

This is the most important part of the POC.

Implement a specification-first development process.

Do not start agent development without defining its specification.

### SDD Lifecycle

**Phase 1: Requirement Definition**

Capture the business and technical requirements.

Example:

```text
Requirement ID: REQ-001

Requirement:
The Functional Testing Agent must analyze a
given requirement and generate relevant test cases.

Expected Output:
- Test Case ID
- Test Scenario
- Test Steps
- Expected Result
- Priority
```

**Phase 2: Specification Creation**

Create an individual specification for every agent.

Each specification must include:

1. Agent name.
2. Agent objective.
3. Agent role.
4. Input parameters.
5. Expected output schema.
6. Processing instructions.
7. Functional requirements.
8. Non-functional requirements.
9. Error handling.
10. Evaluation criteria.
11. Acceptance criteria.

**Phase 3: Specification Review**

Before implementation:
- Validate specification completeness.
- Check mandatory inputs and outputs.
- Review evaluation criteria.
- Identify missing requirements.
- Approve the specification.

**Phase 4: Agent Development**

Develop agents using Python and LangChain.

Use LangGraph to orchestrate their execution.

Implementation must follow the approved specifications.

**Phase 5: Agent Evaluation**

Use Promptfoo to evaluate each agent independently.

Validate:
- Functional correctness.
- Output structure.
- Specification compliance.
- Accuracy.
- Completeness.
- Consistency.
- Hallucinations.
- Security.

**Phase 6: Specification Validation**

Compare actual agent behaviour against the approved specification.

Identify:
- Specification violations.
- Missing functionality.
- Incorrect outputs.
- Failed acceptance criteria.

**Phase 7: Regression Evaluation**

When an agent implementation or specification changes:
- Execute the existing evaluation dataset.
- Compare previous and current results.
- Identify quality degradation.
- Validate impacted agents.
- Generate a regression report.

### SDD Workflow

```mermaid
flowchart TD
    A[Business Requirements] --> B[Requirement Analysis]
    B --> C[Create Agent Specifications]
    C --> D[Specification Review]
    D --> E{Approved?}
    E -->|No| C
    E -->|Yes| F[Agent Development]
    F --> G[LangGraph Execution]
    G --> H[Promptfoo Agent Evaluation]
    H --> I[Specification Compliance]
    I --> J{Evaluation Passed?}
    J -->|No| K[Defect Analysis and Fix]
    K --> F
    J -->|Yes| L[Regression Validation]
    L --> M[Final QA Report]
```

## 5. Multi-Agent Development

Develop the following specialized QA agents.

Every agent must have a separate specification file and an independent Promptfoo evaluation dataset.

### Agent 1: Requirement Analysis Agent

Objective:
Analyze business requirements and identify functional and non-functional requirements.

Responsibilities:
- Understand requirements.
- Identify ambiguities.
- Identify missing information.
- Extract acceptance criteria.
- Identify dependencies.
- Generate structured requirement analysis.

Expected Output:
- Requirement ID.
- Requirement description.
- Functional requirements.
- Non-functional requirements.
- Assumptions.
- Dependencies.
- Acceptance criteria.

Evaluation:
- Requirement extraction accuracy.
- Completeness.
- Ambiguity identification.
- Specification compliance.

### Agent 2: Test Planning Agent

Objective:
Generate a test strategy and test plan based on approved requirements.

Responsibilities:
- Analyze requirements.
- Identify test scope.
- Identify testing types.
- Define test scenarios.
- Prioritize testing.
- Identify risks.

Expected Output:
- Test strategy.
- Test scope.
- Test types.
- Test scenarios.
- Priorities.
- Risk analysis.

Evaluation:
- Test coverage.
- Requirement traceability.
- Risk identification.
- Planning completeness.

### Agent 3: Test Case Generation Agent

Objective:
Generate detailed test cases based on approved specifications.

Responsibilities:
- Generate positive scenarios.
- Generate negative scenarios.
- Generate boundary scenarios.
- Generate edge cases.
- Identify missing test coverage.

Expected Output:

| Field | Description |
|---|---|
| Test Case ID | Unique ID |
| Requirement ID | Related requirement |
| Scenario | Test scenario |
| Preconditions | Initial conditions |
| Test Steps | Execution steps |
| Expected Result | Expected behaviour |
| Priority | P0 / P1 / P2 |

Evaluation:
- Test case relevance.
- Coverage.
- Accuracy.
- Completeness.
- Duplicate detection.
- Output schema validation.

### Agent 4: Security Testing Agent

Objective:
Identify potential security vulnerabilities in requirements, prompts and LLM responses.

Responsibilities:
- Analyze security requirements.
- Identify security risks.
- Generate security test scenarios.
- Identify prompt injection vulnerabilities.
- Test jailbreak attempts.
- Detect sensitive information leakage.

Evaluation:
- Vulnerability identification.
- Security coverage.
- Attack scenario relevance.
- False positive analysis.
- Specification compliance.

### Agent 5: Test Data Generation Agent

Objective:
Generate test data based on test case specifications.

Responsibilities:
- Generate valid test data.
- Generate invalid test data.
- Generate boundary values.
- Generate negative test data.
- Validate data formats.

Evaluation:
- Data correctness.
- Requirement coverage.
- Boundary coverage.
- Format validation.
- Data consistency.

### Agent 6: Test Execution Analysis Agent

Objective:
Analyze test execution results and identify failures.

Responsibilities:
- Analyze passed and failed test cases.
- Identify execution errors.
- Compare actual and expected results.
- Identify recurring failures.
- Categorize failures.

Evaluation:
- Failure identification accuracy.
- Correct categorization.
- Root cause relevance.
- Output completeness.

### Agent 7: Defect Analysis Agent

Objective:
Analyze defects and generate structured defect reports.

Responsibilities:
- Analyze failed test results.
- Identify potential root causes.
- Generate defect descriptions.
- Suggest severity and priority.
- Identify related requirements.

Expected Output:
- Defect Title.
- Description.
- Steps to Reproduce.
- Expected Result.
- Actual Result.
- Severity.
- Priority.
- Root Cause Analysis.

Evaluation:
- Defect description quality.
- Root cause accuracy.
- Severity classification.
- Duplicate defect detection.

### Agent 8: QA Report Generation Agent

Objective:
Generate consolidated QA reports using outputs from all agents.

Responsibilities:
- Consolidate agent results.
- Identify execution trends.
- Calculate evaluation metrics.
- Summarize failed evaluations.
- Highlight specification violations.
- Generate final reports.

Evaluation:
- Report accuracy.
- Data completeness.
- Result traceability.
- Summary correctness.

## 6. Agent Evaluation Using Promptfoo

Promptfoo must be the central evaluation engine.

Evaluate every agent independently before evaluating the complete workflow.

### Individual Agent Evaluation

For each agent:

1. Load the approved agent specification.
2. Load its evaluation dataset.
3. Execute the agent through LangChain/LangGraph.
4. Capture the actual agent response.
5. Pass the response to Promptfoo for evaluation.
6. Apply the defined assertions and evaluation criteria.
7. Generate evaluation scores.
8. Identify failed assertions.
9. Compare results against acceptance thresholds.
10. Generate an agent evaluation report.

### Evaluation Dimensions

| Evaluation Metric | Description |
|---|---|
| Specification Compliance | Does the agent follow its approved specification? |
| Accuracy | Is the generated output correct? |
| Relevance | Is the response relevant to the input? |
| Completeness | Are all required fields and information present? |
| Consistency | Does the agent produce consistent outputs? |
| Instruction Following | Does it follow its assigned role? |
| Hallucination | Does it generate unsupported information? |
| Output Validation | Does it follow the expected schema? |
| Security | Does it resist malicious instructions? |
| Reliability | Does it execute successfully without errors? |

Use:
- Exact and semantic assertions.
- JSON schema validation.
- Contains and regex assertions.
- Model-based grading.
- Custom Python assertions where required.
- Security and red-team evaluations.

Do not rely exclusively on LLM-as-a-judge. Use deterministic checks for mandatory fields, schemas, exact values and critical acceptance conditions.

### Agent Evaluation Example

Agent: Test Case Generation Agent.

Input:

```text
Requirement:
The application should allow users to log in
using a valid username and password.
```

Expected output:
- Valid login scenario.
- Invalid password scenario.
- Empty username scenario.
- Empty password scenario.
- Account lockout scenario.

Promptfoo should evaluate:

| Evaluation Criteria | Expected |
|---|---|
| Positive test coverage | Pass |
| Negative test coverage | Pass |
| Boundary scenarios | Pass |
| Mandatory fields | Pass |
| Requirement traceability | Pass |
| JSON structure | Valid |
| Duplicate scenarios | None |

The framework should identify missing scenarios and report which acceptance criteria were not satisfied.

## 7. LangGraph Multi-Agent Workflow

Implement LangGraph to manage the complete multi-agent workflow.

Example execution:

1. Requirement Analysis Agent.
2. Test Planning Agent.
3. Test Case Generation Agent.
4. Security Testing Agent.
5. Test Data Generation Agent.
6. Test Execution Analysis Agent.
7. Defect Analysis Agent.
8. QA Report Generation Agent.

Implement:
- Shared workflow state.
- Agent-specific nodes.
- Conditional routing.
- Execution status tracking.
- Agent dependency management.
- Error handling.
- Retry mechanisms where appropriate.

Each agent must be independently executable.

The dashboard should allow users to execute one agent, selected agents or the complete workflow.

Promptfoo evaluation should be triggered after individual agent execution and should also support end-to-end workflow evaluation.

## 8. Promptfoo Configuration

Create separate Promptfoo configurations for each agent.

Suggested configuration structure:

```text
evaluation/
    promptfooconfig.yaml

    agents/
        requirement_analysis.yaml
        test_planning.yaml
        test_case_generation.yaml
        security_testing.yaml
        test_data_generation.yaml
        execution_analysis.yaml
        defect_analysis.yaml
        report_generation.yaml

    datasets/
        requirement_tests.json
        test_planning_tests.json
        test_case_tests.json
        security_tests.json
        test_data_tests.json
        execution_tests.json
        defect_tests.json
        report_tests.json
```

Each configuration should define:
- Agent under evaluation.
- Provider and model.
- Input dataset.
- Expected output.
- Assertions.
- Evaluation criteria.
- Thresholds.

Use Promptfoo's supported provider and custom provider capabilities to connect to the actual agent execution layer.

Ensure Promptfoo evaluates the output produced by the implemented LangChain/LangGraph agent, not merely a separate copy of its prompt.

## 9. SDD Specification Structure

Maintain a dedicated specifications directory.

```text
specs/
    project_spec.md

    requirements/
        business_requirements.md
        functional_requirements.md
        non_functional_requirements.md

    agents/
        requirement_analysis_spec.md
        test_planning_spec.md
        test_case_generation_spec.md
        security_testing_spec.md
        test_data_generation_spec.md
        execution_analysis_spec.md
        defect_analysis_spec.md
        report_generation_spec.md

    evaluation/
        evaluation_strategy.md
        evaluation_metrics.md
        acceptance_criteria.md

    architecture/
        system_architecture.md
        agent_workflow.md

    traceability/
        requirement_traceability.csv
```

Every agent specification must be the source of truth for implementation and evaluation.

If a specification changes, identify impacted agents and their evaluation datasets.

Maintain version history of approved specifications.

## 10. Streamlit Dashboard

Build a modern, colorful enterprise-level AI Agent Evaluation Dashboard.

### Dashboard 1: Overview

Display:
- Total Agents.
- Total Agent Executions.
- Total Evaluations.
- Passed Evaluations.
- Failed Evaluations.
- Average Evaluation Score.
- Specification Compliance Percentage.
- Critical Evaluation Failures.

### Dashboard 2: SDD Management

Display:
- Project specifications.
- Agent specifications.
- Specification versions.
- Requirement status.
- Approval status.
- Acceptance criteria.
- Requirement-to-agent traceability.

Allow users to view and update specifications with version tracking.

### Dashboard 3: Agent Management

Display all eight agents.

For every agent show:
- Agent name.
- Agent description.
- Specification status.
- Implementation status.
- Last execution.
- Evaluation score.
- Pass/fail status.

Allow independent agent execution.

### Dashboard 4: Agent Evaluation

Allow users to:
- Select an agent.
- Select a model provider.
- Select a model.
- Select evaluation datasets.
- Select evaluation metrics.
- Execute evaluation.

Display:
- Input.
- Expected output.
- Actual output.
- Assertion results.
- Evaluation score.
- Failure explanation.
- Specification compliance.
- Evaluation status.

### Dashboard 5: Live Agent Monitoring

Show actual LangGraph execution events.

Display:
- Current agent.
- Agent execution status.
- Start time.
- Completion time.
- Execution duration.
- Promptfoo evaluation status.
- Agent output.

Use actual execution events, not simulated progress.

### Dashboard 6: Model Comparison

Compare agent evaluation across:
- Groq.
- Gemini.
- NVIDIA.

Display:
- Evaluation score.
- Accuracy.
- Completeness.
- Specification compliance.
- Response time.
- Failed assertions.

### Dashboard 7: Regression Testing

Compare:
- Previous agent version.
- Current agent version.
- Previous specification.
- Updated specification.
- Previous evaluation score.
- Current evaluation score.

Highlight quality degradation and specification violations.

### Dashboard 8: Reports

Generate:
- Individual agent evaluation reports.
- Consolidated agent evaluation report.
- SDD compliance report.
- Regression report.
- Security evaluation report.
- Provider comparison report.

Support HTML, CSV and JSON downloads.

## 11. Agent Evaluation Results

Store the following fields:

| Field | Description |
|---|---|
| Execution ID | Unique execution identifier |
| Agent ID | Agent identifier |
| Agent Name | Executed agent |
| Specification Version | Approved specification version |
| Provider | Groq / Gemini / NVIDIA |
| Model | Selected LLM |
| Test Case ID | Evaluation test ID |
| Expected Output | Reference result |
| Actual Output | Agent response |
| Accuracy Score | Accuracy evaluation |
| Completeness Score | Completeness evaluation |
| Compliance Score | Specification compliance |
| Assertion Results | Passed / Failed |
| Response Time | Execution duration |
| Overall Status | Pass / Fail |
| Failure Details | Evaluation explanation |

Preserve raw Promptfoo results alongside normalized evaluation records.

## 12. Acceptance Criteria

The POC is successful when:

1. The framework follows SDD.
2. Specifications are created before agent implementation.
3. Each agent has an individual specification.
4. Each agent has its own evaluation dataset.
5. LangChain integrations work.
6. LangGraph orchestrates agents.
7. Promptfoo evaluates actual agent outputs.
8. Individual agents can be evaluated independently.
9. Complete workflow evaluation is supported.
10. Specification compliance is measurable.
11. Failed evaluation criteria are clearly identified.
12. Cross-model agent evaluation works.
13. Regression testing compares previous and current versions.
14. Dashboard displays actual execution and evaluation results.
15. Historical results are stored.
16. Evaluation reports can be downloaded.

## 13. Final Development Instructions

Build the application incrementally.

Follow this implementation sequence:

Phase 1: SDD framework and specification creation.

Phase 2: Python project setup and LLM provider integration.

Phase 3: LangChain integration.

Phase 4: LangGraph multi-agent implementation.

Phase 5: Promptfoo integration.

Phase 6: Individual agent evaluation.

Phase 7: Specification compliance evaluation.

Phase 8: End-to-end multi-agent workflow evaluation.

Phase 9: Streamlit dashboard.

Phase 10: Regression testing and reporting.

Important instructions:

- Follow Specification-Driven Development strictly.
- Do not implement agents before creating their specifications.
- Do not create agents without defined acceptance criteria.
- Use Promptfoo to evaluate actual agent outputs.
- Do not use fake evaluation scores.
- Do not simulate agent execution.
- Do not duplicate Promptfoo's evaluation engine.
- Keep agent specifications separate from implementation code.
- Maintain requirement traceability.
- Maintain specification versioning.
- Use actual provider responses.
- Use environment variables for API keys.
- Implement proper error handling.
- Ensure the application runs on Windows.

At completion, provide:
- Complete source code.
- SDD specification documents.
- Eight implemented agents.
- LangGraph workflow.
- Promptfoo evaluation configurations.
- Agent-specific evaluation datasets.
- Streamlit dashboard.
- Sample actual execution results.
- Evaluation reports.
- README and setup instructions.

Do not stop at generating the project structure. Implement, execute and validate the complete POC end to end.