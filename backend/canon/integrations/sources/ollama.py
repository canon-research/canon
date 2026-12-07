"""Ollama (https://ollama.com): run open-weight language models on your own machine. Optional and free.

Install it, then `ollama pull llama3.1:8b`. Canon uses it for the optional LLM check of extracted citations
(Integrations page or CANON_LLM_PROVIDER=ollama). Nothing leaves your machine.
"""
from __future__ import annotations

from ... import llm
from .. import config
from ..base import SettingSpec, Source


class Ollama(Source):
    name = "ollama"
    label = "Ollama (local LLM)"
    description = "Local language models for the optional LLM pass. Free, private, works offline."
    homepage = "https://ollama.com"
    capabilities = ("llm",)
    settings = (
        SettingSpec("OLLAMA_URL", "Ollama URL", help=f"Default {llm.OLLAMA_DEFAULT_URL}. Setting it (or the model) turns Ollama on."),
        SettingSpec("OLLAMA_MODEL", "Model", help=f"Default {llm.OLLAMA_DEFAULT_MODEL}. Pull it first: ollama pull <model>."),
        SettingSpec("OLLAMA_MODEL_BULK", "Model for bulk checks", help="Defaults to the model above; use a smaller one for speed."),
        SettingSpec("CANON_LLM_PROVIDER", "Active LLM provider",
                    help="anthropic, ollama, openai_compat or none. Empty: Anthropic if its key is set, else Ollama if configured."),
        SettingSpec("CANON_EMBED_PROVIDER", "Embeddings for semantic search",
                    help="hash (built in, default), ollama or openai_compat. Ollama: ollama pull nomic-embed-text."),
        SettingSpec("OLLAMA_EMBED_MODEL", "Embedding model", help="Default nomic-embed-text."),
    )
    min_interval = 0
    local = True

    def configured(self) -> bool:
        return bool(config.get("OLLAMA_URL") or config.get("OLLAMA_MODEL"))

    def check(self) -> dict:
        """List the models the server has (GET /api/tags)."""
        url = (config.get("OLLAMA_URL") or llm.OLLAMA_DEFAULT_URL).rstrip("/")
        d = self.get_json(f"{url}/api/tags", cache=False, retries=0, timeout=5) or {}
        models = [m.get("name") for m in d.get("models") or []]
        return {"ok": True, "models": models}


SOURCE = Ollama()
