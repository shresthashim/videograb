"""Optional outbound proxy for YouTube traffic.

Datacenter IPs (Render, most clouds) are often challenged by Google with a traffic
verification page. Routing upstream traffic through a proxy with a different egress
IP avoids that. The destination is still validated by the caller before tunnelling.
"""

import base64
import socket
from dataclasses import dataclass, field
from urllib.parse import unquote, urlsplit

from yt_dlp.socks import ProxyType, sockssocket

from .errors import AppError

SCHEMES = {"http", "socks5", "socks5h"}
MAX_RESPONSE_HEAD = 8192


@dataclass(frozen=True)
class Proxy:
    scheme: str
    host: str
    port: int
    username: str | None = field(default=None, repr=False)
    password: str | None = field(default=None, repr=False)


def parse_proxy(raw: str) -> Proxy | None:
    """Parse `http://user:pass@host:port`, `socks5://…` or `socks5h://…`. Empty means no proxy."""
    raw = raw.strip()
    if not raw:
        return None
    try:
        url = urlsplit(raw)
        port = url.port
    except ValueError:
        raise ValueError("Proxy URL is malformed") from None
    if url.scheme not in SCHEMES:
        raise ValueError("Proxy URL must use http, socks5 or socks5h")
    if not url.hostname or port is None:
        raise ValueError("Proxy URL must include a host and port")
    if url.path not in {"", "/"} or url.query or url.fragment:
        raise ValueError("Proxy URL must not include a path, query or fragment")
    username = unquote(url.username) if url.username is not None else None
    password = unquote(url.password) if url.password is not None else None
    if any(c in (value or "") for value in (username, password) for c in "\r\n\x00"):
        raise ValueError("Proxy credentials contain invalid characters")
    return Proxy(url.scheme, url.hostname, port, username, password)


def _read_head(sock: socket.socket) -> bytes:
    # Byte at a time so nothing after the header (the TLS handshake) is consumed.
    head = b""
    while not head.endswith(b"\r\n\r\n"):
        byte = sock.recv(1)
        if not byte or len(head) >= MAX_RESPONSE_HEAD:
            raise AppError("upstream_proxy_failed")
        head += byte
    return head


def _http_tunnel(proxy: Proxy, host: str, port: int, timeout) -> socket.socket:
    sock = socket.create_connection((proxy.host, proxy.port), timeout)
    try:
        lines = [f"CONNECT {host}:{port} HTTP/1.1", f"Host: {host}:{port}"]
        if proxy.username is not None:
            token = base64.b64encode(f"{proxy.username}:{proxy.password or ''}".encode()).decode()
            lines.append(f"Proxy-Authorization: Basic {token}")
        sock.sendall(("\r\n".join(lines) + "\r\n\r\n").encode())
        status = _read_head(sock).split(b"\r\n", 1)[0].split(b" ", 2)
        if len(status) < 2 or not status[0].startswith(b"HTTP/") or status[1] != b"200":
            raise AppError("upstream_proxy_failed")
        return sock
    except BaseException:
        sock.close()
        raise


def _socks_tunnel(proxy: Proxy, host: str, port: int, timeout) -> socket.socket:
    sock = sockssocket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.settimeout(timeout)
        sock.setproxy(ProxyType.SOCKS5, proxy.host, proxy.port, rdns=proxy.scheme == "socks5h",
                      username=proxy.username, password=proxy.password)
        sock.connect((host, port))
        return sock
    except BaseException:
        sock.close()
        raise


def open_tunnel(proxy: Proxy, host: str, port: int, timeout=None) -> socket.socket:
    """Return a socket connected to host:port through the proxy, ready for TLS."""
    try:
        if proxy.scheme == "http":
            return _http_tunnel(proxy, host, port, timeout)
        return _socks_tunnel(proxy, host, port, timeout)
    except OSError:
        # Covers refused/timed-out proxy connections and SOCKS errors alike.
        raise AppError("upstream_proxy_failed") from None
