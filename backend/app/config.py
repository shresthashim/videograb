from pathlib import Path
from typing import Annotated
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from .proxy import Proxy, parse_proxy

ROOT = Path(__file__).resolve().parents[2]
Positive = Annotated[int, Field(gt=0)]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="VIDEOGRAB_", env_file=".env", extra="ignore")

    max_duration_seconds: Positive = 900
    max_file_bytes: Annotated[int, Field(ge=1024)] = 150_000_000
    concurrent_jobs: Annotated[int, Field(ge=1, le=8)] = 1
    waiting_jobs: Annotated[int, Field(ge=0, le=50)] = 3
    downloads_per_hour: Positive = 5
    analyses_per_hour: Positive = 20
    concurrent_analyses: Annotated[int, Field(ge=1, le=4)] = 1
    analysis_timeout_seconds: Positive = 45
    job_timeout_seconds: Positive = 300
    retention_seconds: Positive = 600
    metadata_ttl_seconds: Positive = 600
    temp_budget_bytes: Positive = 750_000_000
    max_resolution: Annotated[int, Field(ge=360, le=1080)] = 1080
    bandwidth_bytes_per_day: Annotated[int, Field(ge=0)] = 150_000_000
    request_body_bytes: Annotated[int, Field(ge=2048, le=65536)] = 4096
    temp_dir: Path = Path("/tmp/videograb")
    web_dir: Path = ROOT / "frontend" / "dist"
    deno_path: str = "deno"
    public_url: str = ""
    trust_render_ingress: bool = False
    # Outbound proxy for YouTube traffic, e.g. http://user:pass@host:port or socks5h://host:port.
    proxy_url: SecretStr = SecretStr("")

    @field_validator("proxy_url")
    @classmethod
    def check_proxy_url(cls, value: SecretStr) -> SecretStr:
        parse_proxy(value.get_secret_value())
        return value

    @property
    def upstream_proxy(self) -> Proxy | None:
        return parse_proxy(self.proxy_url.get_secret_value())

    @field_validator("public_url")
    @classmethod
    def check_public_url(cls, value: str) -> str:
        if not value:
            return value
        url = urlsplit(value)
        if (
            url.scheme != "https" or not url.hostname or url.username is not None
            or url.password is not None or url.port is not None or url.path not in {"", "/"}
            or url.query or url.fragment or url.netloc != url.hostname
            or any(char not in "abcdefghijklmnopqrstuvwxyz0123456789.-" for char in url.hostname)
        ):
            raise ValueError("Public URL must be an HTTPS origin")
        return value.rstrip("/")

    @model_validator(mode="after")
    def check_budgets(self):
        if self.temp_budget_bytes < self.max_file_bytes * 2:
            raise ValueError("The temporary storage budget must cover input and output")
        return self
