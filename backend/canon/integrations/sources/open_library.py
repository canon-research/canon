"""Open Library (https://openlibrary.org): a catalogue of books, with free borrowable and public-domain scans. No key.

Books matter for humanities citations. Requests are spaced 1 second apart (the service asks for politeness;
identify yourself with CANON_CONTACT_EMAIL, which goes in the User-Agent).
"""
from __future__ import annotations

from ..base import ExtAuthor, ExtWork, OALink, Source
from ._util import close_title, name_to_canon, quote_phrase

API = "https://openlibrary.org"
FIELDS = "key,title,author_name,author_key,first_publish_year,isbn,ia,ebook_access,edition_key,cover_edition_key"


def to_work(d: dict) -> ExtWork:
    ids = {}
    if d.get("key"):
        ids["olid"] = d["key"].rsplit("/", 1)[-1]
    if d.get("isbn"):
        ids["isbn"] = d["isbn"][0]
    if d.get("ia"):
        ids["ia"] = d["ia"][0]
    return ExtWork(title=d.get("title") or "", source="open_library", id=ids.get("olid"),
                   authors=[name_to_canon(a) for a in d.get("author_name") or []], year=d.get("first_publish_year"),
                   kind="book", url=f"{API}{d['key']}" if d.get("key") else None, ids=ids,
                   extra={"ebook_access": d.get("ebook_access")})


class OpenLibrary(Source):
    name = "open_library"
    label = "Open Library"
    description = "Catalogue of books with links to free scans on the Internet Archive. No key."
    homepage = "https://openlibrary.org/developers/api"
    capabilities = ("search", "oa", "authors")
    min_interval = 1.0

    def _docs(self, path: str, **params) -> list[dict]:
        d = self.get_json(f"{API}{path}", params=params)
        return (d or {}).get("docs") or []

    def search(self, q: str, limit: int = 10) -> list[ExtWork]:
        return [to_work(r) for r in self._docs("/search.json", q=q, limit=min(limit, 50), fields=FIELDS)]

    def oa_links(self, work: ExtWork) -> list[OALink]:
        if not work.title:
            return []
        q = f'title:"{quote_phrase(work.title)}"'
        if work.authors:
            q += f' author:"{quote_phrase(work.authors[0].split(",")[0])}"'
        out: list[OALink] = []
        for d in self._docs("/search.json", q=q, limit=5, fields=FIELDS):
            if not close_title(d.get("title"), work.title):
                continue
            ia = (d.get("ia") or [None])[0]
            if d.get("ebook_access") == "public" and ia:
                out.append(OALink(url=f"https://archive.org/download/{ia}/{ia}.pdf", source=self.name, kind="pdf",
                                  host="Internet Archive via Open Library"))
            elif d.get("ebook_access") in ("borrowable", "public") and d.get("key"):
                out.append(OALink(url=f"{API}{d['key']}", source=self.name, kind="landing", host="Open Library"))
        return out

    def search_authors(self, q: str, limit: int = 10) -> list[ExtAuthor]:
        out = []
        for d in self._docs("/search/authors.json", q=q, limit=min(limit, 50)):
            years = "–".join(x[-4:] for x in (d.get("birth_date"), d.get("death_date")) if x) or None
            key = (d.get("key") or "").rsplit("/", 1)[-1] or None
            out.append(ExtAuthor(name=name_to_canon(d.get("name", "")), source=self.name, id=key,
                                 works_count=d.get("work_count"), years=years,
                                 url=f"{API}/authors/{key}" if key else None))
        return out


SOURCE = OpenLibrary()
