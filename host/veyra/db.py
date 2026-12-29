"""Schema and database access. Times are UTC milliseconds."""
from __future__ import annotations

import time
import uuid
from enum import StrEnum
from pathlib import Path

from alembic import command
from alembic.config import Config as AlembicConfig
from sqlalchemy import JSON, Engine, ForeignKey, Index, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker


def now_ms() -> int:
    return time.time_ns() // 1_000_000


def new_id() -> str:
    return uuid.uuid4().hex


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    INTERRUPTED = "interrupted"


ACTIVE = (JobStatus.QUEUED, JobStatus.RUNNING)


class Base(DeclarativeBase):
    pass


class Conversation(Base):
    __tablename__ = "conversations"
    id: Mapped[str] = mapped_column(primary_key=True, default=new_id)
    title: Mapped[str]
    # The version the next edit starts from. Checked in code: images also refer to conversations.
    active_image_id: Mapped[str | None]
    created_at: Mapped[int] = mapped_column(default=now_ms)
    updated_at: Mapped[int] = mapped_column(default=now_ms, index=True)


class Image(Base):
    """An immutable version. Deleting removes the files and keeps the row, so history holds."""
    __tablename__ = "images"
    id: Mapped[str] = mapped_column(primary_key=True, default=new_id)
    conversation_id: Mapped[str] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), index=True)
    parent_id: Mapped[str | None] = mapped_column(ForeignKey("images.id"))
    job_id: Mapped[str | None] = mapped_column(ForeignKey("jobs.id"), unique=True)
    kind: Mapped[str]  # original | generated | reference
    original_name: Mapped[str | None]
    # Set by the client, so a retried upload cannot add the photo twice.
    upload_key: Mapped[str | None] = mapped_column(unique=True, index=True)
    format: Mapped[str]  # png | jpg | webp
    width: Mapped[int]
    height: Mapped[int]
    bytes: Mapped[int]
    created_at: Mapped[int] = mapped_column(default=now_ms)
    deleted_at: Mapped[int | None]


class Mask(Base):
    """White marks where an edit may change its source image. Never modified once stored."""
    __tablename__ = "masks"
    id: Mapped[str] = mapped_column(primary_key=True, default=new_id)
    conversation_id: Mapped[str] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), index=True)
    source_image_id: Mapped[str] = mapped_column(ForeignKey("images.id"))
    created_at: Mapped[int] = mapped_column(default=now_ms)


class Job(Base):
    """One user turn: an instruction applied to an explicit source version."""
    __tablename__ = "jobs"
    __table_args__ = (Index("ix_jobs_queue", "status", "position"),)
    id: Mapped[str] = mapped_column(primary_key=True, default=new_id)
    conversation_id: Mapped[str] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), index=True)
    source_image_id: Mapped[str] = mapped_column(ForeignKey("images.id"))
    mask_id: Mapped[str | None] = mapped_column(ForeignKey("masks.id"))
    reference_ids: Mapped[list | None] = mapped_column(JSON)
    retry_of: Mapped[str | None] = mapped_column(ForeignKey("jobs.id"))
    # Set by the client, so a resend after a lost connection cannot start a second generation.
    client_key: Mapped[str] = mapped_column(unique=True)
    prompt: Mapped[str]
    engine_prompt: Mapped[str]
    preservation: Mapped[str]
    profile: Mapped[str]
    settings: Mapped[dict] = mapped_column(JSON)
    seed: Mapped[int]
    runtime: Mapped[dict | None] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(default=JobStatus.QUEUED)
    position: Mapped[int]
    stage: Mapped[str | None]
    step: Mapped[int | None]
    total_steps: Mapped[int | None]
    cancel_requested: Mapped[bool] = mapped_column(default=False)
    error: Mapped[str | None]
    created_at: Mapped[int] = mapped_column(default=now_ms)
    started_at: Mapped[int | None]
    finished_at: Mapped[int | None]


class Device(Base):
    __tablename__ = "devices"
    id: Mapped[str] = mapped_column(primary_key=True, default=new_id)
    name: Mapped[str]
    token_hash: Mapped[str] = mapped_column(unique=True)
    created_at: Mapped[int] = mapped_column(default=now_ms)
    last_seen_at: Mapped[int] = mapped_column(default=now_ms)
    revoked_at: Mapped[int | None]


class PairingCode(Base):
    __tablename__ = "pairing_codes"
    code_hash: Mapped[str] = mapped_column(primary_key=True)
    expires_at: Mapped[int]


class Setting(Base):
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(primary_key=True)
    value: Mapped[object] = mapped_column(JSON)


def open_database(path: Path) -> tuple[Engine, sessionmaker]:
    """Open the database, upgrading it to the current schema."""
    engine = create_engine(f"sqlite:///{path}", connect_args={"timeout": 15})

    @event.listens_for(engine, "connect")
    def configure(conn, _):
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA synchronous=FULL")

    config = AlembicConfig()
    config.set_main_option("script_location", str(Path(__file__).parent / "migrations"))
    with engine.begin() as conn:
        config.attributes["connection"] = conn
        command.upgrade(config, "head")
    return engine, sessionmaker(engine, expire_on_commit=False)
