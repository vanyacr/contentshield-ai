"""Moderation API, upload validation and private media delivery."""

import logging
from contextlib import asynccontextmanager
from threading import BoundedSemaphore
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from minio.error import MinioException, S3Error
from pydantic import BaseModel, StringConstraints
from redis.exceptions import RedisError
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers
from urllib3.exceptions import HTTPError

from .images import IMAGE_TYPES, InvalidImage, decode_image
from .access import InviteAccess, access_config
from .settings import MAX_REQUEST_BYTES, MAX_TEXT, MAX_UPLOAD_BYTES, Settings
from .state import HEARTBEAT, Records, utc_now
from .storage import Images
from .toxicity import ToxicityModel

LOGGER = logging.getLogger(__name__)


class ImageJob(BaseModel):
    id: UUID
    kind: Literal["image"]
    name: str
    status: Literal["queued", "processing", "completed", "failed"]
    created_at: str
    updated_at: str
    width: int
    height: int
    attempts: int
    faces: int | None = None
    error: str | None = None


class TextInput(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_TEXT)]


class TextResult(BaseModel):
    id: UUID
    kind: Literal["text"]
    name: str
    created_at: str
    model: str
    threshold: float
    flagged: bool
    scores: dict[str, float]
    truncated: bool


class Statistics(BaseModel):
    images: int
    queued: int
    processing: int
    completed: int
    failed: int
    faces: int
    texts: int
    flagged: int


class BodyLimit:
    def __init__(self, app, origins=()):
        self.app = app
        self.origins = origins

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] != "POST":
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        origin = headers.get("origin")
        expected_origin = f"{scope['scheme']}://{headers.get('host', '')}"
        allowed = origin in self.origins if self.origins else origin is None or origin.lower() == expected_origin.lower()
        if origin is not None and not allowed:
            response = JSONResponse({"detail": "Cross-origin submissions are disabled."}, status_code=403)
            await response(scope, receive, send)
            return
        limit = MAX_REQUEST_BYTES if scope["path"] == "/api/images" else 32 * 1024
        length = headers.get("content-length", "")
        if length.isdecimal() and (len(length) > 12 or int(length) > limit):
            response = JSONResponse({"detail": "Request body is too large."}, status_code=413)
            await response(scope, receive, send)
            return
        chunks = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            if len(chunks) + len(chunk) > limit:
                response = JSONResponse({"detail": "Request body is too large."}, status_code=413)
                await response(scope, receive, send)
                return
            chunks.extend(chunk)
            if not message.get("more_body", False):
                break

        async def replay():
            nonlocal chunks
            if chunks is None:
                return await receive()
            body = bytes(chunks)
            chunks = None
            return {"type": "http.request", "body": body, "more_body": False}

        await self.app(scope, replay, send)


