import asyncio
import json
import shutil
import subprocess
from pathlib import Path

import pytest
from yt_dlp.extractor.youtube import YoutubeIE
from yt_dlp.utils import DownloadError

from backend.app.config import Settings
from backend.app.errors import AppError
from backend.app.media import Source, inspect_formats
from backend.app.media_process import extract, fetch, open_media, retrieve
from backend.app.processing import Processor

from .fixtures import VIDEO_ID, raw_metadata


def test_real_extractor_interface_with_mocked_upstream(monkeypatch):
    visited = []

    def upstream(_, url):
        visited.append(url)
        return raw_metadata()

    monkeypatch.setattr(YoutubeIE, "_real_extract", upstream)
    metadata, choices = extract(VIDEO_ID, Settings())
    assert visited == [f"https://www.youtube.com/watch?v={VIDEO_ID}"]
    assert metadata.title == "Generated test footage"
    assert metadata.available_resolutions == [1080, 720, 480]
    assert choices[1080].audio.url.endswith("/audio")
    assert choices[720].audio is None
    assert not metadata.options[2].available
    assert "H.264" in metadata.options[2].reason


@pytest.mark.parametrize(("message", "code"), [
    ("Sign in to confirm you’re not a bot", "upstream_blocked"),
    ("HTTP Error 403: Forbidden", "upstream_blocked"),
    ("HTTP Error 429", "upstream_rate_limited"),
    ("This video is private", "authentication_required"),
    ("This video is unavailable", "video_unavailable"),
    ("[youtube] Demo4030001: This video is unavailable", "video_unavailable"),
    ("DRM protected", "restricted_video"),
])
def test_extractor_remaps_upstream_failures(monkeypatch, message, code):
    def fail(*_):
        raise DownloadError(message)

    monkeypatch.setattr(YoutubeIE, "_real_extract", fail)
    with pytest.raises(AppError) as result:
        extract(VIDEO_ID, Settings())
    assert result.value.code == code
    assert message not in str(result.value) or message == "This video is unavailable"


@pytest.mark.parametrize(("reason", "redirect_host", "log_suffix"), [
    ("consent_required", "consent.youtube.com", ", reason=consent_required, redirect_host=consent.youtube.com"),
    ("unlisted_redirect_host", "private-label.google.com", ", reason=unlisted_redirect_host"),
    ("https://youtube.com/watch?v=DemoVideo01", "unrecognized", ""),
])
def test_worker_logs_retrieval_failure_code_without_source_details(monkeypatch, caplog, reason, redirect_host, log_suffix):
    processor = Processor(Settings())

    async def fail(command, fallback, on_line):
        on_line(json.dumps({
            "error": "upstream_destination_rejected", "reason": reason, "redirect_host": redirect_host,
        }).encode())
        return 1, b""

    monkeypatch.setattr(processor, "run", fail)
    with pytest.raises(AppError) as result:
        asyncio.run(processor.analyze(VIDEO_ID))

    assert result.value.code == "upstream_destination_rejected"
    assert caplog.messages == [f"Video retrieval failed during analyze (upstream_destination_rejected{log_suffix})"]


def test_google_traffic_challenge_returns_a_user_facing_verification_error(monkeypatch, caplog):
    processor = Processor(Settings())

    async def fail(command, fallback, on_line):
        on_line(b'{"error":"upstream_destination_rejected","reason":"google_traffic_challenge","redirect_host":"www.google.com"}')
        return 1, b""

    monkeypatch.setattr(processor, "run", fail)
    with pytest.raises(AppError) as result:
        asyncio.run(processor.analyze(VIDEO_ID))

    assert result.value.status == 502
    assert result.value.code == "upstream_verification_required"
    assert "reason=google_traffic_challenge, redirect_host=www.google.com" in caplog.text


@pytest.mark.parametrize(("phase", "error_code"), [
    ("metadata", "upstream_blocked"),
    ("downloading_video", "upstream_media_denied"),
    ("downloading_audio", "upstream_media_denied"),
])
def test_job_distinguishes_metadata_recheck_from_media_denial(monkeypatch, caplog, phase, error_code):
    processor = Processor(Settings())

    async def fail(command, fallback, on_line):
        if phase != "metadata":
            on_line(json.dumps({"status": phase, "progress": None}).encode())
        on_line(b'{"error":"upstream_blocked"}')
        return 1, b""

    monkeypatch.setattr(processor, "run", fail)
    with pytest.raises(AppError) as result:
        asyncio.run(processor.extract("download", VIDEO_ID, report=lambda stage, **values: None))

    assert result.value.code == error_code
    assert caplog.messages == [f"Video retrieval failed during download (upstream_blocked, phase={phase})"]


