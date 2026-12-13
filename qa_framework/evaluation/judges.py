"""Judge (grader) models for Promptfoo's model-graded assertions (llm-rubric).

The judge is configuration, not code: it is the block under
``defaultTest.options.provider`` in a Promptfoo config. The base configs in
``evaluation/agents/*.yaml`` name Groq's ``openai/gpt-oss-120b``; this module
lets a run swap in another judge without editing those files:

  groq    openai/gpt-oss-120b  - the default, a different model family from the agents' default
  nvidia  NVIDIA NIM           - backup when Groq's daily quota is used up
  gemini  Google AI Studio     - second backup

NVIDIA and Gemini both speak the OpenAI API, so they use Promptfoo's
``openai:chat:<model>`` provider with their own ``apiBaseUrl``. API keys never
go into a config file: Promptfoo reads the environment variable named in
``apiKeyEnvar``.

``QA_GRADER_PROVIDER`` (``config.GRADER_PROVIDER``) chooses the judge when a run
does not: a judge key (``nvidia``), a key with a model (``nvidia:<model>``) or
any Promptfoo provider id.
"""

from __future__ import annotations

import os
from typing import Any

from qa_framework import config

JUDGES: dict[str, dict[str, Any]] = {
    "groq": {
        "name": "Groq",
        "keys": ("GROQ_API_KEY",),
        "model": os.getenv("QA_GROQ_JUDGE_MODEL", "openai/gpt-oss-120b"),
    },
    "nvidia": {
        "name": "NVIDIA NIM",
        "keys": ("NVIDIA_API_KEY", "NVIDIA_API_KEY_SECONDARY"),
        "model": os.getenv("QA_NVIDIA_JUDGE_MODEL", "nvidia/nemotron-3.5-super-vl-120b-a12b"),
        "base_url": "https://integrate.api.nvidia.com/v1",
    },
    "gemini": {
        "name": "Google Gemini",
        "keys": ("GOOGLE_API_KEY", "GEMINI_API_KEY"),
        "model": os.getenv("QA_GEMINI_JUDGE_MODEL", "gemini-3.5-flash-lite"),
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
    },
}

# Reasoning models spend output tokens thinking before they answer.
JUDGE_MAX_TOKENS = int(os.getenv("QA_JUDGE_MAX_TOKENS", "4096"))


def key_env(judge: str) -> str | None:
    """The NAME of the first environment variable holding a key for this judge."""
    for name in JUDGES[judge]["keys"]:
        if os.getenv(name):
            return name
    return None


def parse(grader: str | None) -> tuple[str | None, str]:
    """Split a grader setting into (judge key or None, model or raw Promptfoo provider id)."""
    value = (grader or "").strip()
    key, sep, model = value.partition(":")
    if key.lower() in JUDGES:
        return key.lower(), (model if sep and model else JUDGES[key.lower()]["model"])
    return None, value


def provider_block(grader: str) -> dict[str, Any]:
    """The ``defaultTest.options.provider`` block for a judge setting."""
    key, model = parse(grader)
    if key is None:
        return {"id": model}
    if key == "groq":
        # Same block the base configs use: Promptfoo's native Groq provider.
        return {"id": f"groq:{model}", "config": {"temperature": 0, "reasoning_effort": "low"}}
    env = key_env(key)
    if not env:
        raise RuntimeError(f"No API key for the {JUDGES[key]['name']} judge: set {' or '.join(JUDGES[key]['keys'])} in .env")
    return {
        "id": f"openai:chat:{model}",
        "config": {
            "apiBaseUrl": JUDGES[key]["base_url"],
            "apiKeyEnvar": env,
            "temperature": 0,
            "max_tokens": JUDGE_MAX_TOKENS,
            # Reasoning models return their thinking separately; prepending it breaks graders that parse the verdict.
            "showThinking": False,
        },
    }


def env_grader() -> str | None:
    """The judge chosen through QA_GRADER_PROVIDER, or None to keep each base config's own judge."""
    return os.getenv("QA_GRADER_PROVIDER") or None


def default_judge() -> str:
    key, _ = parse(config.GRADER_PROVIDER)
    return key or "groq"


def options() -> list[dict[str, Any]]:
    return [{"judge": k, "name": j["name"], "model": j["model"], "configured": bool(key_env(k))} for k, j in JUDGES.items()]


def info(grader: str | None = None) -> dict[str, Any]:
    key, model = parse(grader or config.GRADER_PROVIDER)
    if key is None:
        return {"judge": model, "name": model, "model": model, "configured": True}
    return {"judge": key, "name": JUDGES[key]["name"], "model": model, "configured": bool(key_env(key))}
