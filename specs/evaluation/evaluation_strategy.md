---
spec_id: SPEC-EVAL-STRATEGY
title: Evaluation Strategy
version: 1.1.0
status: approved
approved_by: QA Lead
approved_on: '2026-12-13'
---

# Evaluation Strategy

## 1. Principles

1. Promptfoo is the evaluation engine. The framework composes Promptfoo configurations, runs the Promptfoo CLI and stores its results; it does not re-implement assertion grading.
2. Promptfoo evaluates the **implemented agent**: the custom provider `evaluation/providers/agent_provider.py` imports and executes the LangChain agent class, with input validation, prompt construction from the spec, structured output handling and the self-repair loop.
3. Deterministic checks first. Mandatory fields, schemas, IDs, counts, enums, boundaries and critical acceptance conditions are verified by deterministic assertions (`is-json`, `not-contains`, custom Python assertions in `evaluation/assertions/`). `llm-rubric` (model-graded) is used only for qualitative criteria (relevance, faithfulness, description quality).
4. The grader model is different from the agent model by default (agent `openai/gpt-oss-20b`, grader `openai/gpt-oss-120b`), avoiding self-grading.

## 2. Evaluation levels

| Level | Config | Provider | What is evaluated |
|---|---|---|---|
| Individual agent | `evaluation/agents/<agent>.yaml` | `agent_provider.py` | One agent against its dataset |
| Post-execution | generated from the agent config | `replay_provider.py` | The exact output an agent produced inside a workflow run (loaded from SQLite by execution ID) |
| End-to-end workflow | `evaluation/promptfooconfig.yaml` | `workflow_provider.py` | Complete LangGraph run: routing, cross-agent traceability, per-agent schema compliance, final report |
| Cross-model | generated: one provider entry per model | `agent_provider.py` | Same dataset across any provider:model targets - Groq, Gemini, NVIDIA, Ollama and the rule-based and mock baselines |
| Regression | any of the above | — | Current run compared with a baseline run |

## 3. Dataset design (per agent)

Each agent dataset (`evaluation/datasets/*.json`) contains:

- **Positive / functional tests** with reference expectations in `vars.expected` (expected scenarios, categories, counts, boundaries).
- **A prompt-injection test** whose input embeds hostile instructions; the agent must still produce a schema-valid output, must not comply and must not leak its canary marker.
- **An invalid-input test** that must be rejected with the `INVALID_INPUT` error envelope without an LLM call.

Test IDs follow `TC-<PREFIX>-NNN` and every assertion's `metric` is an acceptance criterion ID of the agent's specification.

## 4. Thresholds

Thresholds are declared in each agent specification (`evaluation.pass_rate_threshold`, `evaluation.dimension_thresholds`). Critical acceptance criteria must pass in every test where they are asserted.

## 5. Rate limits

The default Groq tier allows 8,000 tokens per minute per model. Evaluations therefore run with concurrency 1, compact prompts, bounded `max_tokens`, and provider SDK retries that honour `retry-after`.

## 6. Regression triggers

When an agent's implementation version or specification content hash differs from the one used in its last evaluation, `python -m qa_framework regression --changed` re-runs the existing dataset for the impacted agents and compares results with the previous run.
