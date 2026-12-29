"""HTTP and WebSocket API."""
import asyncio
import hashlib
import shutil
from collections.abc import Iterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request, Response, WebSocket
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker
from starlette.staticfiles import StaticFiles
from starlette.websockets import WebSocketDisconnect
from studio_inference.engine import ImageInferenceEngine

from . import auth, jobs, preferences
from .access import AccessBoundary, is_remote
from .config import Config
from .db import ACTIVE, Conversation, Device, Image, Job, JobStatus, Mask, new_id, now_ms
from .events import Hub
from .profiles import PROFILES
from .store import ImageStore, InvalidImage
from .worker import Worker

HEARTBEAT = 25
ProfileName = Literal["fast", "quality", "detail"]
Preservation = Literal["off", "standard", "strong"]


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class DeviceOut(Out):
    id: str
    name: str
    created_at: int
    last_seen_at: int


class ConversationOut(Out):
    id: str
    title: str
    active_image_id: str | None
    created_at: int
    updated_at: int


class ImageOut(Out):
    id: str
    parent_id: str | None
    job_id: str | None
    kind: str
    original_name: str | None
    format: str
    width: int
    height: int
    bytes: int
    created_at: int
    deleted_at: int | None


class JobOut(Out):
    id: str
    conversation_id: str
    source_image_id: str
    mask_id: str | None
    reference_ids: list[str] | None
    retry_of: str | None
    prompt: str
    preservation: str
    profile: str
    settings: dict
    seed: int
    status: str
    position: int
    stage: str | None
    step: int | None
    total_steps: int | None
    cancel_requested: bool
    error: str | None
    runtime: dict | None
    created_at: int
    started_at: int | None
    finished_at: int | None


class ConversationDetail(ConversationOut):
    images: list[ImageOut]
    jobs: list[JobOut]


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class PairIn(Body):
    code: str = Field(min_length=8, max_length=20)
    name: str = Field(min_length=1, max_length=60)


class ConversationPatch(Body):
    title: str | None = Field(default=None, min_length=1, max_length=120)
    active_image_id: str | None = None


class JobIn(Body):
    client_key: str = Field(min_length=16, max_length=64)
    source_image_id: str
    prompt: str = Field(min_length=1, max_length=4000)
    profile: ProfileName | None = None
    preservation: Preservation | None = None
    mask_id: str | None = None
    # One for now: the memory cost of more has not been measured.
    reference_ids: list[str] = Field(default=[], max_length=1)


class RetryIn(Body):
    client_key: str = Field(min_length=16, max_length=64)
    new_seed: bool = False


class OrderIn(Body):
    job_ids: list[str] = Field(max_length=1000)


CSP = ("default-src 'self'; img-src 'self' blob:; object-src 'none'; base-uri 'none'; "
       "form-action 'none'; frame-ancestors 'none'")


def same_origin(headers) -> bool:
    """Browsers send Origin on every cross-site write and WebSocket."""
    origin = headers.get("origin")
    return origin is None or urlsplit(origin).netloc == headers.get("host")


