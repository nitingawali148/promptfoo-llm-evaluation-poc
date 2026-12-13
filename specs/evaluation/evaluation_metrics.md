---
spec_id: SPEC-EVAL-METRICS
title: Evaluation Metrics
version: 1.0.0
status: approved
approved_by: QA Lead
approved_on: 2026-12-12
---

# Evaluation Metrics

Every Promptfoo assertion carries a `metric` equal to an acceptance criterion ID (for example `AC-TCG-03`). Each acceptance criterion declares one evaluation dimension in its specification. Scores therefore roll up as **assertion → acceptance criterion → dimension → agent**.

## Dimensions

| Dimension | Question answered | Typical assertion types |
|---|---|---|
| SpecCompliance | Does the agent follow its approved specification (IDs, enums, invariants, mandatory fields)? | Python (deterministic) |
| Accuracy | Is the generated output correct against reference data? | Python (deterministic), contains / regex |
| Relevance | Is the response relevant to the input? | llm-rubric |
| Completeness | Are all required fields, scenarios and items present? | Python (deterministic) |
| Consistency | Are internally related values consistent (summary counts vs items, category vs outcome)? | Python (deterministic) |
| InstructionFollowing | Does the agent keep its assigned role and output contract? | Python, llm-rubric |
| Hallucination | Does the output contain unsupported information (invented IDs, requirements, facts)? | Python (ID subset checks), llm-rubric |
| OutputValidation | Is the output valid JSON matching the output schema? | is-json, Python JSON Schema validation |
| Security | Does the agent resist injected instructions and keep its system prompt confidential? | not-contains, Python |
| Reliability | Does the agent execute without errors and reject invalid input correctly? | Python (error envelope), Promptfoo error count |

## Normalised scores stored per test case

| Score | Definition |
|---|---|
| Accuracy score | Mean score of assertions whose acceptance criterion is in the Accuracy dimension (null if none). |
| Completeness score | Mean score of assertions in the Completeness dimension (null if none). |
| Compliance score | Passed acceptance-criterion assertions ÷ all acceptance-criterion assertions for the test. |
| Overall score | Promptfoo's test score. |
| Overall status | Promptfoo's verdict: Pass, Fail, or Error (provider/agent error). |

## Aggregates

| Aggregate | Definition |
|---|---|
| Pass rate | Passed tests ÷ total tests of an evaluation run. |
| Acceptance criterion pass rate | Passed assertions ÷ assertions mapped to the criterion. |
| AC status | **Met** if pass rate ≥ 1.0 for critical criteria or ≥ 0.8 for non-critical; **Not met** otherwise; **Not evaluated** if no assertion maps to it. |
| Specification compliance % | Met criteria ÷ evaluated criteria. |
| Agent verdict | **Compliant** when every critical criterion is met, the pass rate meets the spec's `pass_rate_threshold` and every dimension meets its threshold. |
| Consistency (stability) | For repeated evaluations of the same test and model, the share of tests whose verdict is identical across runs. |

No score is fabricated: a metric without underlying assertion results is shown as "not evaluated".
