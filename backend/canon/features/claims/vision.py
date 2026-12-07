"""Reading a screenshot of a passage and its footnote: only with a provider that can see images."""
from __future__ import annotations

import base64

from fastapi import HTTPException
from sqlalchemy.orm import Session

from ... import demo
from ...integrations import config, http
from ...llm import PRICES, get_provider, parse_json
from ...models import AIRun

PROMPT = ("Transcribe this screenshot of a scholarly passage. Return JSON only: {\"passage\": \"the body text, with quoted "
          "words in double quotes\", \"footnote\": \"the text of the footnote, or an empty string\"}. Do not add words that "
          "are not on the page.")
NO_VISION = ("Reading screenshots needs a model that can see images: use Claude, or set CANON_VISION_MODEL to a vision "
             "model in Ollama. For now, paste the text instead.")
TYPES = {"image/png", "image/jpeg"}


def can_read_images() -> bool:
    if demo.is_demo():
        return False
    p = get_provider()
    return p.name == "anthropic" or (p.name == "ollama" and bool(config.get("CANON_VISION_MODEL")))


def _anthropic(prov, data: bytes, media: str):
    resp = prov.client.messages.create(model=prov.model, max_tokens=1500, messages=[{"role": "user", "content": [
        {"type": "image", "source": {"type": "base64", "media_type": media, "data": base64.b64encode(data).decode()}},
        {"type": "text", "text": PROMPT}]}])
    text = "".join(b.text for b in resp.content if b.type == "text")
    return text, prov.model, resp.usage.input_tokens, resp.usage.output_tokens


def _ollama(prov, data: bytes, media: str):
    model = config.get("CANON_VISION_MODEL")
    r = http.request("ollama", "POST", f"{prov.url}/api/chat", json_body={
        "model": model, "stream": False, "messages": [{"role": "user", "content": PROMPT,
                                                        "images": [base64.b64encode(data).decode()]}],
        "options": {"temperature": 0}}, cache=False, min_interval=0, timeout=600.0, retries=1, local=True)
    d = r.json() or {}
    return (d.get("message") or {}).get("content") or "", model, int(d.get("prompt_eval_count") or 0), int(d.get("eval_count") or 0)


def transcribe(db: Session, data: bytes, media: str) -> dict:
    if media not in TYPES:
        raise HTTPException(400, "upload a PNG or JPEG screenshot, or paste the text instead")
    if not can_read_images():
        raise HTTPException(400, NO_VISION)
    prov = get_provider()
    try:
        text, model, tin, tout = (_anthropic if prov.name == "anthropic" else _ollama)(prov, data, media)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(400, f"The model could not read the image ({str(e)[:160]}). Paste the text instead.")
    pin, pout = PRICES.get(model, (0.0, 0.0))
    cost = (tin * pin + tout * pout) / 1_000_000
    db.add(AIRun(provider=prov.name, model=model, purpose="claims.transcribe", input_tokens=tin, output_tokens=tout, cost_usd=cost))
    try:
        d = parse_json(text)
        passage, footnote = str(d.get("passage", "")), str(d.get("footnote", ""))
    except Exception:
        passage, footnote = text.strip(), ""
    return {"passage": passage, "footnote": footnote, "ai": {"method": "llm", "provider": prov.name, "model": model,
                                                              "cost_usd": round(cost, 5), "note": "transcribed from the image"}}
