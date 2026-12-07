"""Tables for collaboration: users, membership, invites, comments, activity, share links, sync remotes."""
from __future__ import annotations

import json
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ...db import Base

ROLES = ("viewer", "editor", "owner")
RANK = {"viewer": 1, "editor": 2, "owner": 3}


def now():
    return datetime.now(timezone.utc)


def aware(dt: datetime | None) -> datetime | None:
    return dt if dt is None or dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def iso(dt: datetime | None) -> str | None:
    return aware(dt).isoformat() if dt else None


def _pid():
    return mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)


class User(Base):
    __tablename__ = "collab_users"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(200), default="")
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)  # sha256 of the bearer token
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    last_seen: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ProjectMember(Base):
    __tablename__ = "collab_members"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = _pid()
    user_id: Mapped[int] = mapped_column(ForeignKey("collab_users.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(10), default="viewer")
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    __table_args__ = (UniqueConstraint("project_id", "user_id"),)


class Invite(Base):
    __tablename__ = "collab_invites"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = _pid()
    role: Mapped[str] = mapped_column(String(10), default="viewer")
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    note: Mapped[str] = mapped_column(String(200), default="")
    created_by: Mapped[int | None] = mapped_column(ForeignKey("collab_users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    used_by: Mapped[int | None] = mapped_column(ForeignKey("collab_users.id", ondelete="SET NULL"), nullable=True)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)


class Comment(Base):
    __tablename__ = "collab_comments"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = _pid()
    entity: Mapped[str] = mapped_column(String(30), index=True)  # memo | hypothesis | school | thinker | person | event | triage …
    entity_id: Mapped[str] = mapped_column(String(80), index=True)
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("collab_comments.id", ondelete="CASCADE"), nullable=True, index=True)
    author_id: Mapped[int | None] = mapped_column(ForeignKey("collab_users.id", ondelete="SET NULL"), nullable=True)
    author_name: Mapped[str] = mapped_column(String(120), default="")
    body: Mapped[str] = mapped_column(Text, default="")
    resolved: Mapped[bool] = mapped_column(Boolean, default=False)
    suggestion: Mapped[str] = mapped_column(Text, default="")  # JSON {field, original, proposed}, or empty
    suggestion_status: Mapped[str] = mapped_column(String(12), default="")  # pending | accepted | rejected
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    def get_suggestion(self) -> dict | None:
        try:
            return json.loads(self.suggestion) if self.suggestion else None
        except ValueError:
            return None


class ActivityEvent(Base):
    __tablename__ = "collab_activity"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = _pid()
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    user_name: Mapped[str] = mapped_column(String(120), default="")
    action: Mapped[str] = mapped_column(String(40))
    entity: Mapped[str] = mapped_column(String(30), default="")
    entity_id: Mapped[str] = mapped_column(String(80), default="")
    summary: Mapped[str] = mapped_column(Text, default="")
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)


class ShareLink(Base):
    __tablename__ = "collab_shares"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = _pid()
    kind: Mapped[str] = mapped_column(String(20))  # universe | compare | triage | school | memo | hypothesis | view
    title: Mapped[str] = mapped_column(String(300))
    route: Mapped[str] = mapped_column(Text, default="")  # where it came from in the app
    snapshot: Mapped[str] = mapped_column(Text, default="null")  # JSON captured when the link was made
    scope: Mapped[str] = mapped_column(String(10), default="link")  # private | link | public
    token: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    created_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_by_name: Mapped[str] = mapped_column(String(120), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)
    views: Mapped[int] = mapped_column(Integer, default=0)


class SyncRemote(Base):
    __tablename__ = "collab_remotes"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = _pid()
    name: Mapped[str] = mapped_column(String(120))
    base_url: Mapped[str] = mapped_column(String(500))
    token: Mapped[str] = mapped_column(String(300), default="")  # bearer token for the other server, if it needs one
    corpus: Mapped[bool] = mapped_column(Boolean, default=True)  # send the held texts too
    last_pushed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_pulled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(10), default="never")  # never | ok | error
    last_error: Mapped[str] = mapped_column(Text, default="")


class ProjectUid(Base):
    """A project's identity across installs, so sync can tell "the same project" on the other side."""
    __tablename__ = "collab_uids"
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    uid: Mapped[str] = mapped_column(String(40), unique=True, index=True)
