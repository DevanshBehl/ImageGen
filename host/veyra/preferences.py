"""User settings stored in the database."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from .db import Setting


class Preferences(BaseModel):
    model_config = ConfigDict(extra="forbid")

    default_profile: Literal["fast", "quality", "detail"] = "detail"
    default_preservation: Literal["off", "standard", "strong"] = "standard"
    # Frees about 10 GB; the next edit then loads the models again.
    idle_unload_minutes: int = Field(default=10, ge=1, le=1440)
    # Loading was only tested from about 12.6 GiB available upwards.
    min_available_gib: float = Field(default=12, ge=0, le=20)
    # Off: only this Mac's own browser is served, even if a proxy is running.
    remote_access: bool = False
    # The one host name accepted from outside, e.g. my-mac.example.ts.net
    remote_host: str = Field(default="", max_length=253, pattern=r"^([a-z0-9-]+(\.[a-z0-9-]+)+)?$")


def load(db: Session) -> Preferences:
    return Preferences(**{s.key: s.value for s in db.query(Setting)})


def save(db: Session, prefs: Preferences) -> None:
    for key, value in prefs.model_dump().items():
        db.merge(Setting(key=key, value=value))
    db.commit()
