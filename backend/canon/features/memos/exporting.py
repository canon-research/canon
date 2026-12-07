"""Exports of a memo or hypothesis: Markdown, LaTeX (+ .bib), BibTeX, and Zotero."""
from __future__ import annotations

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from ... import exports
from ...integrations import IntegrationError, NotConfigured
from ..projects import Project
from . import refs
from .models import Memo
from .styles import STYLES, Formatter

AI_NOTE = "Drafted with AI assistance ({model}); check every claim and citation against the sources."
HEADING = {1: "section", 2: "subsection", 3: "subsubsection"}
_TEX = {"\\": r"\textbackslash{}", "{": r"\{", "}": r"\}", "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#",
        "_": r"\_", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}"}


def tex_escape(s: str) -> str:
    return "".join(_TEX.get(c, c) for c in s)


def _ordered(db: Session, body: str):
    recs = refs.records_for(db, body)
    ordered = []
    for kind, i, _ in refs.tokens_in(body):
        if (kind, i) in recs:
            ordered.append(recs[(kind, i)])
    return recs, ordered


def _cite_text(m: re.Match, recs, fmt: Formatter) -> str:
    r = recs.get((m.group(1), int(m.group(2))))
    return fmt.cite(r, m.group(3)) if r else "(source unavailable)"


# ---------------------------------------------------------------- markdown

def to_markdown(db: Session, title: str, body: str, style: str, ai_model: str | None = None, ai: bool = False) -> tuple[str, list]:
    recs, ordered = _ordered(db, body)
    fmt = Formatter(ordered, style)
    text = refs.TOKEN.sub(lambda m: _cite_text(m, recs, fmt), body.strip())
    head = f"*{AI_NOTE.format(model=ai_model or 'language model')}*\n\n" if ai else ""
    if not re.match(r"\s*#\s", text):
        head = f"# {title}\n\n" + head
    out = head + text + "\n"
    if ordered:
        out += f"\n## References ({STYLES[fmt.style]})\n\n" + "\n\n".join(fmt.bibliography(ordered)) + "\n"
    return out, ordered


# ---------------------------------------------------------------- latex

_INLINE = re.compile(r"`([^`]+)`|\[([^\]]+)\]\((https?://[^)\s]+)\)|" + refs.TOKEN.pattern)


def _emph(s: str) -> str:
    s = re.sub(r"\*\*(.+?)\*\*", r"\\textbf{\1}", s)
    return re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?!\w)", r"\\emph{\1}", s)


def inline_tex(s: str, recs: dict) -> str:
    out, pos = [], 0
    for m in _INLINE.finditer(s):
        out.append(_emph(tex_escape(s[pos:m.start()])))
        if m.group(1):
            out.append(r"\texttt{" + tex_escape(m.group(1)) + "}")
        elif m.group(2):
            out.append(r"\href{" + m.group(3).replace("%", r"\%").replace("#", r"\#") + "}{" + _emph(tex_escape(m.group(2))) + "}")
        else:
            r = recs.get((m.group(4), int(m.group(5))))
            if r:
                pg = f"[p. {tex_escape(m.group(6).strip())}]" if m.group(6) else ""
                out.append(f"\\cite{pg}{{{r.key}}}")
            else:
                out.append("(source unavailable)")
        pos = m.end()
    out.append(_emph(tex_escape(s[pos:])))
    return "".join(out)


_LIST = re.compile(r"^(\s*)([-*+]|\d+[.)])\s+(.*)$")


