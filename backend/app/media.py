from dataclasses import dataclass
from math import isfinite

from .config import Settings
from .errors import AppError
from .schemas import QUALITIES, AudioOption, DownloadOption, DownloadQuality, Option, Video
from .security import THUMBNAIL, https_url, upstream_url


@dataclass(frozen=True)
class Source:
    url: str
    user_agent: str
    size: int | None
    chunk_size: int | None = None
    headers: tuple[tuple[str, str], ...] = ()
    available_at: float | None = None


@dataclass(frozen=True)
class Selection:
    option: DownloadOption
    video: Source | None
    audio: Source | None


def number(value) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool) and 0 < value < 1e12 and isfinite(value):
        return float(value)
    return None


def text(value, fallback: str, length: int = 240) -> str:
    if not isinstance(value, str):
        return fallback
    return " ".join(value.split())[:length] or fallback


def size(fmt: dict, duration: float) -> int | None:
    known = number(fmt.get("filesize") or fmt.get("filesize_approx"))
    bitrate = number(fmt.get("tbr"))
    if known:
        return int(known)
    return int(duration * bitrate * 125) if bitrate else None


def codec(fmt: dict, name: str) -> str:
    return text(fmt.get(name), "none", 40)


def h264(value: str) -> bool:
    return value == "h264" or value.startswith(("avc1", "avc3"))


def aac(value: str) -> bool:
    return value == "aac" or value.startswith("mp4a.40.")


def source(fmt: dict, duration: float) -> Source:
    headers = fmt.get("http_headers")
    headers = headers if isinstance(headers, dict) else {}
    safe_headers = {
        name.lower(): value for name, raw in headers.items()
        if isinstance(name, str) and name.lower() in {"user-agent", "accept", "accept-language", "sec-fetch-mode"}
        and (value := text(raw, "", 256)) and all(32 <= ord(char) < 127 for char in value)
    }
    user_agent = safe_headers.pop("user-agent", "Mozilla/5.0")
    options = fmt.get("downloader_options")
    chunk_size = options.get("http_chunk_size") if isinstance(options, dict) else None
    if type(chunk_size) is not int or chunk_size <= 0:
        chunk_size = None
    return Source(
        fmt["url"], user_agent, size(fmt, duration), chunk_size, tuple(safe_headers.items()),
        available_at=number(fmt.get("available_at")),
    )


def quality_of(fmt: dict) -> int | None:
    width, height = number(fmt.get("width")), number(fmt.get("height"))
    if not width or not height or not width.is_integer() or not height.is_integer():
        return None
    short_edge = int(min(width, height))
    if short_edge == 1080 and max(width, height) < 1920:
        return None
    return short_edge if short_edge in QUALITIES else None


def direct(fmt: dict) -> bool:
    if fmt.get("has_drm") or fmt.get("protocol") != "https":
        return False
    try:
        upstream_url(fmt.get("url") or "", media_only=True)
    except AppError:
        return False
    return True


