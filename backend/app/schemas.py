from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

Quality = Literal[360, 480, 720, 1080]
DownloadQuality = Quality | Literal["audio"]
QUALITIES = (1080, 720, 480, 360)
VideoID = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{11}$")]
Stage = Literal[
    "queued", "downloading_video", "downloading_audio", "merging", "verifying",
    "cancelling", "ready", "failed", "cancelled", "expired", "saved",
]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class AnalyzeInput(Input):
    url: Annotated[str, Field(min_length=1, max_length=2048)]


class DownloadInput(Input):
    video_id: VideoID
    quality: DownloadQuality


class Option(BaseModel):
    quality: Quality
    available: bool
    reason: str | None = None
    width: int | None = None
    height: int | None = None
    fps: float | None = None
    estimated_bytes: int | None = None
    video_codec: str | None = None
    audio_codec: str | None = None
    container: Literal["mp4"] = "mp4"
    audio: bool = False


class AudioOption(BaseModel):
    quality: Literal["audio"] = "audio"
    container: Literal["m4a"] = "m4a"
    available: bool
    reason: str | None = None
    estimated_bytes: int | None = None
    audio_codec: str | None = None


DownloadOption = Option | AudioOption


class Video(BaseModel):
    video_id: VideoID
    title: str
    thumbnail: str | None = None
    channel: str
    duration: float
    completed_live: bool = False
    available_resolutions: list[int]
    available_containers: list[str]
    video_codecs: list[str]
    audio_codecs: list[str]
    options: list[Option]
    audio_option: AudioOption


class JobCreated(BaseModel):
    job_id: str
    token: str


class JobStatus(BaseModel):
    job_id: str
    status: Stage
    quality: DownloadQuality
    progress: int | None = None
    speed_bytes: int | None = None
    eta_seconds: int | None = None
    queue_position: int | None = None
    downloadable: bool = False
    width: int | None = None
    height: int | None = None
    bytes: int | None = None
    expires_at: float | None = None
    error: dict[str, str] | None = None
