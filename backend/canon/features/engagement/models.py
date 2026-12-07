"""Engagement tables: per-project schemas, judgments and their audit history."""
from __future__ import annotations

import json
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from ...db import Base


def now():
    return datetime.now(timezone.utc)


class EngagementSchema(Base):
    """A vocabulary for judging engagement: an ordered depth scale and a set of relation labels."""
    __tablename__ = "engagement_schemas"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    depths: Mapped[str] = mapped_column(Text, default="[]")     # JSON [{key, label, weight}] deepest first
    relations: Mapped[str] = mapped_column(Text, default="[]")  # JSON [{key, label, cues: [phrase]}]
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)  # the built-in schema (cannot be deleted)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

    def depth_list(self) -> list[dict]:
        return json.loads(self.depths or "[]")

    def relation_list(self) -> list[dict]:
        return json.loads(self.relations or "[]")


class EngagementJudgment(Base):
    """How deeply one thinker engages one cited person (cited_work_id NULL) or one of that person's works."""
    __tablename__ = "engagement_judgments"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    schema_id: Mapped[int] = mapped_column(ForeignKey("engagement_schemas.id", ondelete="CASCADE"), index=True)
    thinker_id: Mapped[int] = mapped_column(ForeignKey("thinkers.id", ondelete="CASCADE"), index=True)
    person_id: Mapped[int] = mapped_column(ForeignKey("persons.id", ondelete="CASCADE"), index=True)
    cited_work_id: Mapped[int | None] = mapped_column(ForeignKey("cited_works.id", ondelete="CASCADE"), nullable=True)
    depth: Mapped[str] = mapped_column(String(40), default="not_assessed")
    relations: Mapped[str] = mapped_column(Text, default="[]")  # JSON [{label, event_ids}]
    rationale: Mapped[str] = mapped_column(Text, default="")
    summary: Mapped[str] = mapped_column(String(400), default="")
    evidence: Mapped[str] = mapped_column(Text, default="[]")  # JSON [event id]: the passages behind the depth
    located: Mapped[int] = mapped_column(Integer, default=0)   # citation records the judge actually saw
    total: Mapped[int] = mapped_column(Integer, default=0)     # citation records that exist
    method: Mapped[str] = mapped_column(String(20), default="rules")  # rules | llm | human
    model: Mapped[str] = mapped_column(String(80), default="")
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    status: Mapped[str] = mapped_column(String(20), default="auto")  # auto | human
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)
    __table_args__ = (Index("ix_eng_lookup", "project_id", "thinker_id", "person_id"),)

    def relation_list(self) -> list[dict]:
        return json.loads(self.relations or "[]")

    def evidence_ids(self) -> list[int]:
        return json.loads(self.evidence or "[]")


class EngagementHistory(Base):
    """Audit trail: every change to a judgment, who made it and what it was before."""
    __tablename__ = "engagement_history"
    id: Mapped[int] = mapped_column(primary_key=True)
    judgment_id: Mapped[int] = mapped_column(ForeignKey("engagement_judgments.id", ondelete="CASCADE"), index=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    actor: Mapped[str] = mapped_column(String(40))   # "rules" | "llm:<model>" | "human"
    action: Mapped[str] = mapped_column(String(20))  # created | rerun | override
    before: Mapped[str] = mapped_column(Text, default="{}")  # JSON snapshot of depth, relations, rationale
    after: Mapped[str] = mapped_column(Text, default="{}")
