"""Embeddings for the semantic layer (DESIGN.md §3.9): passages, works, thinkers, hypotheses, outside papers.

Providers (setting CANON_EMBED_PROVIDER):
  hash           built in, free, offline: hashed word and word-pair features (lexical, not deep semantics). Default.
  ollama         Ollama /api/embed with OLLAMA_EMBED_MODEL (default nomic-embed-text). Free, local, semantic.
  openai_compat  POST {OPENAI_COMPAT_URL}/embeddings with OPENAI_COMPAT_EMBED_MODEL.
Vectors are stored per (kind, ref_id, model), so switching provider re-embeds lazily and never mixes spaces.
"""
from __future__ import annotations

import hashlib
import math
import re
from datetime import datetime, timezone

import numpy as np
from sqlalchemy import DateTime, Integer, LargeBinary, String, UniqueConstraint, delete, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from .db import Base
from .integrations import config, http


class Embedding(Base):
    __tablename__ = "embeddings"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(20), index=True)  # chunk | work | thinker | passage | paper | text
    ref_id: Mapped[int] = mapped_column(Integer, index=True)
    model: Mapped[str] = mapped_column(String(80))
    dim: Mapped[int] = mapped_column(Integer)
    digest: Mapped[str] = mapped_column(String(16), default="")  # hash of the embedded text, to detect edits
    vec: Mapped[bytes] = mapped_column(LargeBinary)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    __table_args__ = (UniqueConstraint("kind", "ref_id", "model"),)


STOP = set("""a an and are as at be been but by for from had has have he her his i if in into is it its of on or our
she so than that the their them then there these they this to was we were what when which who will with would not
no can may also more most such only other one two all any each both between over under after before about upon
""".split())
WORD = re.compile(r"[^\W\d_]{2,}", re.U)


def tokens(text: str) -> list[str]:
    return [w for w in (m.group(0).lower() for m in WORD.finditer(text or "")) if w not in STOP]


class HashEmbedder:
    name = "hash-768"
    dim = 768

    def embed(self, texts: list[str]) -> np.ndarray:
        out = np.zeros((len(texts), self.dim), dtype=np.float32)
        for i, t in enumerate(texts):
            toks = tokens(t)
            feats: dict[str, int] = {}
            for w in toks:
                stem = w[:7]  # crude stemming: "markets"/"market", "embedded"/"embeddedness"
                feats[stem] = feats.get(stem, 0) + 1
            for a, b in zip(toks, toks[1:]):
                k = a[:7] + " " + b[:7]
                feats[k] = feats.get(k, 0) + 1
            for f, n in feats.items():
                h = hashlib.blake2b(f.encode(), digest_size=8).digest()
                idx = int.from_bytes(h[:4], "little") % self.dim
                sign = 1.0 if h[4] & 1 else -1.0
                out[i, idx] += sign * (1.0 + math.log(n)) * (1.4 if " " in f else 1.0)
        return _normalize(out)


class OllamaEmbedder:
    def __init__(self):
        self.url = (config.get("OLLAMA_URL") or "http://localhost:11434").rstrip("/")
        self.model = config.get("OLLAMA_EMBED_MODEL") or "nomic-embed-text"
        self.name = f"ollama:{self.model}"

    def embed(self, texts: list[str]) -> np.ndarray:
        r = http.request("ollama", "POST", f"{self.url}/api/embed", json_body={"model": self.model, "input": texts},
                         cache=False, min_interval=0, timeout=600.0, retries=1, local=True)
        return _normalize(np.asarray((r.json() or {}).get("embeddings") or [], dtype=np.float32))


class OpenAICompatEmbedder:
    def __init__(self):
        self.url = config.get("OPENAI_COMPAT_URL").strip().rstrip("/")
        self.model = config.get("OPENAI_COMPAT_EMBED_MODEL") or ""
        self.key = config.get("OPENAI_COMPAT_API_KEY")
        self.name = f"openai_compat:{self.model}"

    def embed(self, texts: list[str]) -> np.ndarray:
        headers = {"Authorization": f"Bearer {self.key}"} if self.key else {}
        r = http.request("openai_compat", "POST", f"{self.url}/embeddings", headers=headers,
                         json_body={"model": self.model, "input": texts}, cache=False, min_interval=0, timeout=600.0,
                         retries=1, local=True)
        data = sorted((r.json() or {}).get("data") or [], key=lambda d: d.get("index", 0))
        return _normalize(np.asarray([d["embedding"] for d in data], dtype=np.float32))