def md_to_tex(body: str, recs: dict) -> str:
    out: list[str] = []
    stack: list[tuple[int, str]] = []  # (indent, env)

    def close_to(indent: int):
        while stack and stack[-1][0] >= indent:
            out.append(f"\\end{{{stack.pop()[1]}}}")

    para: list[str] = []

    def flush():
        if para:
            out.append(inline_tex(" ".join(para), recs) + "\n")
            para.clear()

    in_code = False
    for raw in body.splitlines():
        line = raw.rstrip()
        if line.strip().startswith("```"):
            flush()
            close_to(0)
            out.append(r"\end{verbatim}" if in_code else r"\begin{verbatim}")
            in_code = not in_code
            continue
        if in_code:
            out.append(line)
            continue
        if not line.strip():
            flush()
            continue
        h = re.match(r"^(#{1,6})\s+(.*)$", line)
        if h:
            flush()
            close_to(0)
            out.append(f"\\{HEADING.get(len(h.group(1)), 'paragraph')}{{{inline_tex(h.group(2), recs)}}}\n")
            continue
        li = _LIST.match(line)
        if li:
            flush()
            indent, env = len(li.group(1).replace("\t", "    ")), ("enumerate" if li.group(2)[0].isdigit() else "itemize")
            while stack and stack[-1][0] > indent:
                out.append(f"\\end{{{stack.pop()[1]}}}")
            if stack and stack[-1][0] == indent and stack[-1][1] != env:
                out.append(f"\\end{{{stack.pop()[1]}}}")
            if not stack or stack[-1][0] < indent:
                stack.append((indent, env))
                out.append(f"\\begin{{{env}}}")
            out.append("\\item " + inline_tex(li.group(3), recs))
            continue
        if re.match(r"^\s*([-*_])\1{2,}\s*$", line):
            flush()
            close_to(0)
            out.append("\\medskip\\hrule\\medskip\n")
            continue
        if line.startswith(">"):
            flush()
            close_to(0)
            out.append("\\begin{quote}\n" + inline_tex(line.lstrip("> "), recs) + "\n\\end{quote}\n")
            continue
        close_to(0)
        para.append(line.strip())
    flush()
    close_to(0)
    if in_code:
        out.append(r"\end{verbatim}")
    return "\n".join(out)


def to_latex(db: Session, title: str, body: str, style: str, ai_model: str | None = None, ai: bool = False) -> tuple[str, str]:
    recs, ordered = _ordered(db, body)
    fmt = Formatter(ordered, style)
    has_title = re.match(r"\s*#\s", body or "")
    text = md_to_tex(re.sub(r"^\s*#\s+.*\n?", "", body.strip(), count=1) if has_title else body.strip(), recs)
    note = ("\\begin{quote}\\emph{" + tex_escape(AI_NOTE.format(model=ai_model or "language model")) + "}\\end{quote}\n\n") if ai else ""
    bib = ""
    if ordered:
        items = "\n".join(f"\\bibitem{{{r.key}}} {inline_tex(e, {})}" for r, e in zip(
            sorted(ordered, key=lambda r: ([a[0].lower() for a in r.authors], r.year or 9999, r.title.lower())),
            fmt.bibliography(ordered)))
        bib = f"\n\\begin{{thebibliography}}{{99}}\n{items}\n\\end{{thebibliography}}\n"
    doc = ("\\documentclass[12pt]{article}\n\\usepackage[utf8]{inputenc}\n\\usepackage[T1]{fontenc}\n"
           "\\usepackage{hyperref}\n"
           f"% Bibliography style: {STYLES[fmt.style]}. references.bib holds the same works for BibTeX/biblatex.\n"
           f"\\title{{{tex_escape(title)}}}\n\\date{{}}\n\\begin{{document}}\n\\maketitle\n\n"
           + note + text + "\n" + bib + "\n\\end{document}\n")
    return doc, exports.to_bibtex(ordered)


# ---------------------------------------------------------------- entry points

def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", exports._ascii_words(s).lower()).strip("-")[:60] or "document"


def build(db: Session, title: str, body: str, fmt: str, style: str, ai_model: str | None = None, ai: bool = False) -> dict:
    if style not in STYLES:
        raise ValueError(f"style must be one of {', '.join(STYLES)}")
    stem = _slug(title)
    if fmt == "markdown":
        md, ordered = to_markdown(db, title, body, style, ai_model, ai)
        return {"format": fmt, "style": style, "filename": f"{stem}.md", "mime": "text/markdown", "content": md,
                "bib": None, "references": len(ordered)}
    if fmt == "latex":
        tex, bib = to_latex(db, title, body, style, ai_model, ai)
        return {"format": fmt, "style": style, "filename": f"{stem}.tex", "mime": "application/x-tex", "content": tex,
                "bib": bib, "bib_filename": "references.bib", "references": len(refs.tokens_in(body))}
    if fmt == "bibtex":
        _, ordered = _ordered(db, body)
        return {"format": fmt, "style": style, "filename": f"{stem}.bib", "mime": "application/x-bibtex",
                "content": exports.to_bibtex(ordered), "bib": None, "references": len(ordered)}
    raise ValueError("format must be markdown, latex or bibtex")


