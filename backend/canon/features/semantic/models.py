"""Tables of the semantic layer. Passages belong to the shared corpus; cached analyses belong to a project."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ...db import Base


def now():
    return datetime.now(timezone.utc)


class Passage(Base):
    """A paragraph split from a page chunk: the unit of conceptual search."""
    __tablename__ = "passages"
    id: Mapped[int] = mapped_column(primary_key=True)
    chunk_id: Mapped[int] = mapped_column(ForeignKey("chunks.id", ondelete="CASCADE"), index=True)
    work_id: Mapped[int] = mapped_column(ForeignKey("works.id", ondelete="CASCADE"), index=True)
    idx: Mapped[int] = mapped_column(Integer)  # paragraph number within the chunk
    text: Mapped[str] = mapped_column(Text)
    start: Mapped[int] = mapped_column(Integer)  # character offsets within the chunk text
    end: Mapped[int] = mapped_column(Integer)
    chunk_digest: Mapped[str] = mapped_column(String(16), default="")  # detects an edited chunk
    __table_args__ = (UniqueConstraint("chunk_id", "idx"),)


class SemanticCache(Base):
    """A computed analysis (clusters, tensions, AI judgments) kept per project until the index changes."""
    __tablename__ = "semantic_cache"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(200))
    sig: Mapped[str] = mapped_column(String(64), default="")  # index signature the payload was computed from
    payload: Mapped[str] = mapped_column(Text, default="{}")
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    __table_args__ = (UniqueConstraint("project_id", "key"),)
