"""Tables for memos, analyses and writing support (DESIGN.md §3.10)."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from ...db import Base

KINDS = ("memo", "analysis", "essay", "outline")
# what a memo can be attached to; "citation" is a cited work, "event" one citation event, "pair" two thinkers ("3-5")
ENTITIES = ("citation", "event", "person", "work", "thinker", "hypothesis", "school", "pair")


def now():
    return datetime.now(timezone.utc)


def new_uid() -> str:
    return uuid.uuid4().hex[:16]


class Memo(Base):
    __tablename__ = "memos"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    uid: Mapped[str] = mapped_column(String(32), default=new_uid)
    title: Mapped[str] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text, default="")  # markdown; citations are [@w12, p. 43] (held) / [@c5] (cited)
    kind: Mapped[str] = mapped_column(String(10), default="memo")
    generator: Mapped[str] = mapped_column(String(30), default="")  # author_analysis | pair_memo | outline | ask | ""
    ai_generated: Mapped[bool] = mapped_column(Boolean, default=False)  # the current text came from a language model
    ai_model: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    pinned: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class MemoAttachment(Base):
    __tablename__ = "memo_attachments"
    id: Mapped[int] = mapped_column(primary_key=True)
    memo_id: Mapped[int] = mapped_column(ForeignKey("memos.id", ondelete="CASCADE"), index=True)
    entity: Mapped[str] = mapped_column(String(12))
    ref: Mapped[str] = mapped_column(String(40))  # the entity's id (for a pair: "<lower id>-<higher id>")


class MemoVersion(Base):
    """A saved state of a memo, written on every save that changes it."""
    __tablename__ = "memo_versions"
    id: Mapped[int] = mapped_column(primary_key=True)
    memo_id: Mapped[int] = mapped_column(ForeignKey("memos.id", ondelete="CASCADE"), index=True)
    n: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text, default="")
    source: Mapped[str] = mapped_column(String(12), default="edit")  # created | edit | generated | restore
    method: Mapped[str] = mapped_column(String(10), default="")  # for generated text: llm | heuristic
    ai_generated: Mapped[bool] = mapped_column(Boolean, default=False)
    ai_model: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
