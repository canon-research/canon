"""Tables of the secondary-literature feature.

Two tiers (DESIGN.md §3.6): "held" texts live in the corpus (works, chunks, citation events); "known" papers are a
harvested citation graph kept locally: KnownWork (a person's works, from OpenAlex), ExternalPaper (any paper that
cites them) and PaperCite (paper -> known work). The graph is shared by the whole install, like the corpus. Runs,
collections, watches and jobs belong to a project.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ...db import Base


def now():
    return datetime.now(timezone.utc)


class KnownWork(Base):
    """A work by a person as the outside catalogue knows it. `held_work_id` is set when we hold a text of it."""
    __tablename__ = "known_works"
    id: Mapped[int] = mapped_column(primary_key=True)
    person_id: Mapped[int] = mapped_column(ForeignKey("persons.id", ondelete="CASCADE"), index=True)
    openalex_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    title: Mapped[str] = mapped_column(String(500))
    norm_title: Mapped[str] = mapped_column(String(100), index=True)
    year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    doi: Mapped[str | None] = mapped_column(String(200), nullable=True)
    cited_by_count: Mapped[int] = mapped_column(Integer, default=0)
    held_work_id: Mapped[int | None] = mapped_column(ForeignKey("works.id", ondelete="SET NULL"), nullable=True)
    citations_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)  # citing papers fetched
    citations_found: Mapped[int] = mapped_column(Integer, default=0)
    __table_args__ = (UniqueConstraint("person_id", "openalex_id"),)


class ExternalPaper(Base):
    """Any paper from outside the corpus: it cites known works, or was found citing a watched person."""
    __tablename__ = "external_papers"
    id: Mapped[int] = mapped_column(primary_key=True)
    openalex_id: Mapped[str | None] = mapped_column(String(40), nullable=True, unique=True)
    doi: Mapped[str | None] = mapped_column(String(200), nullable=True, index=True)
    title: Mapped[str] = mapped_column(String(500))
    authors: Mapped[str] = mapped_column(Text, default="[]")  # JSON list of "Surname, Given"
    year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    venue: Mapped[str | None] = mapped_column(String(300), nullable=True)
    language: Mapped[str | None] = mapped_column(String(10), nullable=True)
    abstract: Mapped[str | None] = mapped_column(Text, nullable=True)
    cited_by_count: Mapped[int] = mapped_column(Integer, default=0)
    oa_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class PaperCite(Base):
    __tablename__ = "paper_cites"
    id: Mapped[int] = mapped_column(primary_key=True)
    paper_id: Mapped[int] = mapped_column(ForeignKey("external_papers.id", ondelete="CASCADE"), index=True)
    known_work_id: Mapped[int] = mapped_column(ForeignKey("known_works.id", ondelete="CASCADE"), index=True)
    __table_args__ = (UniqueConstraint("paper_id", "known_work_id"),)


class HarvestJob(Base):
    """One unit of background harvesting. A single worker thread runs queued jobs one at a time."""
    __tablename__ = "harvest_jobs"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(30), default="person")
    person_id: Mapped[int] = mapped_column(ForeignKey("persons.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)  # queued|running|done|failed|cancelled
    step: Mapped[str] = mapped_column(String(200), default="")
    progress: Mapped[int] = mapped_column(Integer, default=0)  # works whose citing papers are done
    total: Mapped[int] = mapped_column(Integer, default=0)
    works_found: Mapped[int] = mapped_column(Integer, default=0)
    papers_added: Mapped[int] = mapped_column(Integer, default=0)
    citations_added: Mapped[int] = mapped_column(Integer, default=0)
    max_works: Mapped[int] = mapped_column(Integer, default=25)
    error: Mapped[str] = mapped_column(Text, default="")
    cancel: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class TriageRun(Base):
    """A cached triage result: the ranked papers for a set of entities (recomputed on demand)."""
    __tablename__ = "triage_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200), default="")
    params: Mapped[str] = mapped_column(Text, default="{}")  # {entities, min_entities, mode}
    results: Mapped[str] = mapped_column(Text, default="{}")  # {entities, papers, histogram, total, capped}
    relevance: Mapped[str] = mapped_column(Text, default="{}")  # {question, scores, judgments, ai}
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    paper_count: Mapped[int] = mapped_column(Integer, default=0)


class PaperCollection(Base):
    """A user-made set of papers (a "topic"). It can also be an entity of a triage run."""
    __tablename__ = "paper_collections"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class CollectionPaper(Base):
    __tablename__ = "collection_papers"
    id: Mapped[int] = mapped_column(primary_key=True)
    collection_id: Mapped[int] = mapped_column(ForeignKey("paper_collections.id", ondelete="CASCADE"), index=True)
    ref: Mapped[str] = mapped_column(String(40))  # "h:<work id>" held text, "x:<id>" external paper
    title: Mapped[str] = mapped_column(String(500))
    authors: Mapped[str] = mapped_column(Text, default="[]")
    year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    note: Mapped[str] = mapped_column(Text, default="")
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    __table_args__ = (UniqueConstraint("collection_id", "ref"),)


class Watch(Base):
    """Watch a person (or a school) for new papers citing their works."""
    __tablename__ = "triage_watches"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    person_id: Mapped[int | None] = mapped_column(ForeignKey("persons.id", ondelete="CASCADE"), nullable=True)
    school_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # schools feature (optional)
    schedule: Mapped[str] = mapped_column(String(20), default="monthly")  # weekly | monthly | quarterly
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    last_checked: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    new_count: Mapped[int] = mapped_column(Integer, default=0)  # new citing papers since marked seen
    seen: Mapped[str] = mapped_column(Text, default="[]")  # JSON list of external paper ids already counted
    last_error: Mapped[str] = mapped_column(Text, default="")
    __table_args__ = (Index("ix_watch_target", "project_id", "person_id", "school_id"),)
