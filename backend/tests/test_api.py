import json
import time

import pytest
from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.main import create_app

from .fixtures import VIDEO_ID, VIDEO_URL, FixtureProcessor

API = "/api/v1"


def client_with(tmp_path, media, **overrides):
    settings = Settings(temp_dir=tmp_path / "private", **overrides)
    processor = FixtureProcessor(settings, media)
    return TestClient(create_app(settings, processor)), processor


def analyze(client, url=VIDEO_URL):
    return client.post(API + "/analyze", json={"url": url})


def job(client, quality=1080):
    return client.post(API + "/download", json={"video_id": VIDEO_ID, "quality": quality})


def route(data):
    return f"{API}/jobs/{data['job_id']}"


def header(data):
    return {"Authorization": "Bearer " + data["token"]}


def wait_for(client, data, statuses):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        response = client.get(route(data), headers=header(data))
        assert response.status_code == 200
        result = response.json()
        if result["status"] in statuses:
            return result
        time.sleep(.022)
    pytest.fail(f"Job last reported {result}")


def test_jobs_and_cookie_backed_streaming(tmp_path, generated_media):
    client, processor = client_with(tmp_path, generated_media)
    with client:
        assert job(client).status_code == 409
        assert analyze(client).status_code == 200
        assert analyze(client, f"https://youtu.be/{VIDEO_ID}").status_code == 200
        assert processor.analyze_calls == 1
        assert job(client, 480).status_code == 422
        creation = job(client)
        assert creation.status_code == 202
        assert "HttpOnly" in creation.headers["set-cookie"]
        assert "SameSite=strict" in creation.headers["set-cookie"]
        data = creation.json()
        assert len(data["token"]) == 43 and len(data["job_id"]) == 24
        assert client.get(route(data)).status_code == 404
        assert client.delete(route(data), headers={"Authorization": "Bearer wrong"}).status_code == 404
        seen = client.get(route(data) + "/events", headers=header(data))
        assert seen.headers["content-type"].startswith("text/event-stream")
        rows = [json.loads(row[6:]) for row in seen.text.splitlines() if row.startswith("data: ")]
        assert rows[-1]["status"] == "ready"
        assert rows[-1]["progress"] == 100
        assert any(row["status"] == "downloading_audio" and row["progress"] == 77 for row in rows)
        assert any(row["status"] == "verifying" for row in rows)
        ready = rows[-1]
        assert (ready["width"], ready["height"]) == (1920, 1080)
        with client.stream("HEAD", route(data) + "/file", headers=header(data)) as response:
            assert response.status_code == 200 and int(response.headers["content-length"]) == ready["bytes"]
        with client.stream("GET", route(data) + "/file") as response:
            assert response.status_code == 200
            assert response.headers["content-type"] == "video/mp4"
            assert "attachment" in response.headers["content-disposition"]
            assert response.read()[4:8] == b"ftyp"
        assert client.get(route(data), headers=header(data)).json()["status"] == "saved"
        assert client.get(route(data) + "/file", headers=header(data)).status_code == 410
        assert not list((tmp_path / "private").glob("job-*"))


def test_audio_job_streams_m4a_and_removes_it_after_save(tmp_path, generated_media):
    client, _ = client_with(tmp_path, generated_media)
    with client:
        assert analyze(client).json()["audio_option"]["container"] == "m4a"
        creation = job(client, "audio")
        assert creation.status_code == 202
        data = creation.json()
        response = client.get(route(data) + "/events", headers=header(data))
        rows = [json.loads(row[6:]) for row in response.text.splitlines() if row.startswith("data: ")]
        assert any(row["status"] == "downloading_audio" for row in rows)
        assert all(row["status"] not in {"downloading_video", "merging"} for row in rows)
        ready = rows[-1]
        assert ready["status"] == "ready" and ready["quality"] == "audio"
        assert ready["width"] is None and ready["height"] is None

        head = client.head(route(data) + "/file", headers=header(data))
        assert head.headers["content-type"] == "audio/mp4"
        assert head.headers["content-disposition"].endswith("Generated%20test%20footage%20-%20Audio.m4a")
        response = client.get(route(data) + "/file")
        assert response.status_code == 200 and response.headers["content-type"] == "audio/mp4"
        assert response.content == (generated_media / "audio.m4a").read_bytes()
        assert client.get(route(data), headers=header(data)).json()["status"] == "saved"
        assert not list((tmp_path / "private").glob("job-*"))


