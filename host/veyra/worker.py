"""Runs queued jobs one at a time on a single thread that owns the engine."""
from __future__ import annotations

import logging
import os
import subprocess
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from enum import StrEnum
from pathlib import Path

from sqlalchemy import update
from sqlalchemy.orm import sessionmaker
from studio_inference import memory
from studio_inference.engine import (
    EngineError, EngineState, GenerationCancelled, GenerationRequest, ImageInferenceEngine,
    Progress)

from . import jobs, preferences
from .db import Conversation, Image, Job, JobStatus, new_id, now_ms
from .events import Hub
from .store import ImageStore

log = logging.getLogger("veyra.worker")

STAGES = {
    "TextEncodeQwenImage21": "reading", "KSampler": "generating",
    "VAEDecode": "finishing", "SaveImage": "finishing",
}


class HostState(StrEnum):
    IDLE = "idle"
    STARTING = "starting"
    BUSY = "busy"
    WAITING_FOR_MEMORY = "waiting_for_memory"
    PAUSED = "paused"  # the engine could not start; jobs stay queued until resume()


class Worker:
    def __init__(self, sessions: sessionmaker, engine: ImageInferenceEngine, store: ImageStore,
                 hub: Hub, *, keep_awake: bool = True,
                 available_gib: Callable[[], float] = lambda: memory.snapshot().available_gib,
                 memory_retry: float = 15):
        self.sessions, self.engine, self.store, self.hub = sessions, engine, store, hub
        self.keep_awake = keep_awake
        self.available_gib = available_gib
        self.memory_retry = memory_retry
        self.state = HostState.IDLE
        self.problem: str | None = None
        self._wake = threading.Event()
        self._stopping = threading.Event()
        self._cancel = threading.Event()
        self._last_used = time.monotonic()
        self._thread = threading.Thread(target=self._loop, name="veyra-worker", daemon=True)

    def start(self) -> None:
        with self.sessions() as db:
            jobs.recover(db)
        self._thread.start()

    def stop(self) -> None:
        self._stopping.set()
        self._wake.set()
        self.engine.abort()
        self._thread.join(30)
        self.engine.unload()

    def wake(self) -> None:
        self._wake.set()

    def resume(self) -> None:
        if self.state is HostState.PAUSED:
            self._set(HostState.IDLE)
            self.wake()

    def cancel(self, job_id: str) -> str | None:
        with self.sessions() as db:
            outcome = jobs.request_cancel(db, job_id)
        if outcome == "stopping":
            # Only one job runs at a time, and the flag is cleared before each one is claimed.
            self._cancel.set()
        if outcome:
            self._announce(job_id)
        return outcome

    # loop --------------------------------------------------------------------

    def _loop(self) -> None:
        while not self._stopping.is_set():
            self._wake.clear()
            try:
                wait = self._tick()
            except Exception:
                log.exception("Worker error")
                self._set(HostState.PAUSED, "VEYRA hit an unexpected problem. See the host log.")
                wait = 5
            if wait:
                self._wake.wait(wait)

    def _tick(self) -> float:
        """Do one thing; return how long to wait before looking again."""
        if self.state is HostState.PAUSED:
            return 5
        with self.sessions() as db:
            job = jobs.next_queued(db)
            prefs = preferences.load(db)
        if job is None:
            self._set(HostState.IDLE)
            idle = time.monotonic() - self._last_used
            if self.engine.get_status() is not EngineState.STOPPED \
                    and idle > prefs.idle_unload_minutes * 60:
                self.engine.unload()
            return 5
        if self.engine.get_status() is not EngineState.READY:
            if self.available_gib() < prefs.min_available_gib:
                self._set(HostState.WAITING_FOR_MEMORY,
                          "Close some apps to free memory. The edit will then start by itself.")
                return self.memory_retry
            self._set(HostState.STARTING)
            try:
                self.engine.load()
            except EngineError as exc:
                if not self._stopping.is_set():
                    log.error("Engine did not start: %s", exc)
                    self._set(HostState.PAUSED, _brief(exc))
                return 0
        self._run(job)
        return 0

    def _run(self, job: Job) -> None:
        if self._stopping.is_set():
            return
        self._cancel.clear()
        with self.sessions() as db:
            if not jobs.move(db, job.id, JobStatus.QUEUED, JobStatus.RUNNING,
                             started_at=now_ms(), stage="preparing",
                             runtime=self.engine.describe()):
                return  # cancelled in the meantime
            source = self._path(db.get(Image, job.source_image_id))
            references = tuple(self._path(db.get(Image, i)) for i in job.reference_ids or ())
        mask = self.store.path(job.mask_id, "png") if job.mask_id else None
        self._set(HostState.BUSY)
        self._announce(job.id)
        image_id = new_id()
        try:
            with _awake(self.keep_awake):
                result = self.engine.generate(
                    GenerationRequest(job.engine_prompt, source, job.seed, references,
                                      job.settings),
                    lambda p: self._progress(job.id, p), self._cancel)
            stored = self.store.add_output(image_id, result.image, source, mask)
            self._complete(job, image_id, stored)
        except GenerationCancelled:
            self._finish(job.id, JobStatus.CANCELLED)
        except EngineError as exc:
            if self._stopping.is_set():
                self._finish(job.id, JobStatus.INTERRUPTED,
                             "VEYRA stopped while this edit was running.")
            else:
                log.error("Job %s failed: %s", job.id, exc)
                self._finish(job.id, JobStatus.FAILED, _brief(exc))
        except Exception:
            log.exception("Job %s failed while saving", job.id)
            self.store.delete(image_id, "png")
            self._finish(job.id, JobStatus.FAILED, "The result could not be saved.")
        finally:
            self._last_used = time.monotonic()

    def _path(self, image: Image) -> Path:
        return self.store.path(image.id, image.format)

    def _complete(self, job: Job, image_id: str, stored) -> None:
        with self.sessions.begin() as db:
            db.add(Image(id=image_id, conversation_id=job.conversation_id, job_id=job.id,
                         parent_id=job.source_image_id, kind="generated", format=stored.format,
                         width=stored.width, height=stored.height, bytes=stored.bytes))
            db.execute(update(Job).where(Job.id == job.id).values(
                status=JobStatus.COMPLETED, finished_at=now_ms(), stage=None))
            # Follow the new result, unless the user picked another version while waiting.
            db.execute(update(Conversation).where(
                Conversation.id == job.conversation_id,
                Conversation.active_image_id == job.source_image_id,
            ).values(active_image_id=image_id))
            db.execute(update(Conversation).where(Conversation.id == job.conversation_id)
                       .values(updated_at=now_ms()))
        self._announce(job.id)

    def _finish(self, job_id: str, status: JobStatus, error: str | None = None) -> None:
        with self.sessions() as db:
            jobs.move(db, job_id, JobStatus.RUNNING, status,
                      finished_at=now_ms(), stage=None, error=error)
        self._announce(job_id)

    def _progress(self, job_id: str, progress: Progress) -> None:
        stage = STAGES.get(progress.stage, "preparing")
        with self.sessions.begin() as db:
            db.execute(update(Job).where(Job.id == job_id).values(
                stage=stage, step=progress.step, total_steps=progress.total))
        self._announce(job_id)

    def _announce(self, job_id: str) -> None:
        with self.sessions() as db:
            if job := db.get(Job, job_id):
                self.hub.publish("job", id=job.id, conversation_id=job.conversation_id,
                                 status=job.status, stage=job.stage, step=job.step,
                                 total_steps=job.total_steps,
                                 cancel_requested=job.cancel_requested)

    def _set(self, state: HostState, problem: str | None = None) -> None:
        if (state, problem) != (self.state, self.problem):
            self.state, self.problem = state, problem
            self.hub.publish("host", state=state, problem=problem)


def _brief(exc: Exception) -> str:
    return str(exc).strip().splitlines()[0][:300]


@contextmanager
def _awake(enabled: bool) -> Iterator[None]:
    """Keep the Mac and its display awake: with the display off, edits ran over twice as slowly."""
    if not enabled:
        yield
        return
    proc = subprocess.Popen(["/usr/bin/caffeinate", "-d", "-i", "-s", "-w", str(os.getpid())])
    try:
        yield
    finally:
        proc.terminate()
        proc.wait()