def inspect_formats(info: dict, identifier: str, settings: Settings) -> tuple[Video, dict[DownloadQuality, Selection]]:
    if info.get("id") != identifier or info.get("_type", "video") != "video":
        raise AppError("video_unavailable")
    if info.get("is_live") or info.get("live_status") in {"is_live", "is_upcoming", "post_live"}:
        raise AppError("live_video")
    if info.get("availability") not in {None, "public", "unlisted"} or (number(info.get("age_limit")) or 0) >= 18:
        raise AppError("authentication_required")
    if info.get("has_drm") is True:
        raise AppError("restricted_video")
    duration = number(info.get("duration"))
    if duration is None:
        raise AppError("video_unavailable")
    if duration > settings.max_duration_seconds:
        raise AppError("duration_limit")

    raw_formats = info.get("formats")
    formats = [fmt for fmt in raw_formats if isinstance(fmt, dict) and not fmt.get("has_drm")] if isinstance(raw_formats, list) else []
    if not formats and isinstance(raw_formats, list) and any(
        isinstance(fmt, dict) and fmt.get("has_drm") for fmt in raw_formats
    ):
        raise AppError("restricted_video")
    streams = [fmt for fmt in formats if direct(fmt)]
    def language_preference(fmt: dict) -> int:
        value = fmt.get("language_preference")
        return value if isinstance(value, int) else 0

    audio = sorted(
        (fmt for fmt in streams if fmt.get("ext") in {"m4a", "mp4"} and codec(fmt, "vcodec") == "none"
         and aac(codec(fmt, "acodec")) and language_preference(fmt) >= -1),
        key=lambda fmt: (language_preference(fmt), number(fmt.get("abr")) or 0),
        reverse=True,
    )
    selections: dict[DownloadQuality, Selection] = {}
    audio_option = AudioOption(available=False, reason="No compatible AAC audio stream.")
    for track in audio:
        audio_source = source(track, duration)
        if audio_source.size is not None and audio_source.size > settings.max_file_bytes:
            audio_option.reason = "Over the estimated file size limit."
            continue
        audio_option = AudioOption(
            available=True, estimated_bytes=audio_source.size, audio_codec=codec(track, "acodec"),
        )
        selections["audio"] = Selection(audio_option, None, audio_source)
        break

    options = []
    for quality in QUALITIES:
        base = Option(quality=quality, available=False)
        matching = [fmt for fmt in formats if quality_of(fmt) == quality]
        if quality > settings.max_resolution:
            base.reason = "Above this server’s quality limit."
        elif not matching:
            base.reason = "Unavailable at the source."
        else:
            compatible = [
                fmt for fmt in streams if quality_of(fmt) == quality and fmt.get("ext") == "mp4"
                and h264(codec(fmt, "vcodec"))
            ]
            compatible.sort(key=lambda fmt: (number(fmt.get("fps")) or 0, number(fmt.get("vbr") or fmt.get("tbr")) or 0), reverse=True)
            oversized = False
            for video in compatible:
                audio_candidates = (
                    [None] if aac(codec(video, "acodec")) else audio if codec(video, "acodec") == "none" else []
                )
                video_source = source(video, duration)
                for track in audio_candidates:
                    audio_source = source(track, duration) if track is not None else None
                    known = video_source.size is not None and (audio_source is None or audio_source.size is not None)
                    estimate = (video_source.size or 0) + ((audio_source.size or 0) if audio_source else 0)
                    if estimate > settings.max_file_bytes:
                        oversized = True
                        continue
                    base = Option(
                        quality=quality, available=True, width=int(video["width"]), height=int(video["height"]),
                        fps=number(video.get("fps")), estimated_bytes=estimate if known else None,
                        video_codec=codec(video, "vcodec"), audio_codec=codec(video if track is None else track, "acodec"),
                        audio=True,
                    )
                    selections[quality] = Selection(base, video_source, audio_source)
                    break
                if base.available:
                    break
            if not base.available:
                base.reason = "Over the estimated file size limit." if oversized else "No compatible H.264 and AAC MP4 streams."
        options.append(base)

    thumbnail = None
    if isinstance(info.get("thumbnail"), str):
        try:
            candidate = https_url(info["thumbnail"])
            if candidate.hostname in THUMBNAIL and len(candidate.geturl()) < 2048:
                thumbnail = candidate.geturl()
        except ValueError:
            pass
    return Video(
        video_id=identifier, title=text(info.get("title"), "YouTube video"), thumbnail=thumbnail,
        channel=text(info.get("channel") or info.get("uploader"), "Unknown channel"), duration=duration,
        completed_live=info.get("live_status") == "was_live" or info.get("was_live") is True,
        available_resolutions=sorted({q for fmt in formats if (q := quality_of(fmt))}, reverse=True),
        available_containers=sorted({text(fmt.get("ext"), "", 15) for fmt in formats} - {""})[:32],
        video_codecs=sorted({codec(fmt, "vcodec") for fmt in formats} - {"none"})[:32],
        audio_codecs=sorted({codec(fmt, "acodec") for fmt in formats} - {"none"})[:32],
        options=options, audio_option=audio_option,
    ), selections
