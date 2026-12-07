"""Similarity clusters, the 2-D map and the thinker voice matrix."""
from __future__ import annotations

import math
from collections import Counter

import numpy as np
from sqlalchemy.orm import Session

from ... import embed
from ..projects import Project
from . import index
from .textutil import doc_terms, name_words, slugify

MAX_POINTS = 3000


def default_k(n: int) -> int:
    return max(2, min(12, round(math.sqrt(max(n, 1) / 2))))


def pca2(m: np.ndarray) -> np.ndarray:
    """First two principal components via SVD, scaled to [-1, 1]."""
    if len(m) == 0:
        return np.zeros((0, 2))
    if len(m) == 1:
        return np.zeros((1, 2))
    x = m - m.mean(axis=0)
    u, s, _ = np.linalg.svd(x, full_matrices=False)
    xy = u[:, :2] * s[:2]
    if xy.shape[1] < 2:
        xy = np.hstack([xy, np.zeros((len(xy), 1))])
    scale = np.abs(xy).max() or 1.0
    return xy / scale


def label_clusters(texts: list[str], labels: np.ndarray, k: int, top: int = 5) -> dict[int, list[str]]:
    """Distinguishing terms of each cluster: term frequency inside the cluster times idf across the whole set."""
    names = name_words(texts)
    docs = [doc_terms(t, names) for t in texts]
    n = len(docs)
    df: Counter = Counter()
    for d in docs:
        df.update(d.keys())
    out: dict[int, list[str]] = {}
    for c in range(k):
        idx = [i for i in range(n) if labels[i] == c]
        tf: Counter = Counter()
        cdf: Counter = Counter()
        for i in idx:
            tf.update(docs[i])
            cdf.update(docs[i].keys())
        rows = []
        need = 2 if len(idx) >= 3 else 1
        for t, cnt in tf.items():
            if cdf[t] < need:
                continue
            share = cdf[t] / max(df[t], 1)  # how much of this term's use sits in this cluster
            rows.append((cnt * math.log((n + 1) / (df[t] + 0.5)) * (0.4 + share) * (1.3 if " " in t else 1.0), t))
        rows.sort(key=lambda r: (-r[0], r[1]))
        picked: list[str] = []
        for _, t in rows:
            if any(t in p or p in t for p in picked):
                continue
            picked.append(t)
            if len(picked) >= top:
                break
        out[c] = picked
    return out


def clusters(db: Session, project: Project, level: str = "works", k: int | None = None) -> dict:
    index.ensure_indexed(db, project)
    units = index.load_units(db, project)
    thinkers = {}
    for r in units.rows:
        thinkers[r["thinker_id"]] = r["thinker"]
    base = {"level": level, "model": embed.info(), "thinkers": [{"id": i, "name": n} for i, n in sorted(thinkers.items())]}
    if level == "works":
        wv = index.work_vectors(units)
        meta = {}
        texts: dict[int, list[str]] = {}
        for r in units.rows:
            meta.setdefault(r["work_id"], {"id": r["work_id"], "title": r["work"], "year": r["year"], "thinker_id": r["thinker_id"],
                                           "thinker": r["thinker"], "kind": r["kind"]})
            texts.setdefault(r["work_id"], []).append(r["text"])
        ids = list(wv)
        items = [{**meta[i], "text": " ".join(texts[i])} for i in ids]
        mat = np.vstack([wv[i] for i in ids]) if ids else np.zeros((0, 1), dtype=np.float32)
    else:
        rows = units.rows
        if len(rows) > MAX_POINTS:
            step = len(rows) / MAX_POINTS
            keep = sorted({int(i * step) for i in range(MAX_POINTS)})
            rows = [rows[i] for i in keep]
            mat = units.matrix[keep]
            base["sampled"] = {"shown": len(rows), "of": len(units.rows)}
        else:
            mat = units.matrix
        items = [{"id": r["id"], "title": r["work"], "work_id": r["work_id"], "year": r["year"], "thinker_id": r["thinker_id"],
                  "thinker": r["thinker"], "kind": r["kind"], "page": r["page"], "printed_page": r["printed_page"],
                  "text": r["text"]} for r in rows]
    n = len(items)
    if n < 2:
        return {**base, "k": n, "clusters": [], "points": []}
    k = max(1, min(k or default_k(n), n))
    labels = embed.kmeans(mat, k)
    terms = label_clusters([i["text"] for i in items], labels, k)
    xy = pca2(mat)
    out_clusters = []
    order = sorted(range(k), key=lambda c: -int((labels == c).sum()))
    renum = {c: j for j, c in enumerate(order)}
    for c in order:
        idx = [i for i in range(n) if labels[i] == c]
        if not idx:
            continue
        cen = mat[idx].mean(axis=0)
        cen = cen / (np.linalg.norm(cen) or 1)
        comp = Counter(items[i]["thinker_id"] for i in idx)
        sims = mat[idx] @ cen
        members = [i for _, i in sorted(zip(-sims, idx))]  # most central first
        out_clusters.append({
            "id": renum[c], "label": ", ".join(terms[c][:3]) or f"cluster {renum[c] + 1}", "terms": terms[c], "size": len(idx),
            "cohesion": round(float(sims.mean()), 3),
            "composition": [{"thinker_id": t, "name": thinkers[t], "n": n_} for t, n_ in comp.most_common()],
            "cross_thinker": len(comp) > 1,
            "members": [{k_: v for k_, v in items[i].items() if k_ != "text"} | (
                {"snippet": items[i]["text"][:240]} if level != "works" else {}) for i in members[:40]],
            "more": max(0, len(idx) - 40)})
    points = [{"id": items[i]["id"], "x": round(float(xy[i, 0]), 4), "y": round(float(xy[i, 1]), 4), "cluster": renum[int(labels[i])],
               "thinker_id": items[i]["thinker_id"], "label": items[i]["title"], "year": items[i]["year"],
               "page": items[i].get("page")} for i in range(n)]
    return {**base, "k": len(out_clusters), "default_k": default_k(n), "clusters": out_clusters, "points": points}


def voices(db: Session, project: Project) -> dict:
    index.ensure_indexed(db, project)
    units = index.load_units(db, project)
    vv = index.voice_vectors(db, project)
    names = {r["thinker_id"]: r["thinker"] for r in units.rows}
    ids = sorted(vv, key=lambda t: names.get(t, ""))
    m = np.vstack([vv[t] for t in ids]) if ids else np.zeros((0, 1))
    sim = m @ m.T if len(ids) else np.zeros((0, 0))
    nearest = {}
    for a, t in enumerate(ids):
        order = [b for b in np.argsort(-sim[a]) if b != a]
        nearest[t] = [{"thinker_id": ids[b], "name": names[ids[b]], "score": round(float(sim[a, b]), 3)} for b in order[:3]]
    return {"model": embed.info(), "thinkers": [{"id": t, "name": names[t]} for t in ids],
            "matrix": [[round(float(x), 3) for x in row] for row in sim], "nearest": nearest}


def slug(t: str) -> str:
    return slugify(t)
