import ipaddress
import re
import socket
import unicodedata
from urllib.parse import parse_qs, urlsplit

from .errors import AppError, DestinationReason, DestinationRejected
from .proxy import Proxy, open_tunnel
from .schemas import DownloadQuality

VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}\Z")
JOB_ID = re.compile(r"[A-Za-z0-9_-]{24}\Z")
TOKEN = re.compile(r"[A-Za-z0-9_-]{43}\Z")
YOUTUBE = {"youtube.com", "www.youtube.com", "m.youtube.com"}
THUMBNAIL = {"i.ytimg.com", "i1.ytimg.com", "i2.ytimg.com", "i3.ytimg.com", "i4.ytimg.com"}
CONSENT_HOSTS = {"consent.youtube.com", "consent.google.com"}
GOOGLE_FRONTENDS = {"google.com", "www.google.com", "ipv4.google.com", "ipv6.google.com"}
REDIRECT_PROVIDER_DOMAINS = {
    "google.com", "googleapis.com", "googlevideo.com", "gstatic.com", "youtube.com", "youtube-nocookie.com", "ytimg.com",
}
KNOWN_REDIRECT_HOSTS = CONSENT_HOSTS | GOOGLE_FRONTENDS | REDIRECT_PROVIDER_DOMAINS | {
    "accounts.google.com", "sorry.google.com", "www.youtube-nocookie.com",
}
REDIRECT_HOST_LABELS = KNOWN_REDIRECT_HOSTS | {f"*.{domain}" for domain in REDIRECT_PROVIDER_DOMAINS} | {"unrecognized"}


def https_url(raw: str):
    if "\\" in raw or any(ord(c) <= 32 or ord(c) == 127 for c in raw):
        raise ValueError("Invalid URL")
    url = urlsplit(raw)
    if url.scheme != "https" or not url.hostname or url.netloc.lower() != url.hostname:
        raise ValueError("Invalid HTTPS authority")
    return url


def youtube_video(raw: str) -> tuple[str, bool]:
    try:
        url = https_url(raw.strip())
        query = parse_qs(url.query, keep_blank_values=True, max_num_fields=30)
        if url.hostname == "youtu.be":
            parts = url.path.split("/")
            candidate = parts[1] if len(parts) == 2 else ""
        elif url.hostname in YOUTUBE:
            if url.path == "/watch" and len(query.get("v", [])) == 1:
                candidate = query["v"][0]
            else:
                parts = url.path.split("/")
                candidate = parts[2] if len(parts) == 3 and parts[1] in {"shorts", "live"} else ""
        else:
            candidate = ""
        if VIDEO_ID.fullmatch(candidate):
            return candidate, url.hostname in YOUTUBE and url.path.startswith("/live/")
    except ValueError:
        pass
    raise AppError("invalid_url")


def canonical(identifier: str) -> str:
    if not VIDEO_ID.fullmatch(identifier):
        raise AppError("invalid_url")
    return f"https://www.youtube.com/watch?v={identifier}"


def reject_redirect(host: str, path: str):
    reason = DestinationReason.UNLISTED_REDIRECT_HOST
    if host in CONSENT_HOSTS:
        reason = DestinationReason.CONSENT_REQUIRED
    elif host == "accounts.google.com":
        reason = DestinationReason.SIGN_IN_REQUIRED
    elif host == "sorry.google.com" or (
        host in GOOGLE_FRONTENDS and (path == "/sorry" or path.startswith("/sorry/"))
    ):
        reason = DestinationReason.GOOGLE_TRAFFIC_CHALLENGE

    # Label provider-owned subdomains without logging arbitrary host labels or URL data.
    label = host if host in KNOWN_REDIRECT_HOSTS else next(
        (f"*.{domain}" for domain in REDIRECT_PROVIDER_DOMAINS if host.endswith(f".{domain}")),
        "unrecognized",
    )
    raise DestinationRejected(reason, redirect_host=label)


def upstream_url(raw: str, *, media_only: bool = False, redirect: bool = False):
    try:
        url = https_url(raw)
    except (ValueError, TypeError):
        raise DestinationRejected(DestinationReason.INVALID_HTTPS_URL) from None

    host = url.hostname
    media = host.endswith(".googlevideo.com")
    if media or (not media_only and (
        host in YOUTUBE or host in THUMBNAIL
        or host in {"music.youtube.com", "youtu.be", "youtubei.googleapis.com", "jnn-pa.googleapis.com"}
    )):
        return url
    if redirect:
        reject_redirect(host, url.path)
    raise DestinationRejected(DestinationReason.UNLISTED_HOST)


def guarded_connection(address, timeout=None, source_address=None, *, proxy: Proxy | None = None):
    host, port = address
    records = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    if not records:
        raise DestinationRejected(DestinationReason.DNS_EMPTY)
    if any(
        not (ip := ipaddress.ip_address(record[4][0])).is_global or ip.is_multicast
        or getattr(ip, "ipv4_mapped", None) is not None or ip.is_reserved
        or (ip.version == 6 and (ip.sixtofour or ip.teredo))
        for record in records
    ):
        raise DestinationRejected(DestinationReason.DNS_NONPUBLIC_ADDRESS)
    if proxy is not None:
        # The destination passed the same checks; the proxy only changes the egress IP.
        return open_tunnel(proxy, host, port, timeout)
    for family, kind, protocol, _, sockaddr in records:
        sock = socket.socket(family, kind, protocol)
        try:
            sock.settimeout(timeout)
            if source_address:
                sock.bind(source_address)
            sock.connect(sockaddr)
            return sock
        except OSError:
            sock.close()
    raise OSError("Upstream connection failed")


def attachment_name(title: str, quality: DownloadQuality) -> str:
    normalized = unicodedata.normalize("NFKC", title)
    clean = "".join(c if c.isalnum() or c in " -_." else " " for c in normalized)
    clean = " ".join(clean.split()).strip(" .")[:100].strip(" .")
    suffix = "Audio.m4a" if quality == "audio" else f"{quality}p.mp4"
    return f"{clean or 'VideoGrab'} - {suffix}"
