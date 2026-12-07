"""Common record types and the Source interface every integration implements.

A source module lives in `canon/integrations/sources/<name>.py` and defines `SOURCE = SomeSource()`.
It is discovered automatically; nothing else needs to change to add one.

Capabilities a source can declare (and the method it then implements):
  "search"      search(q, limit)          -> list[ExtWork]     find works by free text
  "doi"         by_doi(doi)               -> ExtWork | None    metadata for one DOI
  "citations"   citations(work_id, limit) -> list[ExtWork]     works that cite this one
  "references"  references(work_id, limit)-> list[ExtWork]     works this one cites
  "oa"          oa_links(work)            -> list[OALink]      open-access copies of a work (needs doi or title)
  "authors"     search_authors(q, limit)  -> list[ExtAuthor]   find people
  "author_works" author_works(author_id, limit) -> list[ExtWork]
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

from . import config
from .config import SettingSpec

DOI_RE = re.compile(r"10\.\d{4,9}/[^\s\"<>]+", re.I)


def norm_doi(s: str | None) -> str | None:
    """'https://doi.org/10.1/ABC.' -> '10.1/abc'."""
    if not s:
        return None
    m = DOI_RE.search(s.strip())
    if not m:
        return None
    return m.group(0).rstrip(".,;)]").lower()


@dataclass
class ExtAuthor:
    name: str
    source: str = ""
    id: str | None = None  # the source's own id
    orcid: str | None = None
    affiliation: str | None = None
    works_count: int | None = None
    cited_by_count: int | None = None
    years: str | None = None  # e.g. "1920–1964" when known
    url: str | None = None
    ids: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class OALink:
    url: str  # direct PDF where possible
    source: str
    kind: str = "pdf"  # pdf | landing | text | epub
    version: str | None = None  # publishedVersion | acceptedVersion | submittedVersion
    license: str | None = None
    host: str | None = None  # repository or publisher name

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class ExtWork:
    title: str
    source: str
    id: str | None = None  # the source's own id (OpenAlex W..., S2 paperId, arXiv id, ...)
    doi: str | None = None
    authors: list[str] = field(default_factory=list)  # "Surname, Given"
    year: int | None = None
    venue: str | None = None
    kind: str | None = None  # article | book | chapter | preprint | thesis | ...
    abstract: str | None = None
    url: str | None = None
    cited_by_count: int | None = None
    oa_url: str | None = None
    ids: dict[str, str] = field(default_factory=dict)  # every id we know: {"openalex": ..., "pmid": ..., "arxiv": ...}
    extra: dict = field(default_factory=dict)  # source-specific fields (e.g. S2 "is_influential", "contexts")

    def __post_init__(self):
        self.doi = norm_doi(self.doi) if self.doi else None
        if self.doi:
            self.ids.setdefault("doi", self.doi)
        if self.id:
            self.ids.setdefault(self.source, self.id)

    def to_dict(self) -> dict:
        return asdict(self)


class Source:
    name = ""
    label = ""
    description = ""
    homepage = ""
    capabilities: tuple[str, ...] = ()
    settings: tuple[SettingSpec, ...] = ()
    needs_key = False  # True: unusable until its key setting is filled
    key_setting: str | None = None
    min_interval = 1.0  # seconds between requests
    local = False  # True for self-hosted services (GROBID, Ollama): they keep working under CANON_OFFLINE

    # ---- state
    def enabled(self) -> bool:
        return config.get_bool(f"CANON_{self.name.upper()}_ENABLED", True)

    def configured(self) -> bool:
        return not self.needs_key or bool(self.key_setting and config.get(self.key_setting))

    def usable(self) -> bool:
        return self.enabled() and self.configured() and (self.local or not config.offline())

    def status(self) -> str:
        if not self.enabled():
            return "disabled"
        if not self.configured():
            return "needs_key"
        if config.offline() and not self.local:
            return "offline"
        return "ready"

    def describe(self) -> dict:
        return {
            "name": self.name, "label": self.label, "description": self.description, "homepage": self.homepage,
            "capabilities": list(self.capabilities), "status": self.status(), "local": self.local,
            "needs_key": self.needs_key,
            "settings": [_setting_view(s) for s in self.settings],
        }

    # ---- helpers for subclasses
    def get_json(self, url: str, **kw):
        from . import http

        kw.setdefault("min_interval", self.min_interval)
        kw.setdefault("local", self.local)
        return http.get_json(self.name, url, **kw)

    def get(self, url: str, **kw):
        from . import http

        kw.setdefault("min_interval", self.min_interval)
        kw.setdefault("local", self.local)
        return http.get(self.name, url, **kw)


def _setting_view(s: SettingSpec) -> dict:
    val = config.get(s.key, s.default)
    return {"key": s.key, "label": s.label, "secret": s.secret, "help": s.help,
            "value": config.mask(val) if s.secret else val, "set": bool(config.get(s.key)),
            "from_env": config.from_env(s.key)}


def setting_view(s: SettingSpec) -> dict:
    return _setting_view(s)


def name_to_canon(display: str) -> str:
    """'Karl Polanyi' -> 'Polanyi, Karl'; 'Polanyi, Karl' stays; 'de Soto, Hernando' stays."""
    display = (display or "").strip()
    if not display or "," in display:
        return display
    parts = display.split()
    if len(parts) == 1:
        return parts[0]
    particles = {"de", "da", "di", "del", "della", "van", "von", "der", "den", "du", "la", "le", "ter", "ten", "dos"}
    i = len(parts) - 1
    while i > 1 and parts[i - 1].lower() in particles:
        i -= 1
    return f"{' '.join(parts[i:])}, {' '.join(parts[:i])}"
