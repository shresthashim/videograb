import socket
import threading

import pytest
from pydantic import ValidationError

from backend.app.config import Settings
from backend.app.errors import AppError, DestinationReason, DestinationRejected
from backend.app.processing import Processor
from backend.app.proxy import Proxy, open_tunnel, parse_proxy
from backend.app.security import guarded_connection

PUBLIC = (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("142.250.181.46", 443))


class FakeConnectProxy:
    """A one-shot HTTP CONNECT proxy that records the request and replies with a fixed status."""

    def __init__(self, status: bytes = b"200 Connection established"):
        self.server = socket.create_server(("127.0.0.1", 0))
        self.port = self.server.getsockname()[1]
        self.status = status
        self.request = b""
        self.thread = threading.Thread(target=self.serve, daemon=True)
        self.thread.start()

    def serve(self):
        connection, _ = self.server.accept()
        with connection:
            while not self.request.endswith(b"\r\n\r\n"):
                self.request += connection.recv(1)
            connection.sendall(b"HTTP/1.1 " + self.status + b"\r\n\r\ntunnel-bytes")
            try:
                connection.recv(1)  # Hold the tunnel open until the client closes it.
            except OSError:
                pass

    def close(self):
        self.server.close()


@pytest.fixture
def youtube_dns(monkeypatch):
    real = socket.getaddrinfo

    def lookup(host, *args, **kwargs):
        return [PUBLIC] if host == "www.youtube.com" else real(host, *args, **kwargs)

    monkeypatch.setattr(socket, "getaddrinfo", lookup)


@pytest.mark.parametrize(("raw", "expected"), [
    ("", None),
    ("http://proxy.example:8080", Proxy("http", "proxy.example", 8080)),
    ("socks5h://user:p%40ss@proxy.example:1080", Proxy("socks5h", "proxy.example", 1080, "user", "p@ss")),
])
def test_parse_proxy(raw, expected):
    assert parse_proxy(raw) == expected


@pytest.mark.parametrize("raw", [
    "ftp://proxy.example:21", "http://proxy.example", "http://:8080", "http://proxy.example:8080/path",
    "http://proxy.example:8080?x=1", "http://proxy.example:99999", "proxy.example:8080",
])
def test_parse_proxy_rejects_invalid(raw):
    with pytest.raises(ValueError):
        parse_proxy(raw)


def test_credentials_stay_out_of_reprs():
    proxy = parse_proxy("http://user:hunter2@proxy.example:8080")
    settings = Settings(proxy_url="http://user:hunter2@proxy.example:8080")
    assert "hunter2" not in repr(proxy)
    assert "hunter2" not in repr(settings)
    assert settings.upstream_proxy == proxy


def test_invalid_proxy_setting_fails_fast():
    with pytest.raises(ValidationError):
        Settings(proxy_url="ftp://proxy.example:21")


def test_worker_environment_receives_real_proxy_url():
    processor = Processor(Settings(proxy_url="http://user:hunter2@proxy.example:8080"))
    assert processor.environment["VIDEOGRAB_PROXY_URL"] == "http://user:hunter2@proxy.example:8080"
    assert Processor(Settings()).environment["VIDEOGRAB_PROXY_URL"] == ""


def test_http_connect_tunnel_with_auth(youtube_dns):
    proxy = FakeConnectProxy()
    try:
        sock = guarded_connection(("www.youtube.com", 443), timeout=5,
                                  proxy=Proxy("http", "127.0.0.1", proxy.port, "user", "secret"))
        with sock:
            assert sock.recv(12) == b"tunnel-bytes"
        proxy.thread.join(5)
        lines = proxy.request.decode().split("\r\n")
        assert lines[0] == "CONNECT www.youtube.com:443 HTTP/1.1"
        assert "Proxy-Authorization: Basic dXNlcjpzZWNyZXQ=" in lines
    finally:
        proxy.close()


def test_rejected_tunnel_reports_proxy_failure():
    proxy = FakeConnectProxy(b"407 Proxy Authentication Required")
    try:
        with pytest.raises(AppError) as result:
            open_tunnel(Proxy("http", "127.0.0.1", proxy.port), "www.youtube.com", 443, timeout=5)
        assert result.value.code == "upstream_proxy_failed"
    finally:
        proxy.close()


def test_unreachable_proxy_reports_proxy_failure():
    with socket.create_server(("127.0.0.1", 0)) as unused:
        port = unused.getsockname()[1]
    with pytest.raises(AppError) as result:
        open_tunnel(Proxy("socks5h", "127.0.0.1", port), "www.youtube.com", 443, timeout=2)
    assert result.value.code == "upstream_proxy_failed"


def test_destination_guard_still_applies_through_proxy(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *_, **__: [(0, 0, 0, "", ("169.254.169.254", 443))])
    with pytest.raises(DestinationRejected) as result:
        guarded_connection(("www.youtube.com", 443), proxy=Proxy("http", "127.0.0.1", 9))
    assert result.value.reason is DestinationReason.DNS_NONPUBLIC_ADDRESS