def _normalize(m: np.ndarray) -> np.ndarray:
    if m.size == 0:
        return m
    n = np.linalg.norm(m, axis=1, keepdims=True)
    n[n == 0] = 1.0
    return (m / n).astype(np.float32)


_HASH = HashEmbedder()


def embedder():
    from . import demo

    choice = (config.get("CANON_EMBED_PROVIDER") or "hash").strip().lower()
    if demo.is_demo():
        return _HASH
    if choice == "ollama":
        return OllamaEmbedder()
    if choice == "openai_compat" and config.get("OPENAI_COMPAT_URL") and config.get("OPENAI_COMPAT_EMBED_MODEL"):
        return OpenAICompatEmbedder()
    return _HASH


def info() -> dict:
    e = embedder()
    return {"model": e.name, "semantic": e is not _HASH,
            "note": "" if e is not _HASH else "Built-in lexical vectors. For deeper semantic matching run Ollama with "
                                               "nomic-embed-text and set CANON_EMBED_PROVIDER=ollama."}


def embed_texts(texts: list[str], emb=None) -> np.ndarray:
    emb = emb or embedder()
    if not texts:
        return np.zeros((0, getattr(emb, "dim", 1)), dtype=np.float32)
    try:
        return emb.embed([t[:8000] for t in texts])
    except Exception:
        if emb is _HASH:
            raise
        return _HASH.embed(texts)  # local model down: degrade, never fail


def _digest(text: str) -> str:
    return hashlib.blake2b((text or "").encode(), digest_size=8).hexdigest()


def ensure(db: Session, kind: str, items: list[tuple[int, str]], batch: int = 64) -> dict[int, np.ndarray]:
    """Vectors for (ref_id, text) items, computing and storing any that are missing or stale."""
    emb = embedder()
    have = {e.ref_id: e for e in db.scalars(select(Embedding).where(
        Embedding.kind == kind, Embedding.model == emb.name, Embedding.ref_id.in_([i for i, _ in items])))} if items else {}
    out: dict[int, np.ndarray] = {}
    todo = []
    for rid, text in items:
        e = have.get(rid)
        if e is not None and e.digest == _digest(text):
            out[rid] = np.frombuffer(e.vec, dtype=np.float32)
        else:
            todo.append((rid, text))
    for i in range(0, len(todo), batch):
        part = todo[i:i + batch]
        vecs = embed_texts([t for _, t in part], emb)
        name = emb.name if vecs.shape[1] != _HASH.dim or emb is _HASH else _HASH.name
        for (rid, text), v in zip(part, vecs):
            e = have.get(rid)
            if e is None:
                e = Embedding(kind=kind, ref_id=rid, model=name)
                db.add(e)
            e.dim, e.vec, e.digest = len(v), v.astype(np.float32).tobytes(), _digest(text)
            out[rid] = v
    db.flush()
    return out


def forget(db: Session, kind: str, ref_ids: list[int]):
    db.execute(delete(Embedding).where(Embedding.kind == kind, Embedding.ref_id.in_(ref_ids)))


def query_vec(text: str) -> np.ndarray:
    return embed_texts([text])[0]


def rank(query: np.ndarray, vectors: dict[int, np.ndarray], k: int = 20) -> list[tuple[int, float]]:
    """Top-k ids by cosine similarity (vectors are unit length)."""
    if not vectors:
        return []
    ids = list(vectors)
    m = np.vstack([vectors[i] for i in ids])
    if m.shape[1] != query.shape[0]:
        return []
    sims = m @ query
    order = np.argsort(-sims)[:k]
    return [(ids[j], float(sims[j])) for j in order]


def kmeans(vectors: np.ndarray, k: int, iters: int = 25, seed: int = 7) -> np.ndarray:
    """Spherical k-means: cluster labels for unit vectors (deterministic)."""
    n = len(vectors)
    k = max(1, min(k, n))
    rng = np.random.default_rng(seed)
    # k-means++ style seeding on cosine distance
    centers = [vectors[rng.integers(n)]]
    for _ in range(1, k):
        d = 1 - np.max(np.vstack(centers) @ vectors.T, axis=0)
        d = np.clip(d, 0, None)
        p = d / d.sum() if d.sum() > 0 else None
        centers.append(vectors[rng.choice(n, p=p)])
    c = np.vstack(centers)
    labels = np.zeros(n, dtype=int)
    for _ in range(iters):
        new = np.argmax(vectors @ c.T, axis=1)
        if (new == labels).all() and _ > 0:
            break
        labels = new
        for j in range(k):
            members = vectors[labels == j]
            if len(members):
                v = members.sum(axis=0)
                c[j] = v / (np.linalg.norm(v) or 1)
    return labels
