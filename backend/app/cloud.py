"""Fail-closed launch commands for hosted API and worker containers."""

import logging
import os
import sys
from urllib.parse import urlsplit

from .settings import Settings


def validate_transports(settings):
    redis = urlsplit(settings.redis_url)
    rabbit = urlsplit(settings.rabbit_url)
    if (not settings.cloud_mode or redis.scheme != "rediss" or not redis.hostname or not redis.password
            or redis.query or rabbit.scheme != "amqps" or not rabbit.hostname
            or not rabbit.username or not rabbit.password or not settings.object_secure
            or not settings.object_access_key or not settings.object_secret_key):
        raise SystemExit("Hosted services require cloud mode and authenticated TLS for Redis, RabbitMQ and storage.")


def run():
    validate_transports(Settings())
    if sys.argv[1:] == ["worker"]:
        from .worker import run as start_worker
        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
        start_worker()
    elif sys.argv[1:] == ["api"]:
        import uvicorn
        uvicorn.run("app.api:app", host="0.0.0.0", port=int(os.getenv("PORT", "8000")),
                    limit_concurrency=12, timeout_keep_alive=3, access_log=False)
    else:
        raise SystemExit("Specify api or worker.")


if __name__ == "__main__":
    run()
