---
spec_id: SPEC-REQ-BR
title: Business Requirements
version: 1.1.0
status: approved
approved_by: QA Lead
approved_on: '2026-12-13'
---

# Business Requirements

| ID | Business requirement | Rationale | Realised by |
|---|---|---|---|
| BR-001 | QA teams need AI agents that turn business requirements into analysed requirements, test plans, test cases and test data. | Reduce manual test design effort. | REQ-001, REQ-002, REQ-003, REQ-005 |
| BR-002 | QA teams need AI assistance to identify security risks in requirements, prompts and LLM responses. | LLM-based products introduce prompt injection and data leakage risks. | REQ-004 |
| BR-003 | QA teams need AI assistance to analyse test execution results and produce defect reports. | Shorten triage time after test runs. | REQ-006, REQ-007 |
| BR-004 | Stakeholders need a consolidated QA report. | Release decisions need one view of quality. | REQ-008 |
| BR-005 | AI agent output must be trustworthy: every agent is measured against an approved specification before its output is relied on. | Unverified AI output is a delivery risk. | REQ-011, REQ-013, REQ-019, REQ-020 |
| BR-006 | The organisation must be able to choose between LLM providers based on measured quality, not anecdote. | Cost/quality trade-offs across cloud LLMs (Groq, Gemini, NVIDIA), local LLMs (Ollama) and non-LLM baselines. | REQ-014 |
| BR-007 | Changes to agents or specifications must not silently degrade quality. | Prevent regressions in AI behaviour. | REQ-015 |
| BR-008 | Results must be visible and shareable. | Management and auditors need evidence. | REQ-016, REQ-017, REQ-018 |
