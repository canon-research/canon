"""Cohort tables: a named school or debate tested against one thinker, and its members."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from ...db import Base


def now():
    return datetime.now(timezone.utc)


STATUSES = ("draft", "planned", "members", "checked", "dossiers", "done", "stopped")
CIRCLES = ("founder", "member", "associate")


class Cohort(Base):
    __tablename__ = "cohorts"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    phrase: Mapped[str] = mapped_column(String(300))
    thinker_id: Mapped[int] = mapped_column(ForeignKey("thinkers.id", ondelete="CASCADE"), index=True)
    plan: Mapped[str] = mapped_column(Text, default="")
    plan_model: Mapped[str] = mapped_column(String(120), default="")
    thesis: Mapped[str] = mapped_column(Text, default="")
    memo: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="draft")
    stopped_from: Mapped[str] = mapped_column(String(20), default="")  # status to resume at after a stop
    cap_usd: Mapped[float] = mapped_column(Float, default=10.0)
    estimate_usd: Mapped[float] = mapped_column(Float, default=0.0)
    spent_usd: Mapped[float] = mapped_column(Float, default=0.0)
    steps: Mapped[str] = mapped_column(Text, default="{}")  # JSON: step -> {method, model, cost_usd, note, at}
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class CohortMember(Base):
    __tablename__ = "cohort_members"
    id: Mapped[int] = mapped_column(primary_key=True)
    cohort_id: Mapped[int] = mapped_column(ForeignKey("cohorts.id", ondelete="CASCADE"), index=True)
    person_id: Mapped[int | None] = mapped_column(ForeignKey("persons.id", ondelete="SET NULL"), nullable=True)
    name: Mapped[str] = mapped_column(String(250))  # as proposed; the person's display name once matched
    circle: Mapped[str] = mapped_column(String(20), default="member")  # founder | member | associate
    origin: Mapped[str] = mapped_column(String(20), default="human")  # ai | rule | human | school
    why: Mapped[str] = mapped_column(Text, default="")
    match_note: Mapped[str] = mapped_column(String(200), default="")  # "matched by initial", "no match in the ledger"
    engaged: Mapped[bool] = mapped_column(Boolean, default=False)
    checked: Mapped[bool] = mapped_column(Boolean, default=False)
    events: Mapped[int] = mapped_column(Integer, default=0)
    texts: Mapped[int] = mapped_column(Integer, default=0)
    year_first: Mapped[int | None] = mapped_column(Integer, nullable=True)
    year_last: Mapped[int | None] = mapped_column(Integer, nullable=True)
    works_held: Mapped[int] = mapped_column(Integer, default=0)
    works_cited: Mapped[int] = mapped_column(Integer, default=0)
    lenses: Mapped[str] = mapped_column(Text, default="[]")  # JSON list
    dossier: Mapped[str] = mapped_column(Text, default="")
    dossier_model: Mapped[str] = mapped_column(String(120), default="")
    dossier_cost: Mapped[float] = mapped_column(Float, default=0.0)
    pair_status: Mapped[str] = mapped_column(String(20), default="pending")  # pending | done | skipped
    decision: Mapped[str] = mapped_column(String(10), default="keep")  # keep | strike
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
