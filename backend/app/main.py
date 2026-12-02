import asyncio
import base64
import hashlib
import importlib.util
import ipaddress
import logging
import os
import re
import shutil
from contextlib import asynccontextmanager
from html import escape
from urllib.parse import quote

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, StreamingResponse
from starlette.concurrency import iterate_in_threadpool
from starlette.datastructures import Headers, MutableHeaders
from starlette.exceptions import HTTPException
from starlette.requests import ClientDisconnect
from starlette.staticfiles import StaticFiles

from .config import Settings
from .errors import AppError
from .jobs import TERMINAL, Job, JobManager
from .processing import Processor
from .schemas import AnalyzeInput, DownloadInput, JobCreated, JobStatus, Video
from .security import attachment_name, youtube_video

API = "/api/v1"
COOKIE = "vg_file"
log = logging.getLogger(__name__)


def error_response(error: AppError):
    headers = {"Retry-After": str(error.retry_after)} if error.retry_after else None
    return JSONResponse({"error": error.detail()}, status_code=error.status, headers=headers)


class Guard:
    def __init__(self, app, settings: Settings, script_hash: str):
        self.app = app
        self.settings = settings
        self.csp = (
            f"default-src 'none'; script-src 'self'{script_hash}; style-src 'self'; "
            "img-src 'self' https://i.ytimg.com https://i1.ytimg.com https://i2.ytimg.com "
            "https://i3.ytimg.com https://i4.ytimg.com; font-src 'self'; connect-src 'self'; "
            "base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
        )

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request_headers = Headers(scope=scope)
        path = scope["path"]
        api = path.startswith("/api/") or path == "/api"

        response_started = False

        async def guarded_send(message):
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
                headers = MutableHeaders(scope=message)
                headers["Content-Security-Policy"] = self.csp
                headers["X-Content-Type-Options"] = "nosniff"
                headers["X-Frame-Options"] = "DENY"
                headers["Referrer-Policy"] = "no-referrer"
                headers["Cross-Origin-Resource-Policy"] = "same-origin"
                headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(), payment=(), clipboard-read=(self)"
                if self.settings.trust_render_ingress or scope["scheme"] == "https":
                    headers["Strict-Transport-Security"] = "max-age=31536000"
                if api:
                    headers["Cache-Control"] = "no-store"
            await send(message)

        async def respond(request_receive):
            try:
                await self.app(scope, request_receive, guarded_send)
            except ClientDisconnect:
                return
            except Exception:
                log.error("HTTP request failed unexpectedly")
                if not response_started:
                    await error_response(AppError("internal_error"))(scope, receive, guarded_send)

        origin = request_headers.get("origin")
        scheme = "https" if self.settings.trust_render_ingress and origin and origin.startswith("https:") else scope["scheme"]
        if api and (
            request_headers.get("sec-fetch-site") in {"cross-site", "same-site"}
            or (origin and origin != f"{scheme}://{request_headers.get('host', '')}")
        ):
            await error_response(AppError("same_origin_required"))(scope, receive, guarded_send)
            return

        if api and scope["method"] == "POST":
            length = request_headers.get("content-length")
            if length and (not length.isascii() or not length.isdigit() or len(length) > 10
                           or int(length) > self.settings.request_body_bytes):
                await error_response(AppError("body_too_large"))(scope, receive, guarded_send)
                return
            if request_headers.get("content-type", "").partition(";")[0].lower() != "application/json":
                await error_response(AppError("invalid_request"))(scope, receive, guarded_send)
                return
            body = bytearray()
            try:
                async with asyncio.timeout(10):
                    more = True
                    while more:
                        message = await receive()
                        if message["type"] == "http.disconnect":
                            return
                        body.extend(message.get("body", b""))
                        if len(body) > self.settings.request_body_bytes:
                            raise AppError("body_too_large")
                        more = message.get("more_body", False)
            except (AppError, TimeoutError) as exc:
                error = exc if isinstance(exc, AppError) else AppError("invalid_request")
                await error_response(error)(scope, receive, guarded_send)
                return

            first = True

            async def replay():
                nonlocal first
                if not first:
                    return await receive()
                first = False
                return {"type": "http.request", "body": bytes(body), "more_body": False}

            await respond(replay)
        else:
            await respond(receive)


