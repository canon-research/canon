"""Tables for schools of thought (DESIGN.md §3.7)."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ...db import Base

CIRCLES = ("founder", "member", "associate")


def now():
    return datetime.now(timezone.utc)


class School(Base):
    __tablename__ = "schools"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    color: Mapped[str] = mapped_column(String(20), default="#6ea8fe")
    created_by: Mapped[str] = mapped_column(String(10), default="human")  # human | ai
    source: Mapped[str] = mapped_column(String(200), default="")  # provenance note: where the school came from
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)
    __table_args__ = (UniqueConstraint("project_id", "name"),)


class SchoolEdge(Base):
    """parent -> child: the child is a sub-school of the parent. A child may have several parents (a DAG)."""
    __tablename__ = "school_edges"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    parent_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), index=True)
    child_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), index=True)
    added_by: Mapped[str] = mapped_column(String(10), default="human")
    source: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    __table_args__ = (UniqueConstraint("parent_id", "child_id"),)


class SchoolMember(Base):
    """A cited person in a school. Any person in the corpus can be a member, not only thinkers whose texts we hold."""
    __tablename__ = "school_members"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), index=True)
    person_id: Mapped[int] = mapped_column(ForeignKey("persons.id", ondelete="CASCADE"), index=True)
    circle: Mapped[str] = mapped_column(String(12), default="member")  # founder | member | associate
    added_by: Mapped[str] = mapped_column(String(10), default="human")
    source: Mapped[str] = mapped_column(String(200), default="")
    note: Mapped[str] = mapped_column(Text, default="")
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    __table_args__ = (UniqueConstraint("school_id", "person_id"),)


class SchoolEvent(Base):
    """History of changes, for growth tracking and for showing what changed."""
    __tablename__ = "school_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20))  # school_created | renamed | member_added | member_removed | edge_added | edge_removed
    person_id: Mapped[int | None] = mapped_column(ForeignKey("persons.id", ondelete="SET NULL"), nullable=True)
    other_school_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # the other end of an edge
    label: Mapped[str] = mapped_column(String(300), default="")  # readable text kept even if the target is later deleted
    by: Mapped[str] = mapped_column(String(10), default="human")
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)


class SchoolList(Base):
    """A saved list of citing papers or citing authors from a school's analysis."""
    __tablename__ = "school_lists"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(10), default="papers")  # papers | authors
    items: Mapped[str] = mapped_column(Text, default="[]")  # JSON list of work ids or thinker ids
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
