"""One door for every AI step in Canon (DESIGN.md §6).

    res = ai.run(db, "engagement.classify", SYSTEM, prompt, as_json=True, fallback=lambda: heuristic(...))

- Uses whatever provider is configured (Claude, Ollama, any OpenAI-compatible local server). See llm.py.
- With no provider, in the demo, or when the call fails, `fallback()` runs instead (a rule-based answer), so every
  feature still works without paid keys. Results say which path produced them (`method`: "llm" or "heuristic").
- Every LLM call is logged in ai_runs with tokens and cost. `Budget` enforces a spending cap before each call.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from sqlalchemy.orm import Session

from . import demo
from .llm import PRICES, get_provider, parse_json
from .models import AIRun


class AIUnavailable(RuntimeError):
    pass


class BudgetExceeded(RuntimeError):
    pass


@dataclass
class Budget:
    """Spending cap for a batch of AI work (e.g. a cohort run). spent_usd grows as calls complete."""
    cap_usd: float
    spent_usd: float = 0.0
    calls: int = 0

    def check(self, estimate: float):
        if self.spent_usd + estimate > self.cap_usd + 1e-9:
            raise BudgetExceeded(f"spending cap ${self.cap_usd:.2f} reached (spent ${self.spent_usd:.2f}, "
                                 f"next step ≈ ${estimate:.2f})")

    def add(self, cost: float):
        self.spent_usd += cost
        self.calls += 1


@dataclass
class AIResult:
    text: str | None
    data: Any
    method: str  # "llm" | "heuristic"
    provider: str
    model: str | None
    cost_usd: float = 0.0
    note: str = ""
    extra: dict = field(default_factory=dict)

    @property
    def label(self) -> str:
        return f"{self.provider}:{self.model}" if self.method == "llm" else "heuristic"

    def as_dict(self) -> dict:
        return {"method": self.method, "provider": self.provider, "model": self.model,
                "cost_usd": round(self.cost_usd, 5), "note": self.note}


def available() -> bool:
    return not demo.is_demo() and get_provider().available()


def status() -> dict:
    if demo.is_demo():
        return {"provider": "none", "model": None, "bulk_model": None, "available": False, "free": True}
    p = get_provider()
    return {"provider": p.name, "model": p.model, "bulk_model": p.bulk_model, "available": p.available(),
            "free": p.name != "anthropic"}


def estimate(prompt: str, max_tokens: int = 1000, bulk: bool = True) -> float:
    """Rough cost of one call before making it (≈4 characters per token; assumes half of max_tokens comes back)."""
    p = get_provider()
    if not p.available() or p.name != "anthropic":
        return 0.0
    model = p.bulk_model if bulk else p.model
    pin, pout = PRICES.get(model or "", (0.0, 0.0))
    return (len(prompt) / 4 * pin + max_tokens / 2 * pout) / 1_000_000


def run(db: Session, purpose: str, system: str, prompt: str, *, bulk: bool = True, as_json: bool = False,
        fallback: Callable[[], Any] | None = None, budget: Budget | None = None, max_tokens: int = 1500,
        work_id: int | None = None, use_llm: bool = True) -> AIResult:
    """Run one AI step. Returns the parsed JSON in `.data` when as_json, else the text in both fields."""
    def _fallback(note: str) -> AIResult:
        if fallback is None:
            raise AIUnavailable(note)
        val = fallback()
        return AIResult(text=val if isinstance(val, str) else None, data=val, method="heuristic",
                        provider="none", model=None, note=note)

    if not use_llm:
        return _fallback("rule-based (AI not requested)")
    if demo.is_demo():
        return _fallback("AI is switched off in the demo")
    prov = get_provider()
    if not prov.available():
        return _fallback("no AI provider configured — connect Claude or a local model (Ollama) for AI judgments")
    if budget is not None:
        budget.check(estimate(system + prompt, max_tokens, bulk))
    try:
        out = prov.complete(system, prompt, bulk=bulk, max_tokens=max_tokens)
    except Exception as e:  # network down, model missing, refusal…
        if fallback is None:
            raise AIUnavailable(f"AI call failed: {e}") from e
        return _fallback(f"AI call failed ({str(e)[:160]}); used the rule-based answer")
    db.add(AIRun(provider=prov.name, model=out.model, purpose=purpose[:80], input_tokens=out.input_tokens,
                 output_tokens=out.output_tokens, cost_usd=out.cost_usd, work_id=work_id))
    db.flush()
    if budget is not None:
        budget.add(out.cost_usd)
    data: Any = out.text
    if as_json:
        try:
            data = parse_json(out.text)
        except Exception:
            if fallback is None:
                raise AIUnavailable("the model did not return valid JSON")
            r = _fallback("the model's answer was not valid JSON; used the rule-based answer")
            r.cost_usd = out.cost_usd
            return r
    return AIResult(text=out.text, data=data, method="llm", provider=prov.name, model=out.model, cost_usd=out.cost_usd)
