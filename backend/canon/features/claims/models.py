from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from ...db import Base


def now():
    return datetime.now(timezone.utc)


class ClaimCheck(Base):
    """One re-reading of somebody's quotation or interpretation of an author, against the held source."""
    __tablename__ = "claim_checks"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    input_text: Mapped[str] = mapped_column(Text)
    footnote: Mapped[str] = mapped_column(Text, default="")
    source: Mapped[str] = mapped_column(String(10), default="text")  # text | image
    parsed: Mapped[str] = mapped_column(Text, default="{}")  # JSON: the footnote parsed (author, title, year, page)
    work_id: Mapped[int | None] = mapped_column(ForeignKey("works.id", ondelete="SET NULL"), nullable=True)
    page: Mapped[int | None] = mapped_column(Integer, nullable=True)  # file page in the held text
    printed_page: Mapped[str | None] = mapped_column(String(20), nullable=True)
    resolution: Mapped[str] = mapped_column(Text, default="{}")  # JSON: how the work and page were found
    quote: Mapped[str] = mapped_column(Text, default="")
    quote_status: Mapped[str] = mapped_column(String(12), default="none")  # exact | near | missing | none | unchecked
    similarity: Mapped[float | None] = mapped_column(Float, nullable=True)
    diff: Mapped[str] = mapped_column(Text, default="[]")  # JSON word-level diff
    source_excerpt: Mapped[str] = mapped_column(Text, default="")
    verdict: Mapped[str] = mapped_column(String(12), default="unchecked")
    explanation: Mapped[str] = mapped_column(Text, default="")
    method: Mapped[str] = mapped_column(String(12), default="heuristic")  # llm | heuristic
    model: Mapped[str] = mapped_column(String(120), default="")
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
