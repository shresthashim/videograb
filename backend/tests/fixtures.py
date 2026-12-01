import asyncio
import shutil
import subprocess
from pathlib import Path

from backend.app.errors import AppError
from backend.app.media import inspect_formats
from backend.app.processing import Processor

VIDEO_ID = "DemoVideo01"
VIDEO_URL = f"https://www.youtube.com/watch?v={VIDEO_ID}"


def raw_metadata(identifier=VIDEO_ID):
    return {
        "id": identifier, "title": "Generated test footage", "uploader": "VideoGrab QA",
        "duration": 1.5, "live_status": "not_live",
        "formats": [
            {"format_id": "137", "url": "https://unit.googlevideo.com/video", "ext": "mp4", "protocol": "https",
             "width": 1920, "height": 1080, "fps": 24, "vcodec": "avc1.640028", "acodec": "none", "filesize": 25000},
            {"format_id": "22", "url": "https://unit.googlevideo.com/720", "ext": "mp4", "protocol": "https",
             "width": 1280, "height": 720, "fps": 24, "vcodec": "avc1.64001f", "acodec": "mp4a.40.2", "filesize": 30000},
            {"format_id": "135", "url": "https://unit.googlevideo.com/480", "ext": "webm", "protocol": "https",
             "width": 854, "height": 480, "vcodec": "vp9", "acodec": "none", "filesize": 12000},
            {"format_id": "140", "url": "https://unit.googlevideo.com/audio", "ext": "m4a", "protocol": "https",
             "vcodec": "none", "acodec": "mp4a.40.2", "abr": 128, "filesize": 10000},
        ],
    }


def generate_media(target: Path):
    target.mkdir(exist_ok=True)
    for quality, dimensions in [(1080, "1920x1080"), (720, "1280x720")]:
        subprocess.run([
            "ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c=0xdc2626:s={dimensions}:r=24:d=1.5",
            "-an", "-c:v", "libx264", "-preset", "ultrafast", "-threads", "1", "-pix_fmt", "yuv420p",
            str(target / f"{quality}.mp4"),
        ], check=True)
    subprocess.run([
        "ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=1.5",
        "-c:a", "aac", str(target / "audio.m4a"),
    ], check=True)


class FixtureProcessor(Processor):
    def __init__(self, settings, media: Path, step_seconds: float = 0.04):
        super().__init__(settings)
        self.media = media
        self.step_seconds = step_seconds
        self.analyze_calls = 0
        self.failure = None

    async def analyze(self, identifier):
        self.analyze_calls += 1
        if self.failure:
            raise AppError(self.failure)
        if identifier == "Blocked0001":
            raise AppError("upstream_blocked")
        return inspect_formats(raw_metadata(identifier), identifier, self.settings)[0]

    async def extract(self, mode, identifier, *args, report=None):
        assert mode == "download"
        quality, location, _ = args
        if identifier == "StreamDeny1":
            raise AppError("upstream_media_denied")
        directory = Path(location)
        if quality != "audio":
            report("downloading_video", progress=28, speed_bytes=125_000, eta_seconds=2)
            shutil.copyfile(self.media / f"{quality}.mp4", directory / "video.mp4")
            await asyncio.sleep(self.step_seconds)

        report("downloading_audio", progress=77)
        shutil.copyfile(self.media / "audio.m4a", directory / "audio.m4a")
        await asyncio.sleep(self.step_seconds)
        return inspect_formats(raw_metadata(identifier), identifier, self.settings)[0]
