"""Claude (Anthropic): AI judgments for engagement, essays, memos, cohorts and claim checks. Optional and paid per use.

Paste an API key from https://console.anthropic.com on the Settings page (or set ANTHROPIC_API_KEY). Every AI run
logs its tokens and cost, and long runs ask for a spending cap. Requires the `anthropic` package (the installer
includes it; from source: pip install -e ".[llm]").
"""
from __future__ import annotations

from .. import config
from ..base import SettingSpec, Source


class Anthropic(Source):
    name = "anthropic"
    label = "Claude (Anthropic)"
    description = "AI judgments and writing help from Claude. Paid per use; every run shows its cost."
    homepage = "https://console.anthropic.com"
    capabilities = ("llm",)
    settings = (
        SettingSpec("ANTHROPIC_API_KEY", "API key", secret=True, help="From console.anthropic.com → API keys."),
        SettingSpec("CANON_LLM_MODEL", "Model for judgment and writing", help="Default claude-opus-5-5."),
        SettingSpec("CANON_LLM_MODEL_BULK", "Model for bulk checks", help="Default claude-haiku-5-5 (cheap and fast)."),
    )
    needs_key = True
    key_setting = "ANTHROPIC_API_KEY"
    min_interval = 0

    def configured(self) -> bool:
        return bool(config.get("ANTHROPIC_API_KEY"))

    def check(self) -> dict:
        try:
            import anthropic
        except ImportError:
            return {"ok": False, "error": "the anthropic package is not installed (pip install anthropic)"}
        if not config.get("ANTHROPIC_API_KEY"):
            return {"ok": False, "error": "no API key"}
        if config.offline():
            return {"ok": False, "error": "offline mode is on"}
        client = anthropic.Anthropic(api_key=config.get("ANTHROPIC_API_KEY"))
        models = [m.id for m in client.models.list(limit=20)]
        return {"ok": True, "models": models}


SOURCE = Anthropic()