@pytest.mark.parametrize(("metadata", "code"), [
    ({"live_status": "is_live"}, "live_video"), ({"live_status": "post_live"}, "live_video"),
    ({"availability": "subscriber_only"}, "authentication_required"),
    ({"age_limit": 18}, "authentication_required"),
    ({"has_drm": True}, "restricted_video"),
    ({"duration": 901}, "duration_limit"),
])
def test_restricted_metadata(metadata, code):
    with pytest.raises(AppError) as result:
        inspect_formats(raw_metadata() | metadata, VIDEO_ID, Settings())
    assert result.value.code == code


def test_exact_quality_size_and_orientation():
    raw = raw_metadata()
    raw["formats"][0].update({"width": 1080, "height": 1920})
    video, options = inspect_formats(raw, VIDEO_ID, Settings())
    assert options[1080].option.height == 1920
    assert options[1080].option.estimated_bytes == 35000
    assert not video.completed_live
    capped, options = inspect_formats(raw | {"live_status": "was_live"}, VIDEO_ID, Settings(max_resolution=720))
    assert capped.completed_live and 1080 not in options
    capped, options = inspect_formats(raw, VIDEO_ID, Settings(max_file_bytes=34_000))
    assert capped.options[0].reason == "Over the estimated file size limit."
    assert set(options) == {720, "audio"}
    raw["formats"][0].update({"width": 1280, "height": 720})
    assert 1080 not in inspect_formats(raw, VIDEO_ID, Settings())[1]


def test_audio_only_uses_the_direct_aac_stream(monkeypatch, tmp_path):
    raw = raw_metadata()
    metadata, options = inspect_formats(raw, VIDEO_ID, Settings())
    assert metadata.audio_option.available
    assert metadata.audio_option.estimated_bytes == 10000

    def record(source, destination, limit, stage, base, weight):
        assert (source.url, destination, limit, stage, base, weight) == (
            "https://unit.googlevideo.com/audio", tmp_path / "audio.m4a", 15000, "downloading_audio", 0, 90,
        )
        calls.append(destination)

    calls = []
    monkeypatch.setattr("backend.app.media_process.fetch", record)
    retrieve(options["audio"], tmp_path, 15000)
    assert len(calls) == 1

    raw["formats"][-1]["acodec"] = "opus"
    metadata, options = inspect_formats(raw, VIDEO_ID, Settings())
    assert not metadata.audio_option.available
    assert "audio" not in options
    assert 720 in options


def test_media_redirect_revalidates_location(monkeypatch):
    from backend.app import media_process

    calls = []

    class RedirectResponse:
        status = 302

        def getheader(self, name):
            assert name == "Location"
            return "https://169.254.169.254/"

        def close(self):
            pass

    class FakeHTTPS:
        def __init__(self, host, timeout):
            calls.append(host)

        def request(self, *_args, **_kwargs):
            pass

        def getresponse(self):
            return RedirectResponse()

        def close(self):
            pass

    monkeypatch.setattr(media_process, "GuardedHTTPS", FakeHTTPS)
    with pytest.raises(AppError) as error:
        open_media(Source("https://unit.googlevideo.com/file", "Test", None))
    assert error.value.code == "upstream_destination_rejected"
    assert calls == ["unit.googlevideo.com"]


def test_download_enforces_actual_bytes_without_content_length(monkeypatch, tmp_path: Path):
    from backend.app import media_process

    class Stream:
        status = 200

        def __init__(self):
            self.data = iter((b"a" * 1024, b"a" * 1024))

        def getheader(self, _, default):
            return default

        def read(self, _):
            return next(self.data, b"")

        def close(self):
            pass

    monkeypatch.setattr(media_process, "open_media", lambda *_: (Stream(), Stream()))
    destination = tmp_path / "video.mp4"
    with pytest.raises(AppError) as error:
        fetch(Source("https://unit.googlevideo.com/file", "Test", None), destination, 1500, "downloading_video", 0, 90)
    assert error.value.code == "file_too_large"
    assert destination.stat().st_size == 1024


@pytest.mark.parametrize(("second_status", "second_start", "expected"), [
    (206, 4, b"abcdefghij"),
    (206, 3, "upstream_error"),
    (200, 4, "upstream_error"),
])
def test_chunked_transfer_validates_and_joins_ranges(monkeypatch, tmp_path, second_status, second_start, expected):
    from io import BytesIO

    requests = []

    class Response(BytesIO):
        def __init__(self, start, end, status):
            body = b"abcdefghij"[start:end + 1]
            super().__init__(body)
            self.status = status
            self.headers = {
                "Content-Range": f"bytes {start}-{end}/10",
                "Content-Length": str(len(body)),
            }

        def getheader(self, name, default=None):
            return self.headers.get(name, default)

    class Connection(BytesIO):
        def __init__(self, host, timeout):
            super().__init__()

        def request(self, method, path, headers):
            requests.append(headers["Range"])

        def getresponse(self):
            return {
                "bytes=0-3": lambda: Response(0, 3, 206),
                "bytes=4-7": lambda: Response(second_start, 7, second_status),
                "bytes=8-9": lambda: Response(8, 9, 206),
            }[requests[-1]]()

    monkeypatch.setattr("backend.app.media_process.GuardedHTTPS", Connection)
    destination = tmp_path / "video.mp4"
    source = Source("https://unit.googlevideo.com/file", "Test", None, chunk_size=4)
    if isinstance(expected, bytes):
        assert fetch(source, destination, 10, "downloading_video", 0, 90) == 10
        assert destination.read_bytes() == expected
        assert requests == ["bytes=0-3", "bytes=4-7", "bytes=8-9"]
    else:
        with pytest.raises(AppError) as error:
            fetch(source, destination, 10, "downloading_video", 0, 90)
        assert error.value.code == expected
        assert destination.read_bytes() == b"abcd"


