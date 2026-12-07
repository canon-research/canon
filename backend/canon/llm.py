"""LLM provider abstraction (DESIGN.md §4 "AI Service Layer").

Every call is logged to ai_runs with model, tokens and cost, so the UI can show what AI work cost.
Providers: "anthropic" (default when ANTHROPIC_API_KEY is set or an `ant auth login` profile exists), "ollama",
"openai_compat" (LM Studio, llama.cpp server, vLLM, LocalAI) and "none". Local providers cost nothing and keep
working under CANON_OFFLINE. Settings come from the environment or the saved settings (Integrations page).

Environment:
  CANON_LLM_PROVIDER     anthropic | ollama | openai_compat | none
                         (unset: anthropic if the SDK is installed and a key is set, else ollama if OLLAMA_URL or
                          OLLAMA_MODEL is set, else a running local Ollama with a chat model pulled, else none)
  OLLAMA_URL             default http://localhost:11434
  OLLAMA_MODEL           default llama3.1:8b          OLLAMA_MODEL_BULK  default: OLLAMA_MODEL
  OPENAI_COMPAT_URL      e.g. http://localhost:1234/v1   OPENAI_COMPAT_MODEL   OPENAI_COMPAT_API_KEY (optional)
  CANON_LLM_MODEL        model for judgment work      (default: claude-opus-5-5)
  CANON_LLM_MODEL_BULK   model for bulk/mechanical    (default: claude-haiku-5-5), used for extraction checks
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass

from .integrations import config, http

PRICES = {  # USD per million tokens (input, output)
    "claude-opus-5-5": (4.0, 20.0),
    "claude-sonnet-5-5": (2.0, 10.0),
    "claude-haiku-5-5": (0.10, 0.50),
}


@dataclass
class Completion:
    text: str
    model: str
    input_tokens: int
    output_tokens: int

    @property
    def cost_usd(self) -> float:
        pin, pout = PRICES.get(self.model, (0.0, 0.0))
        return (self.input_tokens * pin + self.output_tokens * pout) / 1_000_000


class Provider:
    name = "none"
    model: str | None = None
    bulk_model: str | None = None

    def available(self) -> bool:
        return False

    def complete(self, system: str, prompt: str, bulk: bool = True, max_tokens: int = 4000) -> Completion:
        raise RuntimeError("No LLM provider configured. Set ANTHROPIC_API_KEY (or run `ant auth login`), "
                           "or point Canon at a local model with OLLAMA_URL / OPENAI_COMPAT_URL.")


class AnthropicProvider(Provider):
    name = "anthropic"

    def __init__(self):
        import anthropic

        key = config.get("ANTHROPIC_API_KEY")  # environment first, then the key saved on the Settings page
        self.client = anthropic.Anthropic(api_key=key) if key else anthropic.Anthropic()
        self.model = config.get("CANON_LLM_MODEL", "claude-opus-5-5")
        self.bulk_model = config.get("CANON_LLM_MODEL_BULK", "claude-haiku-5-5")

    def available(self) -> bool:
        return True

    def complete(self, system: str, prompt: str, bulk: bool = True, max_tokens: int = 4000) -> Completion:
        model = self.bulk_model if bulk else self.model
        resp = self.client.messages.create(
            model=model,
            max_tokens=max_tokens,
            system=system,
            output_config={"effort": "low" if bulk else "medium"},
            messages=[{"role": "user", "content": prompt}],
        )
        if resp.stop_reason == "refusal":
            raise RuntimeError("model declined the request")
        text = "".join(b.text for b in resp.content if b.type == "text")
        return Completion(text, model, resp.usage.input_tokens, resp.usage.output_tokens)


OLLAMA_DEFAULT_URL = "http://localhost:11434"
OLLAMA_DEFAULT_MODEL = "llama3.1:8b"
LOCAL_TIMEOUT = 600.0  # local models on modest hardware are slow


class OllamaProvider(Provider):
    """Ollama (https://ollama.com) via POST /api/chat with stream=false. Free: cost is always 0."""
    name = "ollama"

    def __init__(self):
        self.url = (config.get("OLLAMA_URL") or OLLAMA_DEFAULT_URL).rstrip("/")
        self.model = config.get("OLLAMA_MODEL") or OLLAMA_DEFAULT_MODEL
        self.bulk_model = config.get("OLLAMA_MODEL_BULK") or self.model

    def available(self) -> bool:
        return True

    def complete(self, system: str, prompt: str, bulk: bool = True, max_tokens: int = 4000) -> Completion:
        model = self.bulk_model if bulk else self.model
        r = http.request("ollama", "POST", f"{self.url}/api/chat", json_body={
            "model": model, "stream": False,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            "options": {"num_predict": max_tokens, "temperature": 0},
        }, cache=False, min_interval=0, timeout=LOCAL_TIMEOUT, retries=1, local=True)
        d = r.json() or {}
        text = (d.get("message") or {}).get("content") or ""
        return Completion(text, model, int(d.get("prompt_eval_count") or 0), int(d.get("eval_count") or 0))


class OpenAICompatProvider(Provider):
    """Any OpenAI-compatible server (LM Studio, llama.cpp server, vLLM, LocalAI): POST {url}/chat/completions."""
    name = "openai_compat"

    def __init__(self):
        self.url = config.get("OPENAI_COMPAT_URL").strip().rstrip("/")
        self.api_key = config.get("OPENAI_COMPAT_API_KEY")
        self.model = config.get("OPENAI_COMPAT_MODEL") or None
        self.bulk_model = self.model

    def available(self) -> bool:
        return bool(self.url and self.model)

    def complete(self, system: str, prompt: str, bulk: bool = True, max_tokens: int = 4000) -> Completion:
        if not self.available():
            raise RuntimeError("OpenAI-compatible server not configured: set OPENAI_COMPAT_URL and OPENAI_COMPAT_MODEL.")
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        r = http.request("openai_compat", "POST", f"{self.url}/chat/completions", headers=headers, json_body={
            "model": self.model, "max_tokens": max_tokens, "temperature": 0, "stream": False,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
        }, cache=False, min_interval=0, timeout=LOCAL_TIMEOUT, retries=1, local=True)
        d = r.json() or {}
        choices = d.get("choices") or [{}]
        text = (choices[0].get("message") or {}).get("content") or ""
        usage = d.get("usage") or {}
        return Completion(text, d.get("model") or self.model, int(usage.get("prompt_tokens") or 0),
                          int(usage.get("completion_tokens") or 0))


_provider: Provider | None = None
_signature: tuple | None = None
_forced = False  # set_provider() pins a provider (tests) until set_provider(None)

_SETTING_KEYS = ("CANON_LLM_PROVIDER", "CANON_LLM_MODEL", "CANON_LLM_MODEL_BULK", "OLLAMA_URL", "OLLAMA_MODEL",
                 "OLLAMA_MODEL_BULK", "OPENAI_COMPAT_URL", "OPENAI_COMPAT_MODEL", "OPENAI_COMPAT_API_KEY")


def _current_signature() -> tuple:
    return tuple(config.get(k) for k in _SETTING_KEYS) + (
        bool(config.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")),)


def _build() -> Provider:
    choice = config.get("CANON_LLM_PROVIDER").strip().lower()
    if choice == "none":
        return Provider()
    if choice == "ollama":
        return OllamaProvider()
    if choice == "openai_compat":
        return OpenAICompatProvider()
    if choice in ("", "anthropic"):
        try:
            import anthropic  # noqa: F401

            if choice == "anthropic" or config.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"):
                return AnthropicProvider()
        except ImportError:
            pass
        if choice == "" and (config.get("OLLAMA_URL") or config.get("OLLAMA_MODEL")):
            return OllamaProvider()
        if choice == "":
            model = detect_local_ollama()
            if model:
                p = OllamaProvider()
                p.model = p.bulk_model = model
                return p
    return Provider()


_detected: tuple[float, str | None] = (0.0, None)


def detect_local_ollama() -> str | None:
    """Zero-setup local AI: if Ollama is running on this machine with a chat model pulled, use it.

    Checked at most once a minute, with a short timeout, so a missing Ollama costs nothing.
    Turn off with CANON_OLLAMA_AUTODETECT=0.
    """
    global _detected
    import json
    import time
    import urllib.request

    if os.environ.get("CANON_OLLAMA_AUTODETECT", "1") == "0":
        return None
    now = time.monotonic()
    if _detected[0] and now - _detected[0] < 60:
        return _detected[1]
    model = None
    try:
        with urllib.request.urlopen(OLLAMA_DEFAULT_URL + "/api/tags", timeout=0.4) as r:
            names = [m.get("name", "") for m in json.load(r).get("models", [])]
        chat = [n for n in names if n and not any(k in n.lower() for k in ("embed", "minilm", "bge-", "e5-"))]
        model = chat[0] if chat else None
    except Exception:
        model = None
    _detected = (now, model)
    return model


def get_provider() -> Provider:
    """The active provider. Rebuilt when the relevant settings change (env or saved from the UI)."""
    global _provider, _signature
    from . import demo

    if demo.is_demo():
        return Provider()  # no AI at all in the public demo
    if _forced and _provider is not None:
        return _provider
    sig = _current_signature()
    if _provider is None or sig != _signature:
        _provider, _signature = _build(), sig
    return _provider


def set_provider(p: Provider | None):
    """For tests: pin a provider, or None to go back to selection by settings."""
    global _provider, _signature, _forced
    _provider, _signature, _forced = p, None, p is not None


def parse_json(text: str):
    m = re.search(r"```(?:json)?\s*(.+?)```", text, re.S)
    body = m.group(1) if m else text
    start = min([i for i in (body.find("["), body.find("{")) if i >= 0], default=0)
    return json.loads(body[start:])
