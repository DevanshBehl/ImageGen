"""Device pairing. The Mac's own browser and a phone use the same mechanism."""
from __future__ import annotations

import hashlib
import secrets
import threading
import time
from collections import deque

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from .db import Device, PairingCode, now_ms

COOKIE = "veyra_device"
CODE_LIFETIME_MS = 5 * 60 * 1000
ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O or 1/I


def _hash(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def create_code(db: Session) -> str:
    code = "".join(secrets.choice(ALPHABET) for _ in range(8))
    db.execute(delete(PairingCode).where(PairingCode.expires_at < now_ms()))
    db.add(PairingCode(code_hash=_hash(code), expires_at=now_ms() + CODE_LIFETIME_MS))
    db.commit()
    return code


def code_active(db: Session) -> bool:
    return db.scalar(select(PairingCode.code_hash).where(
        PairingCode.expires_at >= now_ms()).limit(1)) is not None


def pair(db: Session, code: str, name: str) -> tuple[Device, str] | None:
    """Exchange a code for a device token. Each code works once."""
    normal = code.upper().replace("-", "").replace(" ", "")
    used = db.execute(delete(PairingCode).where(
        PairingCode.code_hash == _hash(normal), PairingCode.expires_at >= now_ms()))
    if used.rowcount != 1:
        return None
    token = secrets.token_urlsafe(32)
    device = Device(name=name, token_hash=_hash(token))
    db.add(device)
    db.commit()
    return device, token


def authenticate(db: Session, token: str | None) -> Device | None:
    if not token:
        return None
    device = db.scalar(select(Device).where(
        Device.token_hash == _hash(token), Device.revoked_at.is_(None)))
    if device and now_ms() - device.last_seen_at > 60_000:
        db.execute(update(Device).where(Device.id == device.id).values(last_seen_at=now_ms()))
        db.commit()
    return device


class FailureLimit:
    """Slows code guessing across all clients, since a proxy hides their addresses."""

    def __init__(self, limit: int = 10, window: float = 600):
        self.limit, self.window = limit, window
        self._failures: deque[float] = deque()
        self._lock = threading.Lock()

    def blocked(self) -> bool:
        with self._lock:
            while self._failures and time.monotonic() - self._failures[0] > self.window:
                self._failures.popleft()
            return len(self._failures) >= self.limit

    def record(self) -> None:
        with self._lock:
            self._failures.append(time.monotonic())