def test_download_waits_for_the_selected_stream_to_be_available(monkeypatch, tmp_path):
    from io import BytesIO

    from backend.app import media_process

    raw = raw_metadata()
    raw["formats"][1]["available_at"] = 1_000_004.5
    _, choices = inspect_formats(raw, VIDEO_ID, Settings())
    current_time = 1_000_000.0
    calls = []

    def sleep(seconds):
        nonlocal current_time
        calls.append(("wait", seconds))
        current_time += seconds

    class Response(BytesIO):
        status = 200

        def getheader(self, name, default):
            return default

    def open_media(*_):
        calls.append(("request", current_time))
        return BytesIO(), Response(b"test")

    monkeypatch.setattr(media_process.time, "time", lambda: current_time)
    monkeypatch.setattr(media_process.time, "sleep", sleep)
    monkeypatch.setattr(media_process, "open_media", open_media)
    output = tmp_path / "video.mp4"
    assert fetch(choices[720].video, output, 10, "downloading_video", 0, 90) == 4
    assert calls == [("wait", 4.5), ("request", 1_000_004.5)]
    assert output.read_bytes() == b"test"


def test_ffmpeg_stream_copy_ffprobe_quality_and_audio(generated_media, tmp_path):
    settings = Settings()
    _, options = inspect_formats(raw_metadata(), VIDEO_ID, settings)
    processor = Processor(settings)
    seen = []
    shutil.copyfile(generated_media / "1080.mp4", tmp_path / "video.mp4")
    shutil.copyfile(generated_media / "audio.m4a", tmp_path / "audio.m4a")
    output, summary = asyncio.run(processor.merge_and_verify(tmp_path, options[1080].option, 1.5, seen.append))
    assert seen == ["verifying"]
    assert summary == {"width": 1920, "height": 1080, "bytes": output.stat().st_size}
    assert [entry.name for entry in tmp_path.iterdir()] == ["output.mp4"]
    report = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_streams", "-of", "json", str(output),
    ]))
    assert [(stream["codec_type"], stream["codec_name"]) for stream in report["streams"]] == [
        ("video", "h264"), ("audio", "aac"),
    ]
    assert report["streams"][0]["avg_frame_rate"] == "24/1"
    assert output.read_bytes().index(b"moov") < output.read_bytes().index(b"mdat")


@pytest.mark.parametrize("audio", [True, False])
def test_verifier_rejects_downgraded_or_silent_output(generated_media, tmp_path, audio):
    settings = Settings()
    _, options = inspect_formats(raw_metadata(), VIDEO_ID, settings)
    shutil.copyfile(generated_media / ("720.mp4" if audio else "1080.mp4"), tmp_path / "video.mp4")
    if audio:
        shutil.copyfile(generated_media / "audio.m4a", tmp_path / "audio.m4a")
    with pytest.raises(AppError) as error:
        asyncio.run(Processor(settings).merge_and_verify(tmp_path, options[1080].option, 1.5, lambda _: None))
    assert error.value.code == "processing_failed"


def test_audio_verification_rejects_media_with_a_video_track(generated_media, tmp_path):
    settings = Settings()
    metadata, options = inspect_formats(raw_metadata(), VIDEO_ID, settings)
    processor = Processor(settings)
    shutil.copyfile(generated_media / "1080.mp4", tmp_path / "video.mp4")
    shutil.copyfile(generated_media / "audio.m4a", tmp_path / "audio.m4a")
    output, _ = asyncio.run(processor.merge_and_verify(tmp_path, options[1080].option, 1.5, lambda _: None))
    with pytest.raises(AppError) as error:
        asyncio.run(processor.verify(output, metadata.audio_option, 1.5, lambda _: None))
    assert error.value.code == "processing_failed"


def test_process_timeout_stops_subprocess():
    from sys import executable

    async def run():
        async with asyncio.timeout(0.15):
            await Processor(Settings()).run([executable, "-c", "import time; time.sleep(20)"], "processing_failed")

    with pytest.raises(TimeoutError):
        asyncio.run(run())
