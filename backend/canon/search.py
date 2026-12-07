"""Full-text search over held texts, page by page.

SQLite uses an FTS5 table; PostgreSQL uses a GIN index on to_tsvector('simple', text).
"""
from __future__ import annotations

import html
import re

from sqlalchemy import text as sql

START, END = "\x02", "\x03"


def ensure_search_index(engine):
    with engine.begin() as conn:
        if engine.dialect.name == "sqlite":
            conn.execute(sql("CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5("
                             "text, tokenize='unicode61 remove_diacritics 2')"))
        elif engine.dialect.name == "postgresql":
            conn.execute(sql("CREATE INDEX IF NOT EXISTS ix_chunks_fts ON chunks USING gin (to_tsvector('simple', text))"))


def index_chunks(db, chunks):
    if db.get_bind().dialect.name != "sqlite":
        return
    for c in chunks:
        db.execute(sql("INSERT INTO chunks_fts(rowid, text) VALUES (:id, :t)"), {"id": c.id, "t": c.text})


def unindex_work(db, work_id: int):
    if db.get_bind().dialect.name != "sqlite":
        return
    db.execute(sql("DELETE FROM chunks_fts WHERE rowid IN (SELECT id FROM chunks WHERE work_id = :w)"), {"w": work_id})


TOKEN_RE = re.compile(r'(-?)"([^"]+)"|(\S+)')


def parse_query(q: str) -> tuple[list[str], list[str], list[str]]:
    """-> (terms, phrases, excluded). 'OR' between terms is kept as a term marker."""
    terms, phrases, excl = [], [], []
    for m in TOKEN_RE.finditer(q):
        neg, phrase, word = m.group(1), m.group(2), m.group(3)
        if phrase:
            (excl if neg else phrases).append(phrase)
        elif word == "OR":
            terms.append("OR")
        elif word.startswith("-") and len(word) > 1:
            excl.append(word[1:])
        else:
            terms.append(word)
    return terms, phrases, excl


def _fts5_quote(s: str) -> str:
    star = s.endswith("*")
    s = re.sub(r"[^\w\s'’-]", " ", s.rstrip("*")).strip()
    if not s:
        return ""
    return '"' + s.replace('"', '""') + '"' + ("*" if star else "")


def to_fts5(q: str) -> str | None:
    terms, phrases, excl = parse_query(q)
    parts: list[str] = []
    for t in terms:
        if t == "OR":
            if parts and parts[-1] != "OR":
                parts.append("OR")
            continue
        qt = _fts5_quote(t)
        if qt:
            parts.append(qt)
    while parts and parts[-1] == "OR":
        parts.pop()
    parts += [_fts5_quote(p) for p in phrases if _fts5_quote(p)]
    if not parts:
        return None
    expr = " ".join(parts)
    for e in excl:
        qe = _fts5_quote(e)
        if qe:
            expr = f"({expr}) NOT {qe}"
    return expr


def _to_html(snippet: str) -> str:
    s = html.escape(re.sub(r"\s+", " ", snippet))
    return s.replace(START, "<mark>").replace(END, "</mark>")


def search(db, q: str, thinker_id: int | None = None, kind: str | None = None, limit: int = 50,
           thinker_ids: list[int] | None = None) -> dict:
    """Full-text search over held pages. thinker_ids (if given) limits results to a project's thinkers."""
    q = (q or "").strip()
    if not q:
        return {"q": q, "total": 0, "results": []}
    dialect = db.get_bind().dialect.name
    filters, params = "", {"limit": limit}
    if thinker_id:
        filters += " AND w.thinker_id = :tid"
        params["tid"] = thinker_id
    if thinker_ids is not None:
        filters += " AND w.thinker_id IN (%s)" % (",".join(str(int(i)) for i in thinker_ids) or "NULL")
    if kind:
        filters += " AND w.kind = :kind"
        params["kind"] = kind
    if dialect == "sqlite":
        expr = to_fts5(q)
        if not expr:
            return {"q": q, "total": 0, "results": []}
        params["q"] = expr
        base = (" FROM chunks_fts f JOIN chunks c ON c.id = f.rowid JOIN works w ON w.id = c.work_id"
                " JOIN thinkers t ON t.id = w.thinker_id WHERE chunks_fts MATCH :q" + filters)
        total = db.execute(sql("SELECT count(*)" + base), params).scalar()
        rows = db.execute(sql(
            "SELECT w.id, w.title, w.year, w.kind, t.id, t.name, c.page, c.printed_page, "
            f"snippet(chunks_fts, 0, '{START}', '{END}', '…', 40)" + base + " ORDER BY rank LIMIT :limit"), params).all()
        # FTS snippets can miss phrase hits; fall back to our own
        results = []
        for r in rows:
            snip = r[8]
            if not snip or START not in snip:
                chunk = db.execute(sql("SELECT text FROM chunks WHERE work_id=:w AND page=:p"), {"w": r[0], "p": r[6]}).scalar()
                snip = make_snippet(chunk or "", q)
            results.append(_row(r, snip))
        return {"q": q, "total": total, "results": results}
    # postgresql
    params["q"] = q
    base = (" FROM chunks c JOIN works w ON w.id = c.work_id JOIN thinkers t ON t.id = w.thinker_id"
            " WHERE to_tsvector('simple', c.text) @@ websearch_to_tsquery('simple', :q)" + filters)
    total = db.execute(sql("SELECT count(*)" + base), params).scalar()
    rows = db.execute(sql(
        "SELECT w.id, w.title, w.year, w.kind, t.id, t.name, c.page, c.printed_page, "
        f"ts_headline('simple', c.text, websearch_to_tsquery('simple', :q), 'StartSel={START}, StopSel={END}, MaxWords=40, MinWords=15')"
        + base + " ORDER BY ts_rank(to_tsvector('simple', c.text), websearch_to_tsquery('simple', :q)) DESC LIMIT :limit"),
        params).all()
    return {"q": q, "total": total, "results": [_row(r, r[8]) for r in rows]}


def _row(r, snip: str) -> dict:
    return {"work_id": r[0], "title": r[1], "year": r[2], "kind": r[3], "thinker_id": r[4], "thinker": r[5],
            "page": r[6], "printed_page": r[7], "snippet": _to_html(snip)}


def make_snippet(text: str, q: str, width: int = 260) -> str:
    terms, phrases, _ = parse_query(q)
    words = [t.rstrip("*") for t in terms if t != "OR"] + phrases
    words = [w for w in words if w]
    if not words:
        return text[:width]
    pat = re.compile("|".join(re.escape(w) + (r"\w*" if " " not in w else "") for w in sorted(words, key=len, reverse=True)), re.I)
    m = pat.search(text)
    start = max(0, (m.start() if m else 0) - width // 3)
    if start:
        sp = text.find(" ", start)
        start = sp + 1 if 0 < sp < start + 20 else start
    piece = text[start:start + width]
    piece = pat.sub(lambda mm: f"{START}{mm.group(0)}{END}", piece)
    return ("…" if start else "") + piece + ("…" if start + width < len(text) else "")
