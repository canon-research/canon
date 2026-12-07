"""Tables for hypothesis and claim tracking (DESIGN.md §3.8)."""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from ...db import Base

STATUSES = ("open", "supported", "weakened", "rejected", "parked")
STANCES = ("support", "weaken", "contradict", "irrelevant")
TARGETS = ("event", "page", "memo", "passage")


def now():
    return datetime.now(timezone.utc)


def new_uid() -> str:
    return uuid.uuid4().hex[:16]


class Hypothesis(Base):
    __tablename__ = "hypotheses"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    uid: Mapped[str] = mapped_column(String(32), default=new_uid)  # portable identity inside a project export
    title: Mapped[str] = mapped_column(String(300))
    statement: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="open")
    confidence: Mapped[float] = mapped_column(Float, default=0.5)  # set by the user, 0-1
    tags: Mapped[str] = mapped_column(Text, default="[]")  # JSON list
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)

    def tag_list(self) -> list[str]:
        try:
            return list(json.loads(self.tags or "[]"))
        except ValueError:
            return []


class HypothesisRevision(Base):
    """One saved state of a hypothesis: written on creation and on every change of statement, status or confidence."""
    __tablename__ = "hypothesis_revisions"
    id: Mapped[int] = mapped_column(primary_key=True)
    hypothesis_id: Mapped[int] = mapped_column(ForeignKey("hypotheses.id", ondelete="CASCADE"), index=True)
    n: Mapped[int] = mapped_column(Integer)
    statement: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20))
    confidence: Mapped[float] = mapped_column(Float)
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class EvidenceLink(Base):
    __tablename__ = "evidence_links"
    id: Mapped[int] = mapped_column(primary_key=True)
    hypothesis_id: Mapped[int] = mapped_column(ForeignKey("hypotheses.id", ondelete="CASCADE"), index=True)
    target_type: Mapped[str] = mapped_column(String(10))  # event | page | memo | passage
    target_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)  # event id or memo id
    work_id: Mapped[Optional[int]] = mapped_column(ForeignKey("works.id", ondelete="SET NULL"), nullable=True)
    page: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    quote: Mapped[str] = mapped_column(Text, default="")  # quoted passage text
    stance: Mapped[str] = mapped_column(String(12))
    note: Mapped[str] = mapped_column(Text, default="")
    added_by: Mapped[str] = mapped_column(String(8), default="human")  # human | ai
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class ClaimTest(Base):
    """One run of "test this claim against the corpus", kept so it can be revisited."""
    __tablename__ = "claim_tests"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    hypothesis_id: Mapped[Optional[int]] = mapped_column(ForeignKey("hypotheses.id", ondelete="CASCADE"), nullable=True, index=True)
    claim: Mapped[str] = mapped_column(Text)
    thinker_ids: Mapped[str] = mapped_column(Text, default="[]")
    results: Mapped[str] = mapped_column(Text, default="[]")  # JSON list of passages with stance and reason
    counts: Mapped[str] = mapped_column(Text, default="{}")
    summary: Mapped[str] = mapped_column(Text, default="")
    ai: Mapped[str] = mapped_column(Text, default="{}")  # AI meta for the classification and the summary
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
