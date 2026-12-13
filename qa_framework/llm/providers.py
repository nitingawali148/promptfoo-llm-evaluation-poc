"""LangChain chat model factory for every provider the agents can run on.

- Cloud LLMs: Groq, Google Gemini, NVIDIA NIM (API keys from environment variables only;
  ``.env`` supported).
- Local LLM: Ollama (a running Ollama server, no key).
- Non-LLM baselines: ``rule_based`` (deterministic rules) and ``mock`` (schema stub),
  see ``baselines.py``. They are labelled as baselines everywhere results are shown.

Model lists are read live from each provider (cached for 15 minutes); models that cannot
chat (embeddings, image, speech, safety classifiers) are listed in the catalogue but not
offered for agents.
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel

from qa_framework import config  # noqa: F401  (loads .env)

OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")


@dataclass(frozen=True)
class ProviderInfo:
    key: str
    display_name: str
    env_vars: tuple[str, ...]
    default_model: str
    suggested_models: tuple[str, ...] = field(default_factory=tuple)
    kind: str = "cloud"  # cloud | local | baseline
    description: str = ""

    @property
    def api_key(self) -> str | None:
        for var in self.env_vars:
            if os.getenv(var):
                return os.getenv(var)
        return None

    @property
    def available(self) -> bool:
        if self.kind == "baseline":
            return True
        if self.key == "ollama":
            return _ollama_up(int(time.time() // 20))
        return bool(self.api_key)

    @property
    def model(self) -> str:
        return os.getenv(f"QA_{self.key.upper()}_MODEL") or self.default_model

    @property
    def setup_hint(self) -> str:
        if self.key == "ollama":
            return f"start Ollama (`ollama serve`) and pull a model, for example `ollama pull llama3.2:3b` (server {OLLAMA_BASE_URL})"
        return f"set {' or '.join(self.env_vars)} in `.env`"


PROVIDERS: dict[str, ProviderInfo] = {
    "groq": ProviderInfo(
        "groq", "Groq", ("GROQ_API_KEY",), "openai/gpt-oss-20b",
        ("openai/gpt-oss-20b", "openai/gpt-oss-120b", "qwen/qwen3.8-27b"),
        description="Hosted open-weight models on Groq LPUs",
    ),
    "gemini": ProviderInfo(
        "gemini", "Google Gemini", ("GOOGLE_API_KEY", "GEMINI_API_KEY"), "gemini-3.5-flash-lite",
        ("gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-3.5-flash", "gemini-3.6-flash"),
        description="Google Gemini API",
    ),
    "nvidia": ProviderInfo(
        "nvidia", "NVIDIA NIM", ("NVIDIA_API_KEY", "NVIDIA_API_KEY_SECONDARY"), "nvidia/nemotron-3-ultra-550b-a55b",
        ("nvidia/nemotron-3-ultra-550b-a55b", "minimaxai/minimax-m3.1-flash", "mistralai/mistral-large-4-1t-a52b", "nvidia/nemotron-3.5-bolt-e4b"),
        description="NVIDIA NIM API (integrate.api.nvidia.com)",
    ),
    "ollama": ProviderInfo(
        "ollama", "Ollama (local)", (), "llama3.2:3b", ("llama3.2:3b",), kind="local",
        description="Local models served by Ollama",
    ),
    "rule_based": ProviderInfo(
        "rule_based", "Rule-based baseline (no LLM)", (), "rules-v1", ("rules-v1",), kind="baseline",
        description="Deterministic keyword, regex and template rules per agent",
    ),
    "mock": ProviderInfo(
        "mock", "Mock baseline (schema stub, no LLM)", (), "schema-stub", ("schema-stub",), kind="baseline",
        description="Content-free output that only satisfies the output schema (score floor)",
    ),
}

# Substrings of model ids that are not chat models (listed in the catalogue, not offered for agents).
_NON_CHAT = {
    "groq": ("whisper", "orpheus", "prompt-guard", "safeguard", "allam"),
    "gemini": ("image", "embedding", "nano-banana", "tts", "omni", "antigravity", "deep-research", "aqa", "imagen", "veo"),
    "nvidia": ("embed", "clip", "safety", "guard", "retriever", "detector", "pii", "translate", "calibration", "starcoder", "reward", "gliner", "riva", "parse", "rerank"),
    "ollama": ("embed",),
}


class ProviderUnavailableError(RuntimeError):
    pass


def get_provider(key: str | None) -> ProviderInfo:
    key = (key or config.DEFAULT_LLM_PROVIDER).lower()
    if key not in PROVIDERS:
        raise ValueError(f"Unknown LLM provider '{key}'. Known: {sorted(PROVIDERS)}")
    return PROVIDERS[key]


def resolve_model(provider: str | None, model: str | None) -> tuple[str, str]:
    info = get_provider(provider)
    return info.key, (model or (config.DEFAULT_LLM_MODEL if info.key == config.DEFAULT_LLM_PROVIDER else None) or info.model)


def get_chat_model(
    provider: str | None = None,
    model: str | None = None,
    *,
    temperature: float = 0.0,
    max_tokens: int = 3000,
    json_mode: bool = True,
    agent_id: str | None = None,
) -> Any:
    """Return a configured LangChain chat model (or runnable with fallbacks) for the provider."""
    key, model_name = resolve_model(provider, model)
    info = PROVIDERS[key]
    if not info.available:
        raise ProviderUnavailableError(f"{info.display_name} is not available: {info.setup_hint}")

    if info.kind == "baseline":
        if not agent_id:
            raise ValueError(f"The {info.display_name} needs the agent id")
        from qa_framework.llm.baselines import MockChatModel, RuleBasedChatModel

        cls = RuleBasedChatModel if key == "rule_based" else MockChatModel
        return cls(agent_id=agent_id, model_name=model_name)
    if key == "groq":
        from langchain_groq import ChatGroq

        kwargs: dict[str, Any] = {}
        if model_name.startswith("openai/gpt-oss"):
            kwargs["reasoning_effort"] = "low"
        elif "qwen3" in model_name:
            kwargs["reasoning_format"] = "hidden"
        return ChatGroq(
            model=model_name,
            temperature=temperature,
            max_tokens=max_tokens,
            max_retries=6,  # honours retry-after on 429 (8K tokens/minute tier)
            timeout=180,
            api_key=info.api_key,
            model_kwargs={"response_format": {"type": "json_object"}} if json_mode else {},
            **kwargs,
        )
    if key == "gemini":
        from langchain_google_genai import ChatGoogleGenerativeAI

        kwargs = {"response_mime_type": "application/json"} if json_mode else {}
        return ChatGoogleGenerativeAI(
            model=model_name,
            temperature=temperature,
            max_output_tokens=max_tokens,
            max_retries=6,
            timeout=180,
            google_api_key=info.api_key,
            **kwargs,
        )
    if key == "nvidia":
        from langchain_nvidia_ai_endpoints import ChatNVIDIA

        keys = [os.getenv(v) for v in info.env_vars if os.getenv(v)]
        models = [ChatNVIDIA(model=model_name, temperature=temperature, max_tokens=max_tokens, api_key=k) for k in keys]
        # The secondary key takes over when the primary is rejected or rate limited.
        return models[0].with_fallbacks(models[1:]) if len(models) > 1 else models[0]
    if key == "ollama":
        from langchain_ollama import ChatOllama

        return ChatOllama(
            model=model_name,
            base_url=OLLAMA_BASE_URL,
            temperature=temperature,
            num_predict=max_tokens,
            num_ctx=int(os.getenv("OLLAMA_NUM_CTX", "8192")),  # fits spec + schema + input; larger needs more RAM
            format="json" if json_mode else None,
            client_kwargs={"timeout": 600},
        )
    raise ValueError(key)


# ---------------------------------------------------------------------------
# model catalogue
# ---------------------------------------------------------------------------
@lru_cache(maxsize=4)
def _ollama_up(_bucket: int) -> bool:
    import httpx

    try:
        return httpx.get(f"{OLLAMA_BASE_URL}/api/tags", timeout=1.5).status_code == 200
    except Exception:
        return False


def is_chat_model(provider: str, model: str) -> bool:
    return not any(x in model.lower() for x in _NON_CHAT.get(provider, ()))


@lru_cache(maxsize=16)
def _live_catalogue(key: str, _bucket: int) -> tuple[str, ...]:
    """Every model id the provider reports (chat and non-chat)."""
    import httpx

    info = PROVIDERS[key]
    if info.kind == "baseline" or not info.available:
        return info.suggested_models
    try:
        if key == "groq":
            from groq import Groq

            return tuple(sorted(m.id for m in Groq(api_key=info.api_key, max_retries=1, timeout=15).models.list().data))
        if key == "gemini":
            from google import genai

            client = genai.Client(api_key=info.api_key)
            return tuple(sorted(
                m.name.removeprefix("models/") for m in client.models.list()
                if "generateContent" in (getattr(m, "supported_actions", None) or ["generateContent"]) or "embed" in m.name
            ))
        if key == "nvidia":
            r = httpx.get("https://integrate.api.nvidia.com/v1/models", headers={"Authorization": f"Bearer {info.api_key}"}, timeout=20)
            r.raise_for_status()
            return tuple(sorted(d["id"] for d in r.json().get("data", [])))
        if key == "ollama":
            r = httpx.get(f"{OLLAMA_BASE_URL}/api/tags", timeout=5)
            r.raise_for_status()
            return tuple(sorted(m["name"] for m in r.json().get("models", [])))
    except Exception:
        return info.suggested_models
    return info.suggested_models


def catalogue(provider: str, live: bool = True) -> list[dict[str, Any]]:
    """All models of a provider with a flag telling whether agents can use them."""
    info = get_provider(provider)
    ids = _live_catalogue(info.key, int(time.time() // 900)) if live else info.suggested_models
    return [{"model": m, "chat": is_chat_model(info.key, m), "default": m == info.model} for m in ids]


def list_models(provider: str, live: bool = True) -> list[str]:
    """Chat models an agent can run on, default first."""
    info = get_provider(provider)
    models = [m["model"] for m in catalogue(info.key, live) if m["chat"]] if live else list(info.suggested_models)
    if info.model in models:
        models.remove(info.model)
    return [info.model] + models


def provider_status(live: bool = False) -> list[dict[str, Any]]:
    return [
        {
            "provider": p.key,
            "name": p.display_name,
            "kind": p.kind,
            "description": p.description,
            "available": p.available,
            "env_vars": list(p.env_vars),
            "setup_hint": p.setup_hint,
            "default_model": p.model,
            "models": list_models(p.key, live=live) if p.available else list(p.suggested_models),
        }
        for p in PROVIDERS.values()
    ]


def message_text(message: Any) -> str:
    """Extract plain text from a LangChain AIMessage (string or content parts)."""
    content = getattr(message, "content", message)
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for part in content:
            if isinstance(part, str):
                parts.append(part)
            elif isinstance(part, dict) and part.get("type") == "text":
                parts.append(part.get("text", ""))
        return "".join(parts)
    return str(content)