def test_queue_positions_pending_and_running_cancellation(tmp_path, generated_media):
    client, processor = client_with(tmp_path, generated_media, waiting_jobs=1)
    processor.step_seconds = .4
    with client:
        analyze(client)
        first = job(client).json()
        wait_for(client, first, {"downloading_video"})
        pending = job(client).json()
        response = client.get(route(pending), headers=header(pending)).json()
        assert response["status"] == "queued" and response["queue_position"] == 1
        overflow = job(client)
        assert overflow.status_code == 429 and overflow.json()["error"]["code"] == "queue_full"
        assert client.delete(route(pending), headers=header(pending)).json()["status"] == "cancelled"
        following = job(client, 720).json()
        client.delete(route(first), headers=header(first))
        wait_for(client, first, {"cancelled"})
        assert wait_for(client, following, {"ready"})["height"] == 720
        assert len(list((tmp_path / "private").glob("job-*"))) == 1
    assert not list((tmp_path / "private").glob("job-*"))


def test_rate_limit_storage_and_origin_controls(tmp_path, generated_media):
    client, _ = client_with(tmp_path, generated_media, downloads_per_hour=2, analyses_per_hour=1)
    with client:
        response = client.post(API + "/analyze", json={"url": VIDEO_URL}, headers={"Origin": "https://example.org"})
        assert response.status_code == 403 and "default-src 'none'" in response.headers["content-security-policy"]
        assert client.post(API + "/analyze", json={"url": "https://127.0.0.1/" }).status_code == 422
        assert client.post(API + "/analyze", content=b"x" * 6000, headers={"Content-Type": "application/json"}).status_code == 413
        assert client.post(API + "/analyze", content=b"", headers={"Content-Type": "application/json"}).status_code == 422
        assert analyze(client).status_code == 200
        assert analyze(client).status_code == 429
        assert job(client, 480).status_code == 422
        assert job(client, 360).status_code == 422
        denied = job(client)
        assert denied.status_code == 429 and denied.headers["Retry-After"]


def test_expiration_storage_and_bandwidth(tmp_path, generated_media):
    client, _ = client_with(tmp_path, generated_media, retention_seconds=1, max_file_bytes=100_000,
                            temp_budget_bytes=200_000, bandwidth_bytes_per_day=1000)
    with client:
        analyze(client)
        first = job(client).json()
        wait_for(client, first, {"ready"})
        limited = client.head(route(first) + "/file", headers=header(first))
        assert limited.status_code == 429 and limited.headers["Retry-After"]
        next_result = job(client).json()
        assert wait_for(client, next_result, {"failed"})["error"]["code"] == "storage_limit"
        wait_for(client, first, {"expired"})
        assert client.get(route(first) + "/file", headers=header(first)).status_code == 410
        assert not list((tmp_path / "private").glob("job-*"))


def test_startup_cleanup_and_upstream_failure(tmp_path, generated_media):
    client, processor = client_with(tmp_path, generated_media, public_url="https://video.example.org")
    root = tmp_path / "private"
    root.mkdir(mode=0o700)
    leftover = root / "job-arbitrary"  # Unowned directory names are left alone.
    leftover.mkdir()
    stale = root / "job-abcdef12"
    stale.mkdir()
    processor.failure = "upstream_rate_limited"
    with client:
        assert leftover.exists() and not stale.exists()
        response = analyze(client)
        assert response.status_code == 502
        assert response.json()["error"]["code"] == "upstream_rate_limited"
        assert client.get("/robots.txt").text.endswith("https://video.example.org/sitemap.xml\n")
        assert "https://video.example.org/" in client.get("/sitemap.xml").text


def test_live_route_requires_a_completed_livestream(tmp_path, generated_media):
    client, _ = client_with(tmp_path, generated_media)
    with client:
        assert analyze(client, f"https://youtube.com/live/{VIDEO_ID}").json()["error"]["code"] == "live_video"
        assert analyze(client, f"https://youtube.com/watch?v={VIDEO_ID}").status_code == 200


def test_unexpected_errors_do_not_expose_internal_details(tmp_path, generated_media, monkeypatch, caplog):
    client, processor = client_with(tmp_path, generated_media)

    async def fail(_):
        raise RuntimeError("/private/internal-path with untrusted upstream metadata")

    monkeypatch.setattr(processor, "analyze", fail)
    with client:
        response = analyze(client)
        assert response.status_code == 500
        assert response.json()["error"]["code"] == "internal_error"
        assert "internal-path" not in response.text
        assert "internal-path" not in caplog.text


def test_chunked_body_cannot_bypass_limit(tmp_path, generated_media):
    client, _ = client_with(tmp_path, generated_media)
    with client:
        response = client.post(API + "/analyze", content=(b"x" * 2049 for _ in range(2)),
                               headers={"Content-Type": "application/json"})
        assert response.status_code == 413
        assert response.json()["error"]["code"] == "body_too_large"