def export_memo(db: Session, memo: Memo, fmt: str, style: str) -> dict:
    from fastapi import HTTPException

    try:
        return build(db, memo.title, memo.body, fmt, style, memo.ai_model, memo.ai_generated)
    except ValueError as e:
        raise HTTPException(400, str(e))


# ---------------------------------------------------------------- hypotheses as documents

def hypothesis_markdown(db: Session, h) -> str:
    from ..hypotheses.routes import detail

    d = detail(db, h)
    c = d["evidence"]
    lines = [f"# {d['title']}", "",
             f"*Status: {d['status']} · confidence {d['confidence']:.2f} (set by the researcher) · {c['total']} evidence links: "
             f"{c['support']} support, {c['weaken']} weaken, {c['contradict']} contradict, {c['irrelevant']} irrelevant*", "",
             "## Statement", "", d["statement"] or "*(no statement yet)*", ""]
    titles = {"support": "Evidence that supports", "weaken": "Evidence that weakens", "contradict": "Evidence that contradicts",
              "irrelevant": "Judged irrelevant"}
    for stance, head in titles.items():
        items = [e for e in d["links"] if e["stance"] == stance]
        if not items:
            continue
        lines += [f"## {head} ({len(items)})", ""]
        for e in items:
            cite = refs.cite_work(e["work_id"], e["printed_page"] or e["page"]) if e["work_id"] else ""
            quote = f"\u201c{e['excerpt'].strip()}\u201d " if e["excerpt"] and e["target_type"] != "memo" else ""
            via = f"{e['label']}. " if e["target_type"] in ("event", "memo") else ""
            cw = f" Cited work: {refs.cite_cited(e['cited_work_id'])}." if e.get("cited_work_id") else ""
            note = f" *{e['note']}*" if e["note"] else ""
            lines.append(f"- {quote}{via}{cite}{cw}{note}{' (suggested by AI)' if e['added_by'] == 'ai' else ''}")
        lines.append("")
    lines += ["## Revision history", ""]
    for r in d["revisions"]:
        lines.append(f"- r{r['n']}, {r['created_at'][:10]}: {r['status']}, confidence {r['confidence']:.2f}"
                     + (f". {r['note']}" if r["note"] else ""))
    return "\n".join(lines) + "\n"


def export_hypothesis(db: Session, project: Project, h, fmt: str, style: str) -> dict:
    from fastapi import HTTPException

    try:
        return build(db, h.title, hypothesis_markdown(db, h), fmt, style)
    except ValueError as e:
        raise HTTPException(400, str(e))


# ---------------------------------------------------------------- zotero

def zotero_configured() -> bool:
    from ... import zotero

    try:
        z = zotero.source()
        return not z.is_local()
    except IntegrationError:
        return False


def send_to_zotero(db: Session, body: str, collection: str) -> dict:
    """Push the works a text cites into a Zotero collection, through the existing Zotero integration (each once)."""
    from ... import zotero
    from ...models import ExternalId

    if not collection.strip():
        raise ValueError("choose a Zotero collection name")
    z = zotero.source()
    if z.is_local():
        raise NotConfigured("zotero", "the local API is read-only; use an API key with write access to export")
    _, ordered = _ordered(db, body)
    have = {(e.entity, e.entity_id) for e in db.scalars(select(ExternalId).where(ExternalId.source == "zotero"))}
    todo = [r for r in ordered if (r.entity, r.entity_id) not in have]
    report = {"collection_name": collection, "candidates": len(ordered), "exported": 0,
              "skipped_known": len(ordered) - len(todo), "failed": []}
    if not todo:
        return report
    import uuid

    ckey, created = zotero.find_or_create_collection(z, collection)
    report["collection_created"] = created
    for i in range(0, len(todo), zotero.BATCH):
        batch = todo[i:i + zotero.BATCH]
        r = z.request("POST", "/items", json_body=[zotero.zotero_item(x, ckey) for x in batch],
                      headers={"Zotero-Write-Token": uuid.uuid4().hex})
        ok, failed = zotero._results(r.json())
        for idx, val in ok.items():
            rec, key = batch[int(idx)], zotero._key_of(val)
            if key:
                db.add(ExternalId(entity=rec.entity, entity_id=rec.entity_id, source="zotero", value=key,
                                  url=f"https://www.zotero.org/items/{key}"))
                report["exported"] += 1
        for idx, f in failed.items():
            report["failed"].append({"title": batch[int(idx)].title, "message": (f or {}).get("message", "failed")})
        db.commit()
    return report
