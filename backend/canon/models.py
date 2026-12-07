"""Data model (Phase 1 subset of DESIGN.md §5)."""
from datetime import datetime, timezone

from sqlalchemy import DateTime, Float, ForeignKey, Index, Integer, LargeBinary, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def now():
    return datetime.now(timezone.utc)


class Person(Base):
    """Anyone who can be cited. Shared across thinkers so universes can be compared later."""
    __tablename__ = "persons"
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(200), unique=True)  # "polanyi|k" or "polanyi|"
    surname: Mapped[str] = mapped_column(String(120), index=True)
    given: Mapped[str] = mapped_column(String(120), default="")
    name: Mapped[str] = mapped_column(String(250))  # display "Polanyi, Karl"


class PersonVariant(Base):
    __tablename__ = "person_variants"
    id: Mapped[int] = mapped_column(primary_key=True)
    person_id: Mapped[int] = mapped_column(ForeignKey("persons.id", ondelete="CASCADE"), index=True)
    variant: Mapped[str] = mapped_column(String(250))
    __table_args__ = (UniqueConstraint("person_id", "variant"),)


class Thinker(Base):
    """An author whose texts we hold (an author bundle)."""
    __tablename__ = "thinkers"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(250), unique=True)
    person_id: Mapped[int] = mapped_column(ForeignKey("persons.id"))
    person: Mapped[Person] = relationship()
    works: Mapped[list["Work"]] = relationship(back_populates="thinker", cascade="all, delete-orphan")


class Work(Base):
    """A held text (one file) in a thinker's bundle."""
    __tablename__ = "works"
    id: Mapped[int] = mapped_column(primary_key=True)
    thinker_id: Mapped[int] = mapped_column(ForeignKey("thinkers.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(500))
    year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    kind: Mapped[str] = mapped_column(String(30), default="article")
    filename: Mapped[str] = mapped_column(String(500))
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    pages: Mapped[int] = mapped_column(Integer, default=0)
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    thinker: Mapped[Thinker] = relationship(back_populates="works")
    __table_args__ = (UniqueConstraint("thinker_id", "sha256"),)


class TextChunk(Base):
    """One page of a held text (the unit of search and of page links)."""
    __tablename__ = "chunks"
    id: Mapped[int] = mapped_column(primary_key=True)
    work_id: Mapped[int] = mapped_column(ForeignKey("works.id", ondelete="CASCADE"), index=True)
    page: Mapped[int] = mapped_column(Integer)  # 1-based file page
    printed_page: Mapped[str | None] = mapped_column(String(20), nullable=True)
    text: Mapped[str] = mapped_column(Text)


class CitedWork(Base):
    """A work by a cited person, as resolved from notes and reference lists."""
    __tablename__ = "cited_works"
    id: Mapped[int] = mapped_column(primary_key=True)
    person_id: Mapped[int] = mapped_column(ForeignKey("persons.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(300))
    title: Mapped[str] = mapped_column(String(500))
    year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    __table_args__ = (UniqueConstraint("person_id", "key"),)


class ReferenceEntry(Base):
    """One line of a text's reference list or bibliography."""
    __tablename__ = "reference_entries"
    id: Mapped[int] = mapped_column(primary_key=True)
    work_id: Mapped[int] = mapped_column(ForeignKey("works.id", ondelete="CASCADE"), index=True)
    person_id: Mapped[int | None] = mapped_column(ForeignKey("persons.id"), nullable=True)
    cited_work_id: Mapped[int | None] = mapped_column(ForeignKey("cited_works.id"), nullable=True)
    raw: Mapped[str] = mapped_column(Text)


class CitationEvent(Base):
    """A single act of citation in a held text: the core row of every ledger."""
    __tablename__ = "citation_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    work_id: Mapped[int] = mapped_column(ForeignKey("works.id", ondelete="CASCADE"), index=True)
    person_id: Mapped[int | None] = mapped_column(ForeignKey("persons.id"), nullable=True, index=True)
    cited_work_id: Mapped[int | None] = mapped_column(ForeignKey("cited_works.id"), nullable=True)
    page: Mapped[int] = mapped_column(Integer)
    location: Mapped[str] = mapped_column(String(20))  # in_text | footnote | endnote | reference_list
    form: Mapped[str] = mapped_column(String(20))  # explicit | parenthetical | not_named
    marker: Mapped[str | None] = mapped_column(String(20), nullable=True)
    raw: Mapped[str] = mapped_column(Text)  # the matched citation text
    snippet: Mapped[str] = mapped_column(Text, default="")
    note_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    confidence: Mapped[float] = mapped_column(Float, default=0.5)
    method: Mapped[str] = mapped_column(String(20), default="rules")  # rules | llm
    status: Mapped[str] = mapped_column(String(20), default="auto")  # auto | confirmed | rejected | corrected
    engagement: Mapped[str] = mapped_column(String(20), default="not_assessed")
    # stable identity of what the extractor found, so human decisions survive re-extraction
    ext_key: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    __table_args__ = (Index("ix_events_person_work", "person_id", "work_id"),)


class ExtractionRun(Base):
    __tablename__ = "extraction_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    thinker_id: Mapped[int] = mapped_column(ForeignKey("thinkers.id", ondelete="CASCADE"), index=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    method: Mapped[str] = mapped_column(String(20))
    events: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)


class AIRun(Base):
    """Every LLM call, with model and cost."""
    __tablename__ = "ai_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    provider: Mapped[str] = mapped_column(String(40))
    model: Mapped[str] = mapped_column(String(80))
    purpose: Mapped[str] = mapped_column(String(80))
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    work_id: Mapped[int | None] = mapped_column(ForeignKey("works.id", ondelete="SET NULL"), nullable=True)


# ---------------------------------------------------------------- integrations

class Setting(Base):
    """Settings saved from the UI. Environment variables of the same name take precedence."""
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String(120), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class HttpCache(Base):
    """Cached responses from outside services, so repeat lookups cost nothing and work offline."""
    __tablename__ = "http_cache"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)  # sha256 of method + url + params
    source: Mapped[str] = mapped_column(String(40), index=True)
    url: Mapped[str] = mapped_column(Text)
    status: Mapped[int] = mapped_column(Integer)
    content_type: Mapped[str] = mapped_column(String(120), default="")
    body: Mapped[bytes] = mapped_column(LargeBinary)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class ExternalId(Base):
    """Links a local record (person, cited work, held work) to its id in an outside service."""
    __tablename__ = "external_ids"
    id: Mapped[int] = mapped_column(primary_key=True)
    entity: Mapped[str] = mapped_column(String(20))  # person | cited_work | work
    entity_id: Mapped[int] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(40))  # openalex | doi | semantic_scholar | orcid | wikidata | ...
    value: Mapped[str] = mapped_column(String(300))
    url: Mapped[str | None] = mapped_column(Text, nullable=True)
    data: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON snapshot of the matched record
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    __table_args__ = (UniqueConstraint("entity", "entity_id", "source"), Index("ix_ext_lookup", "source", "value"))
