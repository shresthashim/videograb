"""Isolated upstream I/O and FFmpeg entry points. The parent owns all deadlines."""

import functools
import http.client
import json
import os
import re
import resource
import sys
import time
import urllib.error
import urllib.request
from contextlib import closing
from pathlib import Path
from urllib.parse import urljoin

from yt_dlp import YoutubeDL
from yt_dlp.extractor.youtube import YoutubeIE
from yt_dlp.networking import Request
from yt_dlp.networking._urllib import HTTPHandler, RedirectHandler, UrllibRH
from yt_dlp.networking.exceptions import HTTPError, RequestError
from yt_dlp.utils import DownloadError

from .config import Settings
from .errors import AppError, DestinationReason, DestinationRejected
from .media import Selection, Source, inspect_formats
from .proxy import Proxy
from .security import canonical, guarded_connection, upstream_url


class GuardedHTTPS(http.client.HTTPSConnection):
    # Set once per worker process from settings; used for metadata and media alike.
    proxy: Proxy | None = None

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._create_connection = functools.partial(guarded_connection, proxy=self.proxy)


class GuardedHTTPHandler(HTTPHandler):
    def http_open(self, req):
        raise DestinationRejected(DestinationReason.INVALID_HTTPS_URL)

    def https_open(self, req):
        upstream_url(req.full_url)
        return self.do_open(GuardedHTTPS, req, context=self._context)


