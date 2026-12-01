import ipaddress
import re
import socket
import unicodedata
from urllib.parse import parse_qs, urlsplit

from .errors import AppError, DestinationReason, DestinationRejected
from .schemas import DownloadQuality

VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}\Z")
JOB_ID = re.compile(r"[A-Za-z0-9_-]{24}\Z")
TOKEN = re.compile(r"[A-Za-z0-9_-]{43}\Z")
YOUTUBE = {"youtube.com", "www.youtube.com", "m.youtube.com"}
THUMBNAIL = {"i.ytimg.com", "i1.ytimg.com", "i2.ytimg.com", "i3.ytimg.com", "i4.ytimg.com"}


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
        if host in {"consent.youtube.com", "consent.google.com"}:
            raise DestinationRejected(DestinationReason.CONSENT_REQUIRED)
        if host == "accounts.google.com":
            raise DestinationRejected(DestinationReason.SIGN_IN_REQUIRED)
        raise DestinationRejected(DestinationReason.UNLISTED_REDIRECT_HOST)
    raise DestinationRejected(DestinationReason.UNLISTED_HOST)


def guarded_connection(address, timeout=None, source_address=None):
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
