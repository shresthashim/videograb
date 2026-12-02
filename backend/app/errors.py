from enum import StrEnum


ERRORS = {
    "invalid_url": (422, "Enter an HTTPS link to a single YouTube video."),
    "invalid_request": (422, "Check the submitted video and quality."),
    "body_too_large": (413, "The request is too large."),
    "same_origin_required": (403, "Open VideoGrab directly to use the downloader."),
    "video_unavailable": (404, "YouTube says this video is unavailable. Check the link."),
    "authentication_required": (403, "This video requires an account or is access restricted."),
    "restricted_video": (403, "This video is restricted or protected and cannot be downloaded here."),
    "live_video": (422, "Try again after the live stream has ended and YouTube has processed it."),
    "resolution_unavailable": (422, "Choose an available resolution from the analysis and try again."),
    "audio_unavailable": (422, "Audio-only M4A is unavailable for this video. Try another source."),
    "unsupported_codec": (422, "This video does not offer compatible H.264 video and AAC audio for MP4."),
    "file_too_large": (422, "The download exceeds the file size limit. Try a smaller option or a shorter video."),
    "duration_limit": (422, "This video exceeds the duration limit. Try a shorter video."),
    "rate_limited": (429, "Too many attempts. Please try again later."),
    "analysis_busy": (429, "The analyzer is busy. Please try again in a moment."),
    "queue_full": (429, "The download queue is full. Please try again in a moment."),
    "bandwidth_limit": (429, "This service has reached its download bandwidth limit. Try again later."),
    "storage_limit": (503, "Temporary storage is busy. Try again after existing downloads finish."),
    "upstream_blocked": (502, "YouTube denied automated access from this server. Try the official options below."),
    "upstream_media_denied": (502, "YouTube declined the media transfer for this format. Try the official options below."),
    "upstream_verification_required": (
        502, "Google requires traffic verification for automated access from this server. Try the official options below.",
    ),
    "upstream_destination_rejected": (502, "VideoGrab rejected an unexpected network destination while retrieving this video."),
    "upstream_rate_limited": (502, "YouTube is limiting requests from this server. Try again later."),
    "upstream_proxy_failed": (502, "The server could not reach YouTube through its outbound proxy. Try again in a moment."),
    "upstream_error": (502, "YouTube could not be reached or the transfer was interrupted. Try again."),
    "processing_failed": (500, "The download could not be prepared or verified. Try another available option."),
    "processing_timeout": (504, "Processing took too long. Try a shorter video or a lower quality."),
    "analysis_required": (409, "The analysis expired or the server restarted. Analyze the video again."),
    "job_missing": (404, "This download is unavailable. It may have expired or the server may have restarted."),
    "download_expired": (410, "This file expired or was already saved. Prepare a new download."),
    "download_not_ready": (409, "The file is still being prepared or is already being transferred."),
    "service_unavailable": (503, "Video processing is temporarily unavailable."),
    "internal_error": (500, "Something went wrong. Please try again."),
}


class AppError(Exception):
    def __init__(self, code: str, retry_after: int | None = None):
        self.code = code
        self.status, self.message = ERRORS[code]
        self.retry_after = retry_after
        super().__init__(self.message)

    def detail(self) -> dict[str, str]:
        return {"code": self.code, "message": self.message}


class DestinationReason(StrEnum):
    INVALID_HTTPS_URL = "invalid_https_url"
    UNLISTED_HOST = "unlisted_host"
    UNLISTED_REDIRECT_HOST = "unlisted_redirect_host"
    CONSENT_REQUIRED = "consent_required"
    SIGN_IN_REQUIRED = "sign_in_required"
    GOOGLE_TRAFFIC_CHALLENGE = "google_traffic_challenge"
    DNS_EMPTY = "dns_empty"
    DNS_NONPUBLIC_ADDRESS = "dns_nonpublic_address"


class DestinationRejected(AppError):
    def __init__(self, reason: DestinationReason, *, redirect_host: str | None = None):
        super().__init__("upstream_destination_rejected")
        self.reason = reason
        self.redirect_host = redirect_host
