import asyncio
import json
import os
import signal
import sys
from pathlib import Path

from .config import ROOT, Settings
from .errors import ERRORS, AppError
from .schemas import Video


class Processor:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.environment = {key: os.environ[key] for key in ("PATH", "SYSTEMROOT") if key in os.environ}
        self.environment.update({f"VIDEOGRAB_{key.upper()}": str(value) for key, value in settings.model_dump().items()})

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

        def on_line(line):
            nonlocal video, error
            event = json.loads(line)
            if "error" in event:
                error = event["error"]
            elif "video" in event:
                video = Video.model_validate(event["video"])
            elif report:
                report(event.pop("status"), **event)

        try:
            status, _ = await self.run(self.media_command(mode, identifier, *args), "upstream_error", on_line)
        except (ValueError, OSError) as exc:
            raise AppError("upstream_error") from exc
        if status or video is None:
            raise AppError(error if error in ERRORS else "upstream_error")
        return video

    async def analyze(self, identifier: str) -> Video:
        async with asyncio.timeout(self.settings.analysis_timeout_seconds):
            return await self.extract("analyze", identifier)

    async def process(self, identifier: str, option, directory: Path, report):
        video = await self.extract(
            "download", identifier, str(option.quality), str(directory), str(self.settings.max_file_bytes), report=report,
        )
        selected = next(row for row in video.options if row.quality == option.quality and row.available)
        if (option.width, option.height) != (selected.width, selected.height):
            raise AppError("resolution_unavailable")

        report("merging")
        path, info = await self.merge_and_verify(directory, selected, video.duration, report)
        return path, info

    async def merge_and_verify(self, directory: Path, option, duration: float, report):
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

        report("verifying")
        status, contents = await self.run([
            "ffprobe", "-v", "error", "-protocol_whitelist", "file", "-show_entries",
            "format=duration,format_name:stream=codec_name,codec_type,width,height,duration",
            "-of", "json", str(output),
        ], "processing_failed")
        try:
            result = json.loads(contents)
            media = result["format"]
            video = next(s for s in result["streams"] if s["codec_type"] == "video")
            audio = next(s for s in result["streams"] if s["codec_type"] == "audio")
            actual_duration = float(media["duration"])
            video_duration, audio_duration = float(video["duration"]), float(audio["duration"])
            dimensions = (video["width"], video["height"])
            if (status or "mp4" not in media["format_name"].split(",")
                    or video["codec_name"] != "h264" or audio["codec_name"] != "aac"
                    or dimensions != (option.width, option.height)
                    or not all(abs(value - duration) <= max(2.0, duration * 0.02)
                               for value in (actual_duration, video_duration, audio_duration))
                    or min(video_duration, audio_duration) <= 0):
                raise ValueError
        except (KeyError, TypeError, ValueError, StopIteration) as exc:
            raise AppError("processing_failed") from exc
        return output, {"width": dimensions[0], "height": dimensions[1], "bytes": written}
