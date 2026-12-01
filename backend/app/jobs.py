import asyncio
import errno
import fcntl
import hmac
import logging
import os
import re
import secrets
import shutil
import stat
import tempfile
import time
from collections import OrderedDict, deque
from dataclasses import dataclass, field
from pathlib import Path

from .config import Settings
from .errors import AppError
from .processing import Processor
from .schemas import DownloadOption, DownloadQuality, JobStatus, Video
from .security import JOB_ID, TOKEN

TERMINAL = {"ready", "failed", "cancelled", "expired", "saved"}
log = logging.getLogger(__name__)


class RateLimits:
    def __init__(self):
        self.windows = OrderedDict()

    def take(self, key: tuple[str, str], limit: int, now: float):
        window = self.windows.setdefault(key, deque())
        while window and window[0] <= now - 3600:
            window.popleft()
        if len(window) >= limit:
            raise AppError("rate_limited", max(1, int(window[0] + 3600 - now) + 1))
        if len(self.windows) > 8192:
            self.windows.pop(key)
            raise AppError("rate_limited", 60)
        window.append(now)
        self.windows.move_to_end(key)

    def prune(self, now: float):
        while self.windows:
            key, entries = next(iter(self.windows.items()))
            if entries[-1] > now - 3600:
                break
            del self.windows[key]


