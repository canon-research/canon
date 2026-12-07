"""Any OpenAI-compatible local server: LM Studio, llama.cpp server, vLLM, LocalAI. Optional and free.

Set OPENAI_COMPAT_URL (e.g. http://localhost:1234/v1) and OPENAI_COMPAT_MODEL, then CANON_LLM_PROVIDER=openai_compat.
"""
from __future__ import annotations

from .. import config
from ..base import SettingSpec, Source


class OpenAICompat(Source):
    name = "openai_compat"
    label = "OpenAI-compatible server (local LLM)"
    description = "LM Studio, llama.cpp server, vLLM or LocalAI as the LLM for the optional extraction pass."
    homepage = "https://platform.openai.com/docs/api-reference/chat"
    capabilities = ("llm",)
    settings = (
        SettingSpec("OPENAI_COMPAT_URL", "Base URL", help="e.g. http://localhost:1234/v1"),
        SettingSpec("OPENAI_COMPAT_MODEL", "Model name", help="As the server lists it."),
        SettingSpec("OPENAI_COMPAT_EMBED_MODEL", "Embedding model (optional)",
                    help="Used for semantic search when CANON_EMBED_PROVIDER=openai_compat."),
        SettingSpec("OPENAI_COMPAT_API_KEY", "API key (optional)", secret=True, help="Only if the server requires one."),
    )
    min_interval = 0
    local = True

    def configured(self) -> bool:
        return bool(config.get("OPENAI_COMPAT_URL"))

    def check(self) -> dict:
        """List the models the server has (GET {url}/models)."""
        key = config.get("OPENAI_COMPAT_API_KEY")
        d = self.get_json(f"{config.get('OPENAI_COMPAT_URL').rstrip('/')}/models", cache=False, retries=0, timeout=5,
                          headers={"Authorization": f"Bearer {key}"} if key else None) or {}
        return {"ok": True, "models": [m.get("id") for m in d.get("data") or []]}


SOURCE = OpenAICompat()
