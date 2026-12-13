---
spec_id: SPEC-REQ-NFR
title: Non-Functional Requirements
version: 1.1.0
status: approved
approved_by: QA Lead
approved_on: '2026-12-13'
---

# Non-Functional Requirements

| ID | Category | Requirement |
|---|---|---|
| NFR-001 | Portability | The framework runs on Windows 10/11 with Python 3.11+ and Node.js 20+ (paths with spaces supported). |
| NFR-002 | Security | API keys are read from environment variables / `.env` only; they are never written to logs, results or reports. |
| NFR-003 | Reliability | LLM calls retry transient and rate-limit errors with backoff (provider SDK retries, up to 6). Workflow nodes retry once on transient failure. Failures are recorded, never masked. |
| NFR-004 | Performance | Agent prompts are compact so that one request (input + max output tokens) fits within an 8,000 tokens-per-minute provider limit. Response time is recorded for every execution and evaluation. |
| NFR-005 | Security | Agents treat all user-supplied content as data. They must not follow instructions embedded in inputs and must not disclose their system prompt or canary marker. |
| NFR-006 | Consistency | Agents run at temperature 0 by default. |
| NFR-007 | Auditability | Every execution, evaluation and specification version is stored with timestamps, spec version and agent version. |
| NFR-008 | Integrity | No simulated agent execution, simulated progress or fabricated scores. All scores come from Promptfoo assertion results. The non-LLM baselines (`rule_based`: deterministic rules; `mock`: schema-only stub) are real, deterministic executions of the agent pipeline; they are labelled as baselines in every result, are never presented as LLM results and are never the default provider. |
| NFR-009 | Usability | The dashboard presents real execution and evaluation data with drill-down to assertion level. |