class Bandwidth:
    def __init__(self, limit: int):
        self.limit = limit
        self.delivered = deque()
        self.used = 0
        self.reserved = 0

    def check(self, size: int):
        now = time.monotonic()
        while self.delivered and self.delivered[0][0] <= now - 86400:
            _, used = self.delivered.popleft()
            self.used -= used
        if self.limit and self.used + self.reserved + size > self.limit:
            retry_after = max(1, int(self.delivered[0][0] + 86400 - now) + 1) if self.delivered else 60
            raise AppError("bandwidth_limit", retry_after)

    def reserve(self, size: int):
        self.check(size)
        self.reserved += size

    def finish(self, reserved: int, sent: int):
        self.reserved -= reserved
        if sent and self.limit:
            # Aggregate completed transfers by minute to bound quota bookkeeping.
            minute = int(time.monotonic() // 60) * 60 + 60
            if self.delivered and self.delivered[-1][0] == minute:
                _, prior = self.delivered.pop()
                sent += prior
                self.used -= prior
            self.delivered.append((minute, sent))
            self.used += sent


@dataclass
class Job:
    status: JobStatus
    token: str
    identifier: str
    title: str
    option: DownloadOption
    updated_at: float = field(default_factory=time.monotonic)
    changed: asyncio.Event = field(default_factory=asyncio.Event)
    task: asyncio.Task | None = None
    directory: Path | None = None
    file: Path | None = None
    reserved: int = 0
    serving: bool = False

    def update(self, stage, **values):
        self.status = self.status.model_copy(update={
            "status": stage, "progress": None, "speed_bytes": None, "eta_seconds": None,
            "queue_position": None, "downloadable": stage == "ready", **values,
        })
        self.updated_at = time.monotonic()
        previous = self.changed
        self.changed = asyncio.Event()
        previous.set()


class JobManager:
    def __init__(self, settings: Settings, processor: Processor):
        self.settings = settings
        self.processor = processor
        self.jobs: dict[str, Job] = {}
        self.pending: deque[Job] = deque()
        self.active = 0
        self.analyses = 0
        self.streams = 0
        self.cache: OrderedDict[str, tuple[float, Video]] = OrderedDict()
        self.limits = RateLimits()
        self.bandwidth = Bandwidth(settings.bandwidth_bytes_per_day)
        self.janitor: asyncio.Task | None = None
        self.lock = None
        self.stopping = False

    async def start(self):
        root = self.settings.temp_dir
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        info = root.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise RuntimeError("VideoGrab temporary directory must be private and owned by the service")
        descriptor = os.open(root / ".lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        self.lock = os.fdopen(descriptor, "rb")
        try:
            fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            for entry in root.iterdir():
                if re.fullmatch(r"job-[a-z0-9_]{8}", entry.name) and entry.is_dir() and not entry.is_symlink():
                    shutil.rmtree(entry)
            self.janitor = asyncio.create_task(self.sweep())
        except BaseException:
            self.lock.close()
            raise

    async def close(self):
        self.stopping = True
        tasks = [job.task for job in self.jobs.values() if job.task]
        if self.janitor:
            tasks.append(self.janitor)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        for job in self.jobs.values():
            self.clean(job)
        if self.lock:
            self.lock.close()

    def metadata(self, identifier: str) -> Video | None:
        cached = self.cache.get(identifier)
        if cached and time.monotonic() < cached[0]:
            self.cache.move_to_end(identifier)
            return cached[1]
        self.cache.pop(identifier, None)
        return None

    async def analyze(self, identifier: str, client: str):
        self.limits.take(("analyze", client), self.settings.analyses_per_hour, time.monotonic())
        cached = self.metadata(identifier)
        if cached:
            return cached
        if self.analyses >= self.settings.concurrent_analyses:
            raise AppError("analysis_busy", 3)
        self.analyses += 1
        try:
            video = await self.processor.analyze(identifier)
        except TimeoutError as exc:
            raise AppError("processing_timeout") from exc
        finally:
            self.analyses -= 1
        self.cache[identifier] = (time.monotonic() + self.settings.metadata_ttl_seconds, video)
        if len(self.cache) > 256:
            self.cache.popitem(last=False)
        return video

    def create(self, identifier: str, quality: DownloadQuality, client: str) -> Job:
        self.limits.take(("download", client), self.settings.downloads_per_hour, time.monotonic())
        metadata = self.metadata(identifier)
        if metadata is None:
            raise AppError("analysis_required")
        if quality == "audio":
            selected = metadata.audio_option
            if not selected.available:
                raise AppError("audio_unavailable")
        else:
            selected = next((row for row in metadata.options if row.quality == quality and row.available), None)
            if selected is None:
                raise AppError("resolution_unavailable")
        if len(self.jobs) >= 1024 or (
            self.active >= self.settings.concurrent_jobs and len(self.pending) >= self.settings.waiting_jobs
        ):
            raise AppError("queue_full", 10)
        job_id = secrets.token_urlsafe(18)
        job = Job(JobStatus(job_id=job_id, status="queued", quality=quality),
                  secrets.token_urlsafe(32), identifier, metadata.title, selected)
        self.jobs[job_id] = job
        self.pending.append(job)
        self.dispatch()
        return job

    def dispatch(self):
        if self.stopping:
            return
        while self.pending and self.active < self.settings.concurrent_jobs:
            job = self.pending.popleft()
            self.active += 1
            job.task = asyncio.create_task(self.run(job))
        for index, job in enumerate(self.pending, 1):
            job.update("queued", queue_position=index)

    async def run(self, job: Job):
        def report(stage, **values):
            if job.status.status != "cancelling":
                job.update(stage, **values)

        try:
            if job.status.status == "cancelling":
                raise asyncio.CancelledError
            audio_only = job.option.quality == "audio"
            reserve = self.settings.max_file_bytes if audio_only else self.settings.max_file_bytes * 2
            if (
                reserve + sum(item.reserved for item in self.jobs.values()) > self.settings.temp_budget_bytes
                or shutil.disk_usage(self.settings.temp_dir).free < reserve + 8_000_000
                + sum(item.reserved for item in self.jobs.values() if item.task and not item.file)
            ):
                raise AppError("storage_limit")
            job.directory = Path(tempfile.mkdtemp(prefix="job-", dir=self.settings.temp_dir))
            job.reserved = reserve
            job.update("downloading_audio" if audio_only else "downloading_video")
            async with asyncio.timeout(self.settings.job_timeout_seconds):
                job.file, info = await self.processor.process(job.identifier, job.option, job.directory, report)
            job.reserved = info["bytes"]
            job.update("ready", progress=100, expires_at=time.time() + self.settings.retention_seconds, **info)
        except asyncio.CancelledError:
            job.update("cancelled")
        except (TimeoutError, AppError) as exc:
            error = exc if isinstance(exc, AppError) else AppError("processing_timeout")
            job.update("failed", error=error.detail())
        except OSError as exc:
            error = AppError("storage_limit" if exc.errno in {errno.ENOSPC, errno.EDQUOT} else "processing_failed")
            job.update("failed", error=error.detail())
        except Exception:
            log.error("Media job failed unexpectedly")
            job.update("failed", error=AppError("processing_failed").detail())
        finally:
            if job.status.status != "ready":
                self.clean(job)
            self.active -= 1
            job.task = None
            self.dispatch()

    def authenticate(self, identifier: str, token: str | None) -> Job:
        job = self.jobs.get(identifier) if JOB_ID.fullmatch(identifier) else None
        if not job or not token or not TOKEN.fullmatch(token) or not hmac.compare_digest(job.token, token):
            raise AppError("job_missing")
        self.expire(job)
        return job

    def cancel(self, job: Job):
        if job in self.pending:
            self.pending.remove(job)
            job.update("cancelled")
            self.dispatch()
        elif job.task and job.status.status != "cancelling":
            was_queued = job.status.status == "queued"
            job.update("cancelling")
            if not was_queued:
                job.task.cancel()
        elif job.status.status == "ready" and not job.serving:
            self.clean(job)
            job.update("cancelled", expires_at=None)

    def clean(self, job: Job):
        if job.directory:
            try:
                shutil.rmtree(job.directory)
            except FileNotFoundError:
                pass
            except OSError:
                log.warning("Temporary cleanup will be retried")
                return
        job.directory = job.file = None
        job.reserved = 0

    def expire(self, job: Job):
        if job.status.status == "ready" and not job.serving and time.time() >= (job.status.expires_at or 0):
            self.clean(job)
            job.update("expired", expires_at=None)

    def file_details(self, job: Job) -> tuple[Path, int]:
        if job.status.status in {"saved", "expired"}:
            raise AppError("download_expired")
        if job.status.status != "ready" or job.serving or job.file is None:
            raise AppError("download_not_ready")
        if not job.file.is_file():
            self.clean(job)
            job.update("expired", expires_at=None)
            raise AppError("download_expired")
        size = job.status.bytes
        self.bandwidth.check(size)
        return job.file, size

    def begin_transfer(self, job: Job, size: int):
        self.bandwidth.reserve(size)
        job.serving = True
        job.status = job.status.model_copy(update={"downloadable": False})

    def complete_transfer(self, job: Job, reserved: int, sent: int, complete: bool):
        self.bandwidth.finish(reserved, sent)
        job.serving = False
        if complete:
            self.clean(job)
            job.update("saved", progress=100, expires_at=None)
        else:
            self.expire(job)
            if job.status.status == "ready":
                job.status = job.status.model_copy(update={"downloadable": True})

    async def sweep(self):
        while True:
            await asyncio.sleep(min(15, self.settings.retention_seconds))
            now = time.monotonic()
            self.limits.prune(now)
            for key, (expires, _) in list(self.cache.items()):
                if expires <= now:
                    del self.cache[key]
            for key, job in list(self.jobs.items()):
                self.expire(job)
                if job.status.status in TERMINAL - {"ready"} and not job.serving:
                    if job.directory:
                        self.clean(job)
                    if not job.directory and now - job.updated_at >= self.settings.retention_seconds:
                        del self.jobs[key]
