from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from ...db import Base


def now():
    return datetime.now(timezone.utc)


class Bundle(Base):
    """A named reading list: held texts to open, and works still to find."""
    __tablename__ = "bundles"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(300))
    description: Mapped[str] = mapped_column(Text, default="")
    origin: Mapped[str] = mapped_column(String(12), default="manual")  # manual | footnote | search | cohort
    origin_ref: Mapped[int | None] = mapped_column(Integer, nullable=True)  # citation event id for footnote bundles
    origin_query: Mapped[str] = mapped_column(Text, default="")  # search text, or cohort phrase
    outline: Mapped[str] = mapped_column(Text, default="[]")  # JSON: [{"index": 1, "title": "...", "method": "..."}]
    status: Mapped[str] = mapped_column(String(10), default="current")  # current | stale
    assembled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    fingerprint: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class BundleItem(Base):
    __tablename__ = "bundle_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    bundle_id: Mapped[int] = mapped_column(ForeignKey("bundles.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(12))  # held_work | cited_work | external
    ref_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # Work.id or CitedWork.id
    title: Mapped[str] = mapped_column(String(600), default="")  # for external: the free citation text
    year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    authors: Mapped[str] = mapped_column(String(400), default="")
    role: Mapped[str] = mapped_column(String(12), default="other")  # citing | cited | cociting | critique | context | other
    must: Mapped[bool] = mapped_column(Boolean, default=False)
    acquisition: Mapped[str] = mapped_column(String(14), default="wanted")  # wanted | arrived | being_fetched | not_found
    read: Mapped[bool] = mapped_column(Boolean, default=False)
    manual: Mapped[bool] = mapped_column(Boolean, default=False)  # added by hand: kept when the bundle is rebuilt
    section_index: Mapped[int] = mapped_column(Integer, default=0)  # 0 = not yet in the outline
    order: Mapped[int] = mapped_column(Integer, default=0)
    note: Mapped[str] = mapped_column(Text, default="")