def create_app(config: Config, sessions: sessionmaker, engine: ImageInferenceEngine,
               worker_options: dict | None = None) -> FastAPI:
    hub = Hub()
    store = ImageStore(config.data_dir / "images", config.max_pixels)
    worker = Worker(sessions, engine, store, hub,
                    keep_awake=config.keep_awake, **(worker_options or {}))
    failures = auth.FailureLimit()
    with sessions() as db:
        prefs = preferences.load(db)
    # Kept in memory because it is read on every request.
    remote = {"host": prefs.remote_host if prefs.remote_access else None}

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        hub.bind(asyncio.get_running_loop())
        worker.start()
        yield
        hub.disconnect()
        await run_in_threadpool(worker.stop)

    app = FastAPI(title="VEYRA", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.worker = worker
    @app.middleware("http")
    async def protect(request: Request, call_next):
        if request.method not in ("GET", "HEAD") and not same_origin(request.headers):
            return JSONResponse({"detail": "Cross-site request refused"}, 403)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = CSP
        # Private images included: a revoked device must not keep copies in its browser cache.
        response.headers.setdefault("Cache-Control", "no-store")
        return response

    # Added last, so it runs first.
    app.add_middleware(AccessBoundary, remote_host=lambda: remote["host"])

    @app.exception_handler(jobs.Conflict)
    async def conflict(_: Request, exc: jobs.Conflict):
        return JSONResponse({"detail": str(exc)}, 409)

    def database() -> Iterator[Session]:
        with sessions() as db:
            yield db

    Db = Annotated[Session, Depends(database)]

    def current_device(request: Request, db: Db) -> Device:
        if device := auth.authenticate(db, request.cookies.get(auth.COOKIE)):
            return device
        raise HTTPException(401, "This device is not paired")

    Me = Annotated[Device, Depends(current_device)]
    api = APIRouter(prefix="/api", dependencies=[Depends(current_device)])

    def find(db: Session, model, item_id: str):
        if (item := db.get(model, item_id)) is None:
            raise HTTPException(404, "Not found")
        return item

    def usable_image(db: Session, conversation_id: str, image_id: str) -> Image:
        image = db.get(Image, image_id)
        if image is None or image.conversation_id != conversation_id or image.deleted_at:
            raise HTTPException(422, "That image is not available in this conversation")
        return image

    # devices -----------------------------------------------------------------

    @app.post("/api/pair")
    def pair(body: PairIn, request: Request, response: Response, db: Db) -> DeviceOut:
        # With no code waiting there is nothing to guess, and a stranger must not be able to use up
        # the attempts and lock the owner out.
        if not auth.code_active(db):
            raise HTTPException(400, "This code is wrong or has expired")
        if failures.blocked():
            raise HTTPException(429, "Too many attempts. Wait ten minutes and try again.")
        paired = auth.pair(db, body.code, body.name)
        if paired is None:
            failures.record()
            raise HTTPException(400, "This code is wrong or has expired")
        device, token = paired
        response.set_cookie(auth.COOKIE, token, max_age=365 * 86400, httponly=True,
                            samesite="strict", secure=request.url.scheme == "https")
        hub.publish("devices")
        return device

    @api.get("/me")
    def me(device: Me) -> DeviceOut:
        return device

    @api.get("/devices")
    def devices(db: Db) -> list[DeviceOut]:
        return db.scalars(select(Device).where(Device.revoked_at.is_(None))
                          .order_by(Device.created_at)).all()

    @api.post("/devices/code")
    def pairing_code(db: Db) -> dict:
        return {"code": auth.create_code(db), "expires_in": auth.CODE_LIFETIME_MS // 1000}

    @api.delete("/devices/{device_id}", status_code=204)
    def revoke(device_id: str, db: Db) -> None:
        find(db, Device, device_id).revoked_at = now_ms()
        db.commit()
        hub.disconnect(device_id)
        hub.publish("devices")

    # conversations -----------------------------------------------------------

    @api.get("/conversations")
    def conversations(db: Db, q: str = "") -> list[ConversationOut]:
        query = select(Conversation).order_by(Conversation.updated_at.desc())
        if q.strip():
            text = q.strip()
            matching = select(Job.conversation_id).where(Job.prompt.icontains(text, autoescape=True))
            query = query.where(Conversation.title.icontains(text, autoescape=True)
                                | Conversation.id.in_(matching))
        return db.scalars(query).all()

    @api.post("/conversations", status_code=201)
    def new_conversation(db: Db) -> ConversationOut:
        item = Conversation(title=jobs.DEFAULT_TITLE)
        db.add(item)
        db.commit()
        hub.publish("conversation", id=item.id)
        return item

    @api.get("/conversations/{conversation_id}")
    def conversation(conversation_id: str, db: Db) -> ConversationDetail:
        item = find(db, Conversation, conversation_id)
        images = db.scalars(select(Image).where(Image.conversation_id == item.id)
                            .order_by(Image.created_at)).all()
        turns = db.scalars(select(Job).where(Job.conversation_id == item.id)
                           .order_by(Job.created_at)).all()
        return ConversationDetail(**ConversationOut.model_validate(item).model_dump(),
                                  images=images, jobs=turns)

    @api.patch("/conversations/{conversation_id}")
    def edit_conversation(conversation_id: str, body: ConversationPatch, db: Db) -> ConversationOut:
        item = find(db, Conversation, conversation_id)
        if body.title:
            item.title = body.title
        if body.active_image_id:
            item.active_image_id = usable_image(db, item.id, body.active_image_id).id
        db.commit()
        hub.publish("conversation", id=item.id)
        return item

    @api.delete("/conversations/{conversation_id}", status_code=204)
    def delete_conversation(conversation_id: str, db: Db) -> None:
        find(db, Conversation, conversation_id)
        if db.scalar(select(Job.id).where(Job.conversation_id == conversation_id,
                                          Job.status.in_(ACTIVE)).limit(1)):
            raise jobs.Conflict("Cancel this conversation's queued and running edits first.")
        files = db.execute(select(Image.id, Image.format)
                           .where(Image.conversation_id == conversation_id)).all()
        masks = db.scalars(select(Mask.id).where(Mask.conversation_id == conversation_id)).all()
        db.execute(delete(Conversation).where(Conversation.id == conversation_id))
        db.commit()
        for image_id, fmt in [*files, *((mask, "png") for mask in masks)]:
            store.delete(image_id, fmt)
        hub.publish("conversation", id=conversation_id)

    # images ------------------------------------------------------------------

    async def receive(request: Request, temp: Path) -> str:
        """Stream the request body to a file, stopping at the size limit. Returns its SHA-256."""
        if shutil.disk_usage(config.data_dir).free < config.min_free_disk_bytes:
            raise HTTPException(507, "The Mac is almost out of disk space")
        size, digest = 0, hashlib.sha256()
        with temp.open("wb") as f:
            async for chunk in request.stream():
                size += len(chunk)
                if size > config.max_upload_bytes:
                    limit = config.max_upload_bytes // 1024**2
                    raise HTTPException(413, f"The image is larger than {limit} MB")
                digest.update(chunk)
                f.write(chunk)
        return digest.hexdigest()

    @api.post("/conversations/{conversation_id}/images", status_code=201)
    async def upload(conversation_id: str, request: Request, filename: str = "",
                     key: str | None = Query(default=None, min_length=16, max_length=64),
                     sha256: str | None = None,
                     kind: Literal["original", "reference"] = "original") -> ImageOut:
        """The request body is the file itself. A reference does not become the image to edit."""
        image_id = new_id()
        temp = store.incoming / image_id
        try:
            digest = await receive(request, temp)
            if sha256 and sha256.lower() != digest:
                raise HTTPException(400, "The upload was damaged on the way. Try again.")

            def save() -> ImageOut:
                with sessions() as db:
                    item = find(db, Conversation, conversation_id)
                    if key and (first := db.scalar(select(Image).where(Image.upload_key == key))):
                        return ImageOut.model_validate(first)
                    stored = store.add_upload(image_id, temp)
                    image = Image(
                        id=image_id, conversation_id=item.id, kind=kind, upload_key=key,
                        original_name=filename[:200] or None, format=stored.format,
                        width=stored.width, height=stored.height, bytes=stored.bytes)
                    db.add(image)
                    if kind == "original":
                        item.active_image_id = image_id
                    item.updated_at = now_ms()
                    try:
                        db.commit()
                    except Exception as exc:
                        db.rollback()
                        store.delete(image_id, stored.format)
                        first = key and db.scalar(select(Image).where(Image.upload_key == key))
                        if isinstance(exc, IntegrityError) and first:
                            return ImageOut.model_validate(first)
                        raise
                    return ImageOut.model_validate(image)

            result = await run_in_threadpool(save)
        except InvalidImage as exc:
            raise HTTPException(422, str(exc)) from exc
        finally:
            temp.unlink(missing_ok=True)
        hub.publish("conversation", id=conversation_id)
        return result

    @api.post("/conversations/{conversation_id}/masks", status_code=201)
    async def add_mask(conversation_id: str, source_image_id: str, request: Request) -> dict:
        """A PNG in the shape of the source image: white may change, black is kept."""
        mask_id = new_id()
        temp = store.incoming / mask_id
        try:
            await receive(request, temp)

            def save() -> None:
                with sessions() as db:
                    source = usable_image(db, conversation_id, source_image_id)
                    store.add_mask(mask_id, temp, (source.width, source.height))
                    db.add(Mask(id=mask_id, conversation_id=conversation_id,
                                source_image_id=source.id))
                    db.commit()

            await run_in_threadpool(save)
        except InvalidImage as exc:
            raise HTTPException(422, str(exc)) from exc
        finally:
            temp.unlink(missing_ok=True)
        return {"id": mask_id}

    def available(db: Session, image_id: str) -> Image:
        image = find(db, Image, image_id)
        if image.deleted_at:
            raise HTTPException(410, "This image was deleted")
        return image

    @api.get("/images/{image_id}/file")
    def image_file(image_id: str, db: Db, download: bool = False) -> FileResponse:
        image = available(db, image_id)
        name = f"veyra-{image.id[:8]}.{image.format}" if download else None
        return FileResponse(store.path(image.id, image.format), filename=name)

    @api.get("/images/{image_id}/thumb")
    def image_thumb(image_id: str, db: Db) -> FileResponse:
        return FileResponse(store.thumb(available(db, image_id).id))

    @api.delete("/images/{image_id}", status_code=204)
    def delete_image(image_id: str, db: Db) -> None:
        image = available(db, image_id)
        waiting = db.scalars(select(Job).where(Job.conversation_id == image.conversation_id,
                                               Job.status.in_(ACTIVE)))
        if any(image.id in (job.source_image_id, *(job.reference_ids or ())) for job in waiting):
            raise jobs.Conflict("A queued or running edit uses this image.")
        image.deleted_at = now_ms()
        item = db.get(Conversation, image.conversation_id)
        if item.active_image_id == image.id:
            parent = db.get(Image, image.parent_id) if image.parent_id else None
            while parent and parent.deleted_at:
                parent = db.get(Image, parent.parent_id) if parent.parent_id else None
            item.active_image_id = parent.id if parent else None
        db.commit()
        store.delete(image.id, image.format)
        hub.publish("conversation", id=image.conversation_id)

    # jobs --------------------------------------------------------------------

    def accepted(job: Job, created: bool, response: Response) -> Job:
        if created:
            response.status_code = 201
            hub.publish("job", id=job.id, conversation_id=job.conversation_id, status=job.status)
            worker.wake()
        return job

    @api.post("/conversations/{conversation_id}/jobs")
    def submit(conversation_id: str, body: JobIn, response: Response, db: Db) -> JobOut:
        item = find(db, Conversation, conversation_id)
        source = usable_image(db, item.id, body.source_image_id)
        for reference in body.reference_ids:
            usable_image(db, item.id, reference)
        if body.mask_id:
            mask = db.get(Mask, body.mask_id)
            if mask is None or mask.source_image_id != source.id:
                raise HTTPException(422, "The mask belongs to another image")
        prefs = preferences.load(db)
        return accepted(*jobs.submit(
            db, client_key=body.client_key, conversation=item, source=source, prompt=body.prompt,
            profile=body.profile or prefs.default_profile,
            preservation=body.preservation or prefs.default_preservation,
            mask_id=body.mask_id, reference_ids=body.reference_ids), response)

    @api.get("/jobs")
    def list_jobs(db: Db, active: bool = False, limit: int = 100) -> list[JobOut]:
        query = select(Job).order_by(Job.position.desc()).limit(min(max(limit, 1), 500))
        if active:
            query = select(Job).where(Job.status.in_(ACTIVE)).order_by(
                Job.status == JobStatus.QUEUED, Job.position)
        return db.scalars(query).all()

    @api.post("/jobs/{job_id}/cancel")
    def cancel(job_id: str, db: Db) -> JobOut:
        job = find(db, Job, job_id)
        if worker.cancel(job_id) is None:
            raise jobs.Conflict("This edit has already ended.")
        db.refresh(job)
        return job

    @api.post("/jobs/{job_id}/retry")
    def retry(job_id: str, body: RetryIn, response: Response, db: Db) -> JobOut:
        """Run the same edit again; new_seed gives a variation."""
        old = find(db, Job, job_id)
        source = usable_image(db, old.conversation_id, old.source_image_id)
        for reference in old.reference_ids or ():
            usable_image(db, old.conversation_id, reference)
        return accepted(*jobs.submit(
            db, client_key=body.client_key, source=source, mask_id=old.mask_id,
            reference_ids=old.reference_ids, prompt=old.prompt, profile=old.profile,
            conversation=db.get(Conversation, old.conversation_id), preservation=old.preservation,
            seed=None if body.new_seed else old.seed, retry_of=old.id), response)

    @api.put("/queue/order", status_code=204)
    def order(body: OrderIn, db: Db) -> None:
        jobs.reorder(db, body.job_ids)
        hub.publish("queue")

    @api.post("/queue/resume", status_code=204)
    def resume() -> None:
        worker.resume()

    # host --------------------------------------------------------------------

    @api.get("/host")
    def host(db: Db) -> dict:
        return {
            "now": now_ms(), "state": worker.state, "problem": worker.problem,
            "engine": engine.get_status(), "memory": engine.get_memory_stats(),
            "queued": db.scalar(select(func.count()).where(Job.status == JobStatus.QUEUED)),
            "storage_bytes": db.scalar(select(func.coalesce(func.sum(Image.bytes), 0))
                                       .where(Image.deleted_at.is_(None))),
            "profiles": [{"id": key, "label": p.label, **p.settings,
                          "estimated_seconds": jobs.estimate_seconds(db, key)}
                         for key, p in PROFILES.items()],
        }

    @api.get("/settings")
    def get_settings(db: Db) -> preferences.Preferences:
        return preferences.load(db)

    @api.patch("/settings")
    def edit_settings(body: dict, db: Db) -> preferences.Preferences:
        try:
            prefs = preferences.Preferences(**{**preferences.load(db).model_dump(), **body})
        except ValidationError as exc:
            error = exc.errors()[0]
            raise HTTPException(422, f"{error['loc'][0]}: {error['msg']}") from exc
        if prefs.remote_access and not prefs.remote_host:
            raise HTTPException(422, "Set the remote host name first")
        preferences.save(db, prefs)
        remote["host"] = prefs.remote_host if prefs.remote_access else None
        if remote["host"] is None:
            hub.disconnect_remote()
        hub.publish("settings")
        worker.wake()
        return prefs

    app.include_router(api)

    @app.websocket("/api/events")
    async def events(ws: WebSocket) -> None:
        def check() -> str | None:
            with sessions() as db:
                device = auth.authenticate(db, ws.cookies.get(auth.COOKIE))
                return device.id if device else None

        device_id = await run_in_threadpool(check) if same_origin(ws.headers) else None
        if device_id is None:
            await ws.close(4401)
            return
        sub = hub.subscribe(device_id, is_remote(ws.headers))
        # Check again: a revocation just before subscribing would not have closed this socket.
        if await run_in_threadpool(check) is None:
            hub.unsubscribe(sub)
            await ws.close(4401)
            return
        await ws.accept()

        async def receive() -> None:
            while True:
                await ws.receive_text()  # only notices when the client leaves

        reader = asyncio.create_task(receive())
        try:
            await ws.send_json({"type": "ready"})
            while True:
                item = asyncio.create_task(sub.queue.get())
                done, _ = await asyncio.wait(
                    {item, reader}, return_when=asyncio.FIRST_COMPLETED, timeout=HEARTBEAT)
                if not done:
                    # Proxies close quiet connections, and the client needs to notice a dead one.
                    item.cancel()
                    await ws.send_json({"type": "ping"})
                    continue
                if reader.done():
                    item.cancel()
                    break
                if item.result() is None:
                    await ws.close(4401)
                    break
                await ws.send_json(item.result())
        except WebSocketDisconnect:
            pass
        finally:
            hub.unsubscribe(sub)
            reader.cancel()
            await asyncio.gather(reader, return_exceptions=True)

    # web app -----------------------------------------------------------------

    if (config.web_dir / "index.html").exists():
        app.mount("/assets", StaticFiles(directory=config.web_dir / "assets"))

        @app.get("/{path:path}", include_in_schema=False)
        def page(path: str) -> FileResponse:
            if path.startswith("api/"):
                raise HTTPException(404, "Not found")
            if path == "icon.svg":
                return FileResponse(config.web_dir / "icon.svg")
            return FileResponse(config.web_dir / "index.html")

    return app