class GuardedRedirect(RedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        upstream_url(newurl, redirect=True)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class GuardedRequestError(RequestError):
    def __init__(self, error: AppError):
        super().__init__(error.message)
        self.error = error


class GuardedRH(UrllibRH):
    _SUPPORTED_URL_SCHEMES = ("https",)

    def _create_instance(self, proxies, cookiejar, legacy_ssl_support=None):
        opener = urllib.request.OpenerDirector()
        for handler in (
            GuardedHTTPHandler(context=self._make_sslcontext()),
            urllib.request.HTTPCookieProcessor(cookiejar),
            urllib.request.HTTPDefaultErrorHandler(),
            urllib.request.HTTPErrorProcessor(),
            GuardedRedirect(),
        ):
            opener.add_handler(handler)
        opener.addheaders = []
        return opener

    def _send(self, request: Request):
        try:
            upstream_url(request.url)
            return super()._send(request)
        except AppError as error:
            raise GuardedRequestError(error) from None
        except HTTPError as error:
            if error.status in {403, 429}:
                error.response.close()
                code = "upstream_blocked" if error.status == 403 else "upstream_rate_limited"
                raise GuardedRequestError(AppError(code)) from None
            raise


class GuardedYoutubeDL(YoutubeDL):
    @functools.cached_property
    def _request_director(self):
        return self.build_request_director([GuardedRH])

    def urlopen(self, request):
        try:
            return super().urlopen(request)
        except GuardedRequestError as error:
            raise error.error from None


class QuietLogger:
    def debug(self, message):
        pass

    def warning(self, message):
        pass

    def error(self, message):
        pass


def classify(message: str) -> str:
    message = message.lower()
    if any(term in message for term in ("http error 429", "http status 429", "too many requests", "rate-limited")):
        return "upstream_rate_limited"
    if any(term in message for term in ("http error 403", "http status 403", "not a bot", "automated access", "po token", "captcha")):
        return "upstream_blocked"
    if any(term in message for term in ("drm", "copyright", "not available in your country", "geo-restricted")):
        return "restricted_video"
    if any(term in message for term in ("sign in", "private", "members-only", "members only", "authentication", "age-restricted")):
        return "authentication_required"
    if any(term in message for term in ("live event", "live stream", "premiere")):
        return "live_video"
    if any(term in message for term in ("unavailable", "removed", "http error 404", "http status 404", "no video formats")):
        return "video_unavailable"
    return "upstream_error"


def extract(identifier: str, settings: Settings):
    target = canonical(identifier)
    with GuardedYoutubeDL({
        "quiet": True, "no_warnings": True, "logger": QuietLogger(), "skip_download": True,
        "noplaylist": True, "socket_timeout": 10, "retries": 0, "extractor_retries": 0,
        "proxy": "", "cachedir": False, "enable_file_urls": False,
        "js_runtimes": {"deno": {"path": settings.deno_path}},
        "remote_components": set(), "allowed_extractors": ["youtube"],
    }, auto_init=False) as ydl:
        ydl.add_info_extractor(YoutubeIE())
        try:
            data = ydl.extract_info(target, download=False, ie_key="Youtube")
        except DownloadError as error:
            raise AppError(classify(str(error))) from None
    if not isinstance(data, dict):
        raise AppError("video_unavailable")
    return inspect_formats(data, identifier, settings)


def emit(**message):
    print(json.dumps(message, ensure_ascii=True, separators=(",", ":")), flush=True)


def open_media(source: Source, requested_range: tuple[int, int] | None = None):
    url = upstream_url(source.url, media_only=True)
    headers = {**dict(source.headers), "User-Agent": source.user_agent, "Accept-Encoding": "identity",
               "Connection": "close"}
    if requested_range is not None:
        start, end = requested_range
        headers["Range"] = f"bytes={start}-{end}"
    for _ in range(5):
        connection = GuardedHTTPS(url.hostname, timeout=12)
        try:
            target = url.path or "/"
            if url.query:
                target += "?" + url.query
            connection.request("GET", target, headers=headers)
            response = connection.getresponse()
            if response.status == 200 or (requested_range is not None and response.status == 206):
                return connection, response
            with closing(response):
                location = response.getheader("Location")
            if response.status not in {301, 302, 303, 307, 308} or not location:
                code = {403: "upstream_blocked", 429: "upstream_rate_limited"}.get(response.status, "upstream_error")
                raise AppError(code)
            url = upstream_url(urljoin(url.geturl(), location), media_only=True, redirect=True)
        except BaseException:
            connection.close()
            raise
        connection.close()
    raise AppError("upstream_error")


def response_extent(response, requested_range: tuple[int, int] | None) -> tuple[int | None, int | None]:
    content_type = response.getheader("Content-Type", "").lower()
    if content_type and not content_type.startswith(("video/", "audio/", "application/octet-stream")):
        raise AppError("upstream_error")
    length = response.getheader("Content-Length", "")
    length = int(length) if re.fullmatch(r"[0-9]{1,15}", length) else None
    if response.status == 200:
        if requested_range is not None and requested_range[0] != 0:
            raise AppError("upstream_error")
        return length, length

    match = re.fullmatch(r"bytes ([0-9]{1,15})-([0-9]{1,15})/([0-9]{1,15})",
                         response.getheader("Content-Range", ""))
    if not match or requested_range is None:
        raise AppError("upstream_error")
    start, end, total = map(int, match.groups())
    span = end - start + 1
    if start != requested_range[0] or end < start or end != min(requested_range[1], total - 1):
        raise AppError("upstream_error")
    if length is not None and length != span:
        raise AppError("upstream_error")
    return total, span


def fetch(source: Source, destination: Path, limit: int, stage: str, base: int, weight: int) -> int:
    emit(status=stage, progress=None)
    if source.available_at is not None:
        # The job deadline covers the provider's wait and the transfer.
        while (remaining := source.available_at - time.time()) > 0:
            time.sleep(min(remaining, 60))
    received = 0
    total = None
    started = last = time.monotonic()
    with destination.open("xb") as stream:
        while True:
            requested_range = None
            if source.chunk_size is not None:
                end = received + source.chunk_size - 1
                end = min(end, (total if total is not None else limit) - 1)
                if end < received:
                    raise AppError("file_too_large")
                requested_range = (received, end)
            connection, response = open_media(source, requested_range)
            with closing(connection), closing(response):
                resource_size, length = response_extent(response, requested_range)
                if resource_size is not None and resource_size > limit:
                    raise AppError("file_too_large")
                if total is not None and resource_size != total:
                    raise AppError("upstream_error")
                total = resource_size
                offset = received
                while chunk := response.read(128 * 1024):
                    received += len(chunk)
                    if received > limit:
                        raise AppError("file_too_large")
                    if length is not None and received - offset > length:
                        raise AppError("upstream_error")
                    stream.write(chunk)
                    now = time.monotonic()
                    if now - last >= 0.5:
                        speed = received / (now - started)
                        emit(status=stage, progress=min(90, base + int(weight * received / total)) if total else None,
                             speed_bytes=int(speed), eta_seconds=int(max(0, total - received) / speed) if total else None)
                        last = now
                if received == offset or (length is not None and received - offset != length):
                    raise AppError("upstream_error")
                if response.status == 200 or received == total:
                    break
    emit(status=stage, progress=base + weight)
    return received


def retrieve(selected: Selection, directory: Path, limit: int):
    if selected.video is None:
        if selected.audio is None:
            raise AppError("audio_unavailable")
        fetch(selected.audio, directory / "audio.m4a", limit, "downloading_audio", 0, 90)
        return

    video_weight = 90
    if selected.audio:
        video_size, audio_size = selected.video.size, selected.audio.size
        video_weight = max(1, min(89, round(90 * video_size / (video_size + audio_size)))) if video_size and audio_size else 75
    used = fetch(selected.video, directory / "video.mp4", limit, "downloading_video", 0, video_weight)
    if selected.audio:
        fetch(selected.audio, directory / "audio.m4a", limit - used, "downloading_audio", video_weight, 90 - video_weight)


def main():
    mode, *args = sys.argv[1:]
    if mode == "ffmpeg":
        limit, *command = args
        resource.setrlimit(resource.RLIMIT_FSIZE, (int(limit), int(limit)))
        os.execvp("ffmpeg", ["ffmpeg", *command])

    identifier, *args = args
    settings = Settings()
    GuardedHTTPS.proxy = settings.upstream_proxy
    try:
        metadata, selections = extract(identifier, settings)
        if mode == "analyze":
            emit(video=metadata.model_dump())
        elif mode == "download":
            quality, directory, byte_limit = args
            selected = selections.get("audio" if quality == "audio" else int(quality))
            if selected is None:
                raise AppError("audio_unavailable" if quality == "audio" else "resolution_unavailable")
            retrieve(selected, Path(directory), int(byte_limit))
            emit(video=metadata.model_dump())
    except DestinationRejected as error:
        emit(error=error.code, reason=error.reason, redirect_host=error.redirect_host)
        sys.exit(1)
    except AppError as error:
        emit(error=error.code)
        sys.exit(1)
    except (OSError, http.client.HTTPException):
        emit(error="upstream_error")
        sys.exit(1)


if __name__ == "__main__":
    main()