def create_app(settings=None, records=None, images=None, classifier=None) -> FastAPI:
    settings = settings or Settings()
    credentials, origins = access_config(settings)
    inference_slots = BoundedSemaphore(2) if credentials else None
    records = records if records is not None else Records(settings)
    images = images if images is not None else Images(settings)

    @asynccontextmanager
    async def lifespan(application):
        application.state.classifier = (
            classifier if classifier is not None
            else await run_in_threadpool(ToxicityModel, settings.model_dir)
        )
        yield

    app = FastAPI(
        title="ContentShield AI", version="1.0.0", lifespan=lifespan,
        docs_url=None if credentials else "/api/docs", redoc_url=None,
        openapi_url=None if credentials else "/api/openapi.json",
    )
    app.add_middleware(BodyLimit, origins=origins)
    if credentials:
        app.add_middleware(InviteAccess, redis=records.redis, credentials=credentials)
        app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["GET", "POST"],
                           allow_headers=["Authorization", "Content-Type"], max_age=600)

    async def service_error(_request: Request, exception: Exception) -> JSONResponse:
        LOGGER.error("Backing service request failed: %s", type(exception).__name__)
        return JSONResponse({"detail": "A backing service is unavailable. Try again shortly."}, status_code=503)

    for exception in (RedisError, MinioException, S3Error, HTTPError):
        app.add_exception_handler(exception, service_error)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_request: Request, exception: RequestValidationError) -> JSONResponse:
        details = [
            {key: error[key] for key in ("loc", "msg", "type")}
            for error in exception.errors()
        ]
        return JSONResponse({"detail": details}, status_code=422)

    def visible_record(request: Request, job_id: UUID, kind: str) -> dict:
        record = records.get(str(job_id))
        if not record or record["kind"] != kind or not records.visible(record, getattr(request.state, "owner", None)):
            raise HTTPException(404, "Moderation record not found.")
        return record

    @app.get("/api/health/live", tags=["Health"])
    def live():
        return {"status": "ok"}

    @app.get("/api/health/ready", tags=["Health"])
    def ready():
        checks = {"model": app.state.classifier is not None}
        try:
            checks["redis"] = bool(records.redis.ping())
            checks["worker"] = bool(records.redis.exists(HEARTBEAT))
        except RedisError:
            checks.update(redis=False, worker=False)
        try:
            checks["storage"] = images.client.bucket_exists(settings.bucket)
        except (MinioException, S3Error, HTTPError):
            checks["storage"] = False
        healthy = all(checks.values())
        return JSONResponse(
            {"status": "ready" if healthy else "degraded", "checks": checks},
            status_code=200 if healthy else 503,
        )

    @app.post("/api/images", status_code=202, response_model=ImageJob, tags=["Images"])
    def submit_image(request: Request, file: Annotated[UploadFile, File(description="A still JPEG, PNG, or WebP.")]):
        if file.content_type not in IMAGE_TYPES.values():
            raise HTTPException(415, "Upload a JPEG, PNG or WebP image.")
        data = file.file.read(MAX_UPLOAD_BYTES + 1)
        try:
            image, content_type = decode_image(data, file.content_type)
        except InvalidImage as exc:
            raise HTTPException(exc.status, str(exc)) from exc
        job_id = str(uuid4())
        now = utc_now()
        filename = (file.filename or "Image").replace(chr(92), "/").rsplit("/", 1)[-1][:160]
        record = {
            "id": job_id, "kind": "image", "name": filename or "Image",
            "status": "queued", "created_at": now, "updated_at": now,
            "width": image.width, "height": image.height, "attempts": 0, "content_type": content_type,
        }
        images.put(f"{job_id}/original", data, content_type)
        # The original must exist before making the job visible to the worker.
        records.create(record, getattr(request.state, "owner", None))
        return record

    @app.get("/api/images/{job_id}", response_model=ImageJob, tags=["Images"])
    def status(request: Request, job_id: UUID):
        return visible_record(request, job_id, "image")

    @app.get("/api/images/{job_id}/media/{variant}", tags=["Images"])
    def media(request: Request, job_id: UUID, variant: Literal["original", "processed"], download: bool = False):
        record = visible_record(request, job_id, "image")
        if variant == "processed" and record["status"] != "completed":
            raise HTTPException(409, "The processed image is unavailable.")
        if download and variant != "processed":
            raise HTTPException(422, "Download applies to processed images only.")
        suffix = "processed.png" if variant == "processed" else "original"
        response = images.open(f"{job_id}/{suffix}")

        def stream():
            try:
                yield from response.stream(64 * 1024)
            finally:
                response.close()
                response.release_conn()

        headers = {"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"}
        if download:
            headers["Content-Disposition"] = f'attachment; filename="contentshield-{job_id}.png"'
        return StreamingResponse(
            stream(), headers=headers,
            media_type="image/png" if variant == "processed" else record["content_type"],
        )

    @app.post("/api/text", response_model=TextResult, tags=["Text"])
    def submit_text(request: Request, body: TextInput):
        if inference_slots is not None and not inference_slots.acquire(blocking=False):
            raise HTTPException(429, "Inference is busy. Try again shortly.", headers={"Retry-After": "3"})
        try:
            prediction = app.state.classifier(body.text)
        except Exception as exc:
            LOGGER.error("Toxicity inference failed: %s", type(exc).__name__)
            raise HTTPException(503, "The text model could not score this request.") from exc
        finally:
            if inference_slots is not None:
                inference_slots.release()
        record = {
            "id": str(uuid4()), "kind": "text", "name": "Text analysis",
            "created_at": utc_now(), **prediction,
        }
        records.create(record, getattr(request.state, "owner", None))
        return record

    @app.get("/api/text/{result_id}", response_model=TextResult, tags=["Text"])
    def text_result(request: Request, result_id: UUID):
        return visible_record(request, result_id, "text")

    @app.get("/api/history", response_model=list[ImageJob | TextResult], tags=["Workspace"])
    def history(request: Request, limit: Annotated[int, Query(ge=1, le=100)] = 20,
                offset: Annotated[int, Query(ge=0)] = 0):
        return records.history(limit, offset, getattr(request.state, "owner", None))

    @app.get("/api/stats", response_model=Statistics, tags=["Workspace"])
    def stats(request: Request):
        return records.statistics(getattr(request.state, "owner", None))

    return app


app = create_app()
