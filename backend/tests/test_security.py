import socket
import urllib.request
from email.message import Message

import pytest
from yt_dlp.networking import Request

from backend.app.errors import AppError, DestinationReason, DestinationRejected
from backend.app.media_process import GuardedRedirect, GuardedYoutubeDL
from backend.app.security import attachment_name, guarded_connection, upstream_url, youtube_video

from .fixtures import VIDEO_ID, VIDEO_URL


@pytest.mark.parametrize(("url", "live"), [
    (VIDEO_URL, False), (VIDEO_URL + "&list=PLplaylist&t=10", False),
    (f"https://youtu.be/{VIDEO_ID}?si=share", False),
    (f"https://M.YOUTUBE.COM/shorts/{VIDEO_ID}", False),
    (f"https://youtube.com/live/{VIDEO_ID}", True),
])
def test_youtube_link_normalization(url, live):
    assert youtube_video(url) == (VIDEO_ID, live)


@pytest.mark.parametrize("url", [
    f"http://www.youtube.com/watch?v={VIDEO_ID}", f"https://youtube.com.example.com/watch?v={VIDEO_ID}",
    f"https://youtube.com@127.0.0.1/watch?v={VIDEO_ID}", f"https://127.0.0.1@youtube.com/watch?v={VIDEO_ID}",
    f"https://youtube.com:443/watch?v={VIDEO_ID}", f"https://[::1]/watch?v={VIDEO_ID}",
    f"https://169.254.169.254/watch?v={VIDEO_ID}", "file:///etc/passwd",
    "https://youtube.com/playlist?list=PL000", "https://youtube.com/@creator",
    VIDEO_URL + "&v=12345678901", VIDEO_URL + "%0a", VIDEO_URL.replace("/watch", "/other/../watch"),
    VIDEO_URL.replace("youtube.com", "youtube.com\\@localhost"), VIDEO_URL.replace("youtube.com", "youtube.com\u0000"),
])
def test_non_video_or_malicious_input(url):
    with pytest.raises(AppError, match="single YouTube"):
        youtube_video(url)


@pytest.mark.parametrize("host", ["127.0.0.1", "169.254.169.254", "192.168.0.5", "::1", "::ffff:8.8.8.8", "ff02::1"])
def test_dns_guard_blocks_nonpublic_resolution(monkeypatch, host):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *_, **__: [(0, 0, 0, "", (host, 443))])
    with pytest.raises(DestinationRejected) as result:
        guarded_connection(("www.youtube.com", 443))
    assert result.value.code == "upstream_destination_rejected"
    assert result.value.reason is DestinationReason.DNS_NONPUBLIC_ADDRESS


def test_socket_uses_same_validated_record(monkeypatch):
    class FakeSocket:
        def settimeout(self, value):
            assert value == 10

        def connect(self, value):
            assert value == ("142.250.181.46", 443)

    monkeypatch.setattr(socket, "socket", lambda *_: FakeSocket())
    monkeypatch.setattr(socket, "getaddrinfo", lambda *_, **__: [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("142.250.181.46", 443)),
    ])
    assert isinstance(guarded_connection(("www.youtube.com", 443), timeout=10), FakeSocket)


def test_extractor_and_redirect_cannot_reach_other_hosts():
    with GuardedYoutubeDL({"quiet": True, "proxy": ""}, auto_init=False) as ydl:
        with pytest.raises(AppError) as error:
            ydl.urlopen(Request("https://169.254.169.254/latest/meta-data/"))
        assert error.value.code == "upstream_destination_rejected"
    with pytest.raises(AppError):
        GuardedRedirect().redirect_request(urllib.request.Request(VIDEO_URL), None, 302, "", Message(), "https://example.com/")
    assert upstream_url("https://a.googlevideo.com/videoplayback?x=1", media_only=True).hostname == "a.googlevideo.com"
    with pytest.raises(AppError):
        upstream_url("https://www.youtube.com/", media_only=True)


@pytest.mark.parametrize(("target", "reason", "logged_host"), [
    ("consent.youtube.com/", DestinationReason.CONSENT_REQUIRED, "consent.youtube.com"),
    ("accounts.google.com/", DestinationReason.SIGN_IN_REQUIRED, "accounts.google.com"),
    ("www.google.com/sorry/index", DestinationReason.GOOGLE_TRAFFIC_CHALLENGE, "www.google.com"),
    ("sorry.google.com/", DestinationReason.GOOGLE_TRAFFIC_CHALLENGE, "sorry.google.com"),
    ("www.google.com/sorry-about-that", DestinationReason.UNLISTED_REDIRECT_HOST, "www.google.com"),
    ("www.google.com.example.org/sorry/index", DestinationReason.UNLISTED_REDIRECT_HOST, "unrecognized"),
    ("www.google.com/search", DestinationReason.UNLISTED_REDIRECT_HOST, "www.google.com"),
    ("private-label.google.com/", DestinationReason.UNLISTED_REDIRECT_HOST, "*.google.com"),
    ("example.org/", DestinationReason.UNLISTED_REDIRECT_HOST, "unrecognized"),
])
def test_guard_reports_redirect_reason_without_following_it(target, reason, logged_host):
    with pytest.raises(DestinationRejected) as result:
        GuardedRedirect().redirect_request(
            urllib.request.Request(VIDEO_URL), None, 302, "", Message(),
            f"https://{target}?token=example",
        )
    assert result.value.reason is reason
    assert result.value.redirect_host == logged_host
    assert "example" not in result.value.message


def test_attachment_name():
    name = attachment_name('../../काठमाडौँ\r\n"file"', 1080)
    assert "/" not in name and "\r" not in name and "\n" not in name and '"' not in name
    assert name.endswith(" - 1080p.mp4")