def client_key(request: Request, settings: Settings):
    peer = request.client.host if request.client else "unknown"
    if settings.trust_render_ingress:
        values = request.headers.getlist("cf-connecting-ip")
        if len(values) == 1:
            try:
                peer = ipaddress.ip_address(values[0]).compressed
            except ValueError:
                pass
    try:
        address = ipaddress.ip_address(peer)
        if address.version == 6:
            if address.ipv4_mapped:
                return str(address.ipv4_mapped)
            return str(ipaddress.ip_network((address, 64), strict=False))
        return str(address)
    except ValueError:
        return "unknown"


def bearer(request: Request) -> str | None:
    value = request.headers.get("authorization", "")
    prefix, _, token = value.partition(" ")
    return token if prefix.lower() == "bearer" else None


class DownloadResponse(StreamingResponse):
    def __init__(self, manager: JobManager, job: Job, path, size: int, media_type: str, headers: dict[str, str]):
        self.manager, self.job, self.size = manager, job, size
        self.sent = 0

        def chunks():
            with path.open("rb") as file:
                while data := file.read(128 * 1024):
                    yield data

        super().__init__(iterate_in_threadpool(chunks()), media_type=media_type, headers=headers)

    async def __call__(self, scope, receive, send):
        complete = False

        async def count(message):
            await send(message)
            if message["type"] == "http.response.body":
                self.sent += len(message.get("body", b""))

        try:
            async with asyncio.timeout(self.manager.settings.job_timeout_seconds):
                await super().__call__(scope, receive, count)
                complete = self.sent == self.size
        finally:
            self.manager.complete_transfer(self.job, self.size, self.sent, complete)


