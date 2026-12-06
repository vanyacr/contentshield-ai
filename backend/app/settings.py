"""Environment-based configuration for the API and worker."""

import os
from dataclasses import dataclass, field
from pathlib import Path

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_REQUEST_BYTES = MAX_UPLOAD_BYTES + 128 * 1024
MAX_SIDE = 4096
MAX_PIXELS = 12_000_000
MIN_SIDE = 32
MAX_TEXT = 4000
MAX_ATTEMPTS = 3


@dataclass(frozen=True)
class Settings:
    redis_url: str = field(default_factory=lambda: os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0"))
    rabbit_host: str = field(default_factory=lambda: os.getenv("RABBITMQ_HOST", "127.0.0.1"))
    rabbit_port: int = field(default_factory=lambda: int(os.getenv("RABBITMQ_PORT", "5672")))
    rabbit_user: str = field(default_factory=lambda: os.getenv("RABBITMQ_USER", ""))
    rabbit_password: str = field(default_factory=lambda: os.getenv("RABBITMQ_PASSWORD", ""))
    object_endpoint: str = field(default_factory=lambda: os.getenv("S3_ENDPOINT", "127.0.0.1:8333"))
    object_access_key: str = field(default_factory=lambda: os.getenv("S3_ACCESS_KEY", ""))
    object_secret_key: str = field(default_factory=lambda: os.getenv("S3_SECRET_KEY", ""))
    object_secure: bool = field(default_factory=lambda: os.getenv("S3_SECURE", "false").lower() == "true")
    object_region: str = field(default_factory=lambda: os.getenv("S3_REGION", ""))
    bucket: str = field(default_factory=lambda: os.getenv("S3_BUCKET", "contentshield-media"))
    queue: str = "contentshield.images.v1"
    model_dir: Path = field(default_factory=lambda: Path(os.getenv("MODEL_DIR", "models")))
    cloud_mode: bool = field(default_factory=lambda: os.getenv("CS_CLOUD_MODE") == "1")
    invite_hashes: str = field(default_factory=lambda: os.getenv("CS_INVITE_HASHES", ""))
    web_origins: str = field(default_factory=lambda: os.getenv("CS_WEB_ORIGINS", ""))
    retention_seconds: int = field(default_factory=lambda: int(os.getenv("CS_RETENTION_SECONDS", "86400")))
    rabbit_url: str = field(default_factory=lambda: os.getenv("RABBITMQ_URL", ""))
