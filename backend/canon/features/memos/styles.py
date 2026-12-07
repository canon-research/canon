"""Citation-style formatters: Chicago author-date (17th ed.), APA 7 and MLA 9.

They work on `exports.Record` (authors as (surname, given), title, year, kind). Canon holds no journal, publisher or
place for a work, so an entry has the elements it does know: author, year, title and the kind of item. Output is
Markdown (*italics* for book titles).
"""
from __future__ import annotations

import re

from ...exports import Record

STYLES = {"chicago": "Chicago author-date (17th ed.)", "apa": "APA 7", "mla": "MLA 9"}
ITALIC_KINDS = {"book"}


def initials(given: str) -> str:
    parts = [p for p in re.split(r"[\s]+", given.strip()) if p]
    out = []
    for p in parts:
        out.append("-".join(f"{q[0].upper()}." for q in p.split("-") if q) if "-" in p else f"{p[0].upper()}.")
    return " ".join(out)


def _inv(a: tuple[str, str]) -> str:
    return f"{a[0]}, {a[1]}" if a[1] else a[0]


def _dir(a: tuple[str, str]) -> str:
    return f"{a[1]} {a[0]}" if a[1] else a[0]


def author_list(authors: list[tuple[str, str]], style: str) -> str:
    if not authors:
        return ""
    if style == "apa":
        names = [f"{s}, {initials(g)}" if g else s for s, g in authors]
        if len(names) == 1:
            return names[0]
        if len(names) <= 20:
            return ", ".join(names[:-1]) + ", & " + names[-1]
        return ", ".join(names[:19]) + ", . . . " + names[-1]
    if style == "mla":
        if len(authors) == 1:
            return _inv(authors[0])
        if len(authors) == 2:
            return f"{_inv(authors[0])}, and {_dir(authors[1])}"
        return f"{_inv(authors[0])}, et al."
    names = [_inv(authors[0])] + [_dir(a) for a in authors[1:]]  # chicago
    if len(names) == 1:
        return names[0]
    return ", ".join(names[:-1]) + ", and " + names[-1]  # Chicago: "Smith, John, and Jane Doe"


def short_authors(authors: list[tuple[str, str]], style: str, parenthetical: bool = True) -> str:
    sur = [a[0] for a in authors]
    if not sur:
        return "Anon."
    if len(sur) == 1:
        return sur[0]
    if len(sur) == 2:
        return f"{sur[0]} {'&' if style == 'apa' and parenthetical else 'and'} {sur[1]}"
    return f"{sur[0]} et al."


def _quoted(title: str) -> str:
    t = title.strip().rstrip(".")
    return f"“{t}”" if t[-1:] in "?!" else f"“{t}.”"


def _end(s: str) -> str:
    s = s.strip()
    return s if s[-1:] in ".?!" or s.endswith(".”") or s.endswith("?”") else s + "."


def _title(r: Record, style: str) -> str:
    t = r.title.strip()
    if not t:
        return ""
    if r.kind in ITALIC_KINDS:
        return _end(f"*{t.rstrip('.')}*") if t[-1] not in "?!" else f"*{t}*"
    if style == "apa":
        suffix = {"interview": " [Interview]", "thesis": " [Thesis]", "podcast": " [Podcast]"}.get(r.kind, "")
        return _end(t + suffix) if not suffix else _end(t.rstrip(".") + suffix)
    q = _quoted(t)
    if r.kind == "interview":
        q += " Interview."
    elif r.kind == "thesis":
        q += " Thesis."
    return q


class Formatter:
    """Formats a set of records in one style; same author and year get a, b, c suffixes (author-date styles)."""

    def __init__(self, records: list[Record], style: str = "chicago"):
        self.style = style if style in STYLES else "chicago"
        self.suffix: dict[int, str] = {}
        if self.style != "mla":
            groups: dict[tuple, list[Record]] = {}
            for r in records:
                groups.setdefault((tuple(a[0].lower() for a in r.authors), r.year), []).append(r)
            for g in groups.values():
                if len(g) > 1 and g[0].year:
                    for i, r in enumerate(sorted(g, key=lambda x: x.title.lower())):
                        self.suffix[id(r)] = chr(ord("a") + i) if i < 26 else str(i)

    def year(self, r: Record) -> str:
        return (f"{r.year}{self.suffix.get(id(r), '')}" if r.year else "n.d.")

    def entry(self, r: Record) -> str:
        who, yr, title = author_list(r.authors, self.style), self.year(r), _title(r, self.style)
        if self.style == "apa":
            head = f"{who} ({yr})." if who else f"{title or 'Untitled'} ({yr})."
            return " ".join(x for x in (head, title if who else "") if x)
        if self.style == "mla":
            parts = [_end(who) if who else "", title, _end(str(r.year or "n.d."))]
            return " ".join(x for x in parts if x)
        parts = [_end(who) if who else "", _end(yr), title]
        return " ".join(x for x in parts if x)

    def cite(self, r: Record, page: str | None = None) -> str:
        """In-text citation with an optional page: (Thornfield 1986, 43) · (Thornfield, 1986, p. 43) · (Thornfield 43)."""
        page = (page or "").strip()
        who = short_authors(r.authors, self.style)
        yr = self.year(r)
        if self.style == "apa":
            pg = f", {'pp.' if re.search(r'[-–,]', page) else 'p.'} {page}" if page else ""
            return f"({who}, {yr}{pg})"
        if self.style == "mla":
            return f"({who}{' ' + page if page else ''})"
        return f"({who} {yr}{', ' + page if page else ''})"

    def label(self, r: Record) -> str:
        """Short author-date label used in previews: Thornfield 1986."""
        return f"{short_authors(r.authors, 'chicago')} {self.year(r)}"

    def bibliography(self, records: list[Record]) -> list[str]:
        order = sorted(records, key=lambda r: ([a[0].lower() for a in r.authors], r.year or 9999, r.title.lower()))
        return [self.entry(r) for r in order]
