import asyncio
import json
import logging
import os
import signal
import sys
from pathlib import Path

from pydantic import SecretStr

from .config import ROOT, Settings
from .errors import ERRORS, AppError, DestinationReason
from .schemas import DownloadOption, Option, Video
from .security import REDIRECT_HOST_LABELS

log = logging.getLogger(__name__)


class Processor:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.environment = {key: os.environ[key] for key in ("PATH", "SYSTEMROOT") if key in os.environ}
        self.environment.update({
            f"VIDEOGRAB_{key.upper()}": value.get_secret_value() if isinstance(value, SecretStr) else str(value)
            for key, value in settings.model_dump().items()
        })

    async def run(self, command: list[str], fallback: str, on_line=None, cwd: Path | None = None):
        child = await asyncio.create_subprocess_exec(
            *command, cwd=cwd or ROOT, env=self.environment, stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL, start_new_session=True,
        )
        output = []
        try:
            while line := await child.stdout.readline():
                if on_line:
                    on_line(line)
                else:
                    output.append(line)
                    if len(output) > 200:
                        raise AppError(fallback)
            status = await child.wait()
            return status, b"".join(output)
        finally:
            if child.returncode is None:
                try:
                    os.killpg(child.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                await child.communicate()

    @staticmethod
    def media_command(*args: str) -> list[str]:
        return [sys.executable, "-m", "backend.app.media_process", *args]

    async def extract(self, mode: str, identifier: str, *args: str, report=None) -> Video:
        video = None
        error = None
        reason = None
        redirect_host = None
        phase = "metadata"

        def on_line(line):
            nonlocal video, error, reason, redirect_host, phase
            event = json.loads(line)
            if "error" in event:
                error = event["error"]
                reason = event.get("reason")
                redirect_host = event.get("redirect_host")
            elif "video" in event:
                video = Video.model_validate(event["video"])
            elif "status" in event:
                stage = event.pop("status")
                if stage in {"downloading_video", "downloading_audio"}:
                    phase = stage
                if report:
                    report(stage, **event)

        try:
            status, _ = await self.run(self.media_command(mode, identifier, *args), "upstream_error", on_line)
        except (ValueError, OSError) as exc:
            raise AppError("upstream_error") from exc
        if status or video is None:
            code = error if error in ERRORS else "upstream_error"
            if code in {"upstream_blocked", "upstream_destination_rejected", "upstream_rate_limited", "upstream_proxy_failed"}:
                detail = f", reason={reason}" if code == "upstream_destination_rejected" and reason in DestinationReason else ""
                if detail and isinstance(redirect_host, str) and redirect_host in REDIRECT_HOST_LABELS:
                    detail += f", redirect_host={redirect_host}"
                if mode == "download":
                    detail += f", phase={phase}"
                log.warning("Video retrieval failed during %s (%s%s)", mode, code, detail)
            if code == "upstream_destination_rejected" and reason == DestinationReason.GOOGLE_TRAFFIC_CHALLENGE:
                raise AppError("upstream_verification_required")
            if code == "upstream_blocked" and phase != "metadata":
                raise AppError("upstream_media_denied")
            raise AppError(code)
        return video

    async def analyze(self, identifier: str) -> Video:
        async with asyncio.timeout(self.settings.analysis_timeout_seconds):
            return await self.extract("analyze", identifier)

    async def process(self, identifier: str, option: DownloadOption, directory: Path, report):
        video = await self.extract(
            "download", identifier, str(option.quality), str(directory), str(self.settings.max_file_bytes), report=report,
        )
        if option.quality == "audio":
            output = directory / "audio.m4a"
            return output, await self.verify(output, video.audio_option, video.duration, report)

        selected = next(row for row in video.options if row.quality == option.quality and row.available)
        if (option.width, option.height) != (selected.width, selected.height):
            raise AppError("resolution_unavailable")

        report("merging")
        return await self.merge_and_verify(directory, selected, video.duration, report)

    async def merge_and_verify(self, directory: Path, option: Option, duration: float, report):
        output = directory / "output.mp4"
        video_file = directory / "video.mp4"
        audio_file = directory / "audio.m4a"
        split = audio_file.exists()
        inputs = ["-protocol_whitelist", "file", "-i", str(video_file)]
        if split:
            inputs += ["-protocol_whitelist", "file", "-i", str(audio_file)]
        command = self.media_command(
            "ffmpeg", str(self.settings.max_file_bytes), "-nostdin", "-hide_banner", "-loglevel", "error",
            "-n", *inputs, "-map", "0:v:0", "-map", "1:a:0" if split else "0:a:0",
            "-map_metadata", "-1", "-map_chapters", "-1", "-c", "copy", "-movflags", "+faststart", str(output),
        )
        status, _ = await self.run(command, "processing_failed")
        written = output.stat().st_size if output.exists() else 0
        if written > self.settings.max_file_bytes or (status and written == self.settings.max_file_bytes):
            raise AppError("file_too_large")
        if status or written == 0:
            raise AppError("processing_failed")
        video_file.unlink()
        audio_file.unlink(missing_ok=True)
        return output, await self.verify(output, option, duration, report)

    async def verify(self, output: Path, option: DownloadOption, duration: float, report):
        written = output.stat().st_size
        if written > self.settings.max_file_bytes:
            raise AppError("file_too_large")
        report("verifying")
        status, contents = await self.run([
            "ffprobe", "-v", "error", "-protocol_whitelist", "file", "-show_entries",
            "format=duration,format_name:stream=codec_name,codec_type,width,height,duration",
            "-of", "json", str(output),
        ], "processing_failed")
        try:
            result = json.loads(contents)
            media = result["format"]
            streams = result["streams"]
            audio = next(stream for stream in streams if stream["codec_type"] == "audio")
            if status or "mp4" not in media["format_name"].split(",") or audio["codec_name"] != "aac":
                raise ValueError

            durations = [float(media["duration"]), float(audio["duration"])]
            info = {"bytes": written}
            if option.quality == "audio":
                if len(streams) != 1:
                    raise ValueError
            else:
                video = next(stream for stream in streams if stream["codec_type"] == "video")
                dimensions = (video["width"], video["height"])
                if video["codec_name"] != "h264" or dimensions != (option.width, option.height):
                    raise ValueError
                info.update(width=dimensions[0], height=dimensions[1])
                durations.append(float(video["duration"]))
            tolerance = max(2.0, duration * 0.02)
            if not all(0 < value and abs(value - duration) <= tolerance for value in durations):
                raise ValueError
        except (KeyError, TypeError, ValueError, StopIteration) as exc:
            raise AppError("processing_failed") from exc
        return info
