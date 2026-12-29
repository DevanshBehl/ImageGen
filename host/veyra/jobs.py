"""Durable queue. Every state change is a conditional UPDATE, so races cannot apply twice."""
from __future__ import annotations

import secrets
import statistics

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .db import Conversation, Image, Job, JobStatus, now_ms
from .profiles import PROFILES, build_prompt

DEFAULT_TITLE = "New conversation"


class Conflict(Exception):
    """The request does not fit the current state; the message is safe to show."""


def submit(db: Session, *, client_key: str, conversation: Conversation, source: Image,
           prompt: str, profile: str, preservation: str, seed: int | None = None,
           mask_id: str | None = None, reference_ids: list[str] | None = None,
           retry_of: str | None = None) -> tuple[Job, bool]:
    """Store a job. Returns (job, created); a repeated client_key returns the first job."""
    if existing := db.scalar(select(Job).where(Job.client_key == client_key)):
        return existing, False
    job = Job(
        client_key=client_key, conversation_id=conversation.id, source_image_id=source.id,
        retry_of=retry_of, prompt=prompt.strip(), preservation=preservation, profile=profile,
        engine_prompt=build_prompt(prompt, preservation, bool(reference_ids)), mask_id=mask_id,
        reference_ids=reference_ids or [], settings=PROFILES[profile].settings,
        seed=secrets.randbelow(2**48) if seed is None else seed,
        position=(db.scalar(select(func.max(Job.position))) or 0) + 1)
    db.add(job)
    conversation.updated_at = now_ms()
    if conversation.title == DEFAULT_TITLE:
        line = " ".join(prompt.split())
        conversation.title = line if len(line) <= 60 else line[:59].rstrip() + "…"
    try:
        db.commit()
    except IntegrityError:
        db.rollback()  # the same request arrived twice at once
        existing = db.scalar(select(Job).where(Job.client_key == client_key))
        if existing is None:
            raise
        return existing, False
    return job, True


def move(db: Session, job_id: str, start: JobStatus, end: JobStatus, **values: object) -> bool:
    done = db.execute(update(Job).where(Job.id == job_id, Job.status == start)
                      .values(status=end, **values).execution_options(synchronize_session=False))
    db.commit()
    return done.rowcount == 1


def next_queued(db: Session) -> Job | None:
    return db.scalar(select(Job).where(Job.status == JobStatus.QUEUED)
                     .order_by(Job.position).limit(1))


def request_cancel(db: Session, job_id: str) -> str | None:
    """Cancel a queued job now, or ask a running one to stop. None if it already ended."""
    if move(db, job_id, JobStatus.QUEUED, JobStatus.CANCELLED, finished_at=now_ms()):
        return "cancelled"
    asked = db.execute(update(Job).where(Job.id == job_id, Job.status == JobStatus.RUNNING)
                       .values(cancel_requested=True).execution_options(synchronize_session=False))
    db.commit()
    return "stopping" if asked.rowcount else None


def reorder(db: Session, ids: list[str]) -> None:
    queued = list(db.scalars(select(Job).where(Job.status == JobStatus.QUEUED)))
    if len(ids) != len(queued) or set(ids) != {j.id for j in queued}:
        raise Conflict("The queue has changed. Refresh and try again.")
    by_id = {j.id: j for j in queued}
    for job_id, position in zip(ids, sorted(j.position for j in queued), strict=True):
        by_id[job_id].position = position
    db.commit()


def recover(db: Session) -> int:
    """After a restart: queued jobs stay queued; a running job is never silently rerun."""
    done = db.execute(update(Job).where(Job.status == JobStatus.RUNNING).values(
        status=JobStatus.INTERRUPTED, finished_at=now_ms(),
        error="VEYRA stopped while this edit was running."))
    db.commit()
    return done.rowcount


def estimate_seconds(db: Session, profile: str) -> int:
    rows = db.execute(select(Job.started_at, Job.finished_at).where(
        Job.profile == profile, Job.status == JobStatus.COMPLETED)
        .order_by(Job.finished_at.desc()).limit(10)).all()
    if not rows:
        return PROFILES[profile].typical_seconds
    return round(statistics.median(end - start for start, end in rows) / 1000)