def create_app(settings: Settings | None = None, processor: Processor | None = None) -> FastAPI:
    if settings is None:
        settings = Settings()
        render_url = os.getenv("RENDER_EXTERNAL_URL")
        if not settings.public_url and render_url:
            settings = Settings(public_url=render_url)
    if proxy := settings.upstream_proxy:
        log.warning("YouTube traffic is routed through a %s proxy", proxy.scheme)
    processor = processor or Processor(settings)
    manager = JobManager(settings, processor)
    root_file = settings.web_dir / "index.html"
    index_html = root_file.read_text(encoding="utf-8") if root_file.is_file() else ""
    script = re.search(r'<script type="application/ld\+json">(.*?)</script>', index_html, re.DOTALL)
    digest = base64.b64encode(hashlib.sha256(script[1].encode()).digest()).decode() if script else ""
    origin = settings.public_url
    canonical = f'<link rel="canonical" href="{escape(origin)}/"><meta property="og:url" content="{escape(origin)}/">' if origin else ""
    index_html = index_html.replace("<!-- canonical -->", canonical)

    @asynccontextmanager
    async def lifespan(app):
        await manager.start()
        try:
            yield
        finally:
            await manager.close()

    app = FastAPI(title="VideoGrab", version="1.0.0", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.state.manager = manager
    app.add_middleware(Guard, settings=settings, script_hash=f" 'sha256-{digest}'" if digest else "")

    @app.exception_handler(AppError)
    async def app_error(_, error):
        return error_response(error)

    @app.exception_handler(RequestValidationError)
    async def request_error(_, error):
        return error_response(AppError("invalid_request"))

    @app.exception_handler(HTTPException)
    async def http_error(_, error):
        return JSONResponse(
            {"error": {"code": "not_found" if error.status_code == 404 else "http_error", "message": "The requested resource is unavailable."}},
            status_code=error.status_code, headers=error.headers,
        )

    @app.api_route(f"{API}/health", methods=["GET", "HEAD"])
    async def health(response: Response):
        dependencies = {
            "ffmpeg": bool(shutil.which("ffmpeg")), "ffprobe": bool(shutil.which("ffprobe")),
            "deno": bool(shutil.which(settings.deno_path)),
            "yt_dlp": importlib.util.find_spec("yt_dlp") is not None,
            "yt_dlp_ejs": importlib.util.find_spec("yt_dlp_ejs") is not None,
            "frontend": bool(index_html),
        }
        media_ready = all(value for key, value in dependencies.items() if key != "frontend")
        ready = media_ready and dependencies["frontend"] and manager.janitor is not None and not manager.stopping
        if not ready:
            response.status_code = 503
        return {"status": "ok" if ready else "degraded", "ready": ready, "dependencies": dependencies}

    @app.get(f"{API}/limits")
    async def limits():
        return {
            "max_duration_seconds": settings.max_duration_seconds, "max_file_bytes": settings.max_file_bytes,
            "max_resolution": settings.max_resolution, "retention_seconds": settings.retention_seconds,
        }

    @app.post(f"{API}/analyze", response_model=Video)
    async def analyze(body: AnalyzeInput, request: Request):
        identifier, live_link = youtube_video(body.url)
        video = await manager.analyze(identifier, client_key(request, settings))
        if live_link and not video.completed_live:
            raise AppError("live_video")
        return video

    @app.post(f"{API}/download", response_model=JobCreated, status_code=202)
    async def download(body: DownloadInput, request: Request, response: Response):
        job = manager.create(body.video_id, body.quality, client_key(request, settings))
        identifier = job.status.job_id
        response.set_cookie(
            COOKIE, job.token, path=f"{API}/jobs/{identifier}/file", httponly=True, samesite="strict",
            secure=settings.trust_render_ingress or request.url.scheme == "https",
            max_age=settings.job_timeout_seconds * (settings.waiting_jobs + 1) + settings.retention_seconds,
        )
        return JobCreated(job_id=identifier, token=job.token)

    @app.get(f"{API}/jobs/{{job_id}}", response_model=JobStatus)
    async def status(job_id: str, request: Request):
        return manager.authenticate(job_id, bearer(request)).status

    @app.delete(f"{API}/jobs/{{job_id}}", response_model=JobStatus)
    async def cancel(job_id: str, request: Request):
        job = manager.authenticate(job_id, bearer(request))
        manager.cancel(job)
        return job.status

    @app.get(f"{API}/jobs/{{job_id}}/events")
    async def events(job_id: str, request: Request):
        job = manager.authenticate(job_id, bearer(request))
        if manager.streams >= 32:
            raise AppError("analysis_busy", 5)

        async def stream():
            if manager.streams >= 32:
                return
            manager.streams += 1
            try:
                while True:
                    current = job.status
                    changed = job.changed
                    yield f"data: {current.model_dump_json()}\n\n"
                    if current.status in TERMINAL:
                        break
                    try:
                        await asyncio.wait_for(changed.wait(), timeout=10)
                    except TimeoutError:
                        yield ": heartbeat\n\n"
            finally:
                manager.streams -= 1

        return StreamingResponse(stream(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"})

    @app.api_route(f"{API}/jobs/{{job_id}}/file", methods=["GET", "HEAD"])
    async def file(job_id: str, request: Request):
        job = manager.authenticate(job_id, bearer(request) or request.cookies.get(COOKIE))
        path, size = manager.file_details(job)
        quality = job.option.quality
        filename = attachment_name(job.title, quality)
        media_type = "audio/mp4" if quality == "audio" else "video/mp4"
        fallback = "VideoGrab.m4a" if quality == "audio" else f"VideoGrab-{quality}p.mp4"
        headers = {
            "Content-Length": str(size), "Accept-Ranges": "none",
            "Content-Disposition": f"attachment; filename={fallback}; filename*=UTF-8''{quote(filename, safe='')}",
        }
        if request.method == "HEAD":
            return Response(headers=headers, media_type=media_type)
        manager.begin_transfer(job, size)
        return DownloadResponse(manager, job, path, size, media_type, headers)

    @app.api_route("/", methods=["GET", "HEAD"], response_class=HTMLResponse)
    async def index():
        if not index_html:
            raise AppError("service_unavailable")
        return HTMLResponse(index_html, headers={"Cache-Control": "no-cache"})

    @app.api_route("/robots.txt", methods=["GET", "HEAD"], response_class=PlainTextResponse)
    async def robots():
        sitemap = f"Sitemap: {origin}/sitemap.xml\n" if origin else ""
        return f"User-agent: *\nDisallow: /api/\n{sitemap}"

    @app.api_route("/sitemap.xml", methods=["GET", "HEAD"])
    async def sitemap():
        location = f"<url><loc>{escape(origin)}/</loc></url>" if origin else ""
        return Response(
            f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{location}</urlset>',
            media_type="application/xml",
        )

    @app.api_route("/favicon.svg", methods=["GET", "HEAD"])
    async def favicon():
        path = settings.web_dir / "favicon.svg"
        if not path.is_file():
            raise HTTPException(404)
        return FileResponse(path, media_type="image/svg+xml", headers={"Cache-Control": "public, max-age=86400"})

    assets = settings.web_dir / "assets"
    if assets.is_dir():
        class Assets(StaticFiles):
            async def get_response(self, path, scope):
                response = await super().get_response(path, scope)
                if response.status_code in {200, 304}:
                    response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
                return response

        app.mount("/assets", Assets(directory=assets), name="assets")
    return app


app = create_app()
