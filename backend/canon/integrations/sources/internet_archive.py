"""Internet Archive (https://archive.org): millions of scanned books and texts. No key.

Only freely downloadable items are used: lending-only and access-restricted items are skipped. A PDF is
preferred; otherwise the item's plain-text OCR (`_djvu.txt`), which Canon can ingest directly.
"""
from __future__ import annotations

from urllib.parse import quote

from ..base import ExtWork, OALink, Source
from ._util import close_title, name_to_canon, quote_phrase, year_of

SEARCH = "https://archive.org/advancedsearch.php"
META = "https://archive.org/metadata"
RESTRICTED_COLLECTIONS = {"inlibrary", "printdisabled", "lendinglibrary"}
OPEN = "mediatype:texts AND -access-restricted-item:true AND -collection:(inlibrary OR printdisabled)"


def to_work(d: dict) -> ExtWork:
    creator = d.get("creator")
    creators = creator if isinstance(creator, list) else [creator] if creator else []
    ident = d.get("identifier")
    return ExtWork(title=d.get("title") or "", source="internet_archive", id=ident,
                   authors=[name_to_canon(c) for c in creators], year=year_of(d.get("year") or d.get("date")),
                   kind="book", url=f"https://archive.org/details/{ident}" if ident else None, ids={"ia": ident} if ident else {})


def restricted(meta: dict) -> bool:
    m = meta.get("metadata") or {}
    cols = m.get("collection") or []
    cols = {cols} if isinstance(cols, str) else set(cols)
    return str(m.get("access-restricted-item", "")).lower() == "true" or bool(cols & RESTRICTED_COLLECTIONS)


def pick_file(meta: dict) -> tuple[str, str] | None:
    """Return (file name, kind) of the best free file: a PDF, else the OCR text."""
    files = meta.get("files") or []
    pdfs = [f for f in files if f.get("name", "").lower().endswith(".pdf")]
    if pdfs:
        pdfs.sort(key=lambda f: f.get("format") != "Text PDF")
        return pdfs[0]["name"], "pdf"
    for f in files:
        if f.get("name", "").endswith("_djvu.txt"):
            return f["name"], "text"
    return None


def text_file(meta: dict) -> str | None:
    """The item's OCR plain text, if any: the fallback when its PDF is an image-only scan."""
    for f in meta.get("files") or []:
        if f.get("name", "").endswith("_djvu.txt"):
            return f["name"]
    return None


class InternetArchive(Source):
    name = "internet_archive"
    label = "Internet Archive"
    description = "Scanned books and texts with free downloads (PDF or OCR text). Lending-only items are skipped. No key."
    homepage = "https://archive.org/developers/"
    capabilities = ("search", "oa")
    min_interval = 1.0

    def _search(self, q: str, rows: int) -> list[dict]:
        d = self.get_json(SEARCH, params={"q": f"({q}) AND {OPEN}", "fl[]": ["identifier", "title", "creator", "year"],
                                          "rows": rows, "output": "json"})
        return ((d or {}).get("response") or {}).get("docs") or []

    def search(self, q: str, limit: int = 10) -> list[ExtWork]:
        return [to_work(r) for r in self._search(q, min(limit, 50))]

    def item_links(self, ident: str) -> list[OALink]:
        """The item's best PDF and its OCR text (many scanned PDFs carry no text layer)."""
        meta = self.get_json(f"{META}/{quote(ident)}", ttl_days=30)
        if not meta or restricted(meta):
            return []
        lic = (meta.get("metadata") or {}).get("licenseurl")
        names = []
        pick = pick_file(meta)
        if pick:
            names.append(pick)
        txt = text_file(meta)
        if txt and (txt, "text") not in names:
            names.append((txt, "text"))
        return [OALink(url=f"https://archive.org/download/{quote(ident)}/{quote(n)}", source=self.name, kind=k,
                       license=lic, host="Internet Archive") for n, k in names]

    def oa_links(self, work: ExtWork) -> list[OALink]:
        if not work.title:
            return []
        q = f'title:("{quote_phrase(work.title)}")'
        if work.authors:
            q += f' AND creator:({quote_phrase(work.authors[0].split(",")[0])})'
        out = []
        for d in [d for d in self._search(q, 5) if close_title(d.get("title"), work.title)][:3]:
            out += self.item_links(d["identifier"])
        return out


SOURCE = InternetArchive()
