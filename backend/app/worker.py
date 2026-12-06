"""Confirm outbox publishes and acknowledge jobs after persisting their outcome."""

import json
import logging
import ssl
from time import monotonic, sleep
from uuid import UUID

import pika
from redis.exceptions import RedisError
from urllib3.exceptions import HTTPError
from minio.error import MinioException, S3Error

from .images import FaceBlur
from .settings import MAX_ATTEMPTS, Settings
from .state import HEARTBEAT, Records
from .storage import Images

LOGGER = logging.getLogger(__name__)


def connect(settings: Settings):
    if settings.rabbit_url:
        params = pika.URLParameters(settings.rabbit_url)
        if settings.rabbit_url.startswith("amqps://"):
            params.ssl_options = pika.SSLOptions(ssl.create_default_context(), params.host)
        params.heartbeat = 60
        params.socket_timeout = 4
        params.blocked_connection_timeout = 8
        return pika.BlockingConnection(params)
    return pika.BlockingConnection(pika.ConnectionParameters(
        host=settings.rabbit_host,
        port=settings.rabbit_port,
        credentials=pika.PlainCredentials(settings.rabbit_user, settings.rabbit_password),
        heartbeat=60,
        socket_timeout=4,
        blocked_connection_timeout=8,
    ))


def publish_due(channel, queue: str, records: Records) -> None:
    for record_id in records.due():
        record = records.get(record_id)
        if record and record["status"] == "queued":
            channel.basic_publish(
                exchange="", routing_key=queue, mandatory=True,
                body=json.dumps({"id": record_id, "attempt": record["attempts"] + 1}).encode(),
                properties=pika.BasicProperties(delivery_mode=2, content_type="application/json"),
            )
        records.mark_published(record_id)


def handle(body: bytes, records: Records, images: Images, blur: FaceBlur, redelivered: bool) -> None:
    try:
        message = json.loads(body)
        record_id = str(UUID(message["id"]))
        attempt = message["attempt"]
        if type(attempt) is not int or not 1 <= attempt <= MAX_ATTEMPTS:
            raise ValueError("Invalid attempt")
    except (ValueError, TypeError, KeyError, AttributeError):
        LOGGER.warning("Ignoring invalid queue message")
        return

    record = records.get(record_id)
    if not record or record["kind"] != "image" or not records.visible(record, record.get("owner")):
        return
    if redelivered and record["status"] == "processing" and record["attempts"] == attempt:
        LOGGER.warning("Processing interrupted for job %s, attempt %s", record_id, attempt)
        records.fail_attempt(record_id, attempt)
        return
    if not records.transition(record_id, "queued", attempt, "processing"):
        return

    try:
        output, faces = blur(images.read(f"{record_id}/original"))
        images.put(f"{record_id}/processed.png", output, "image/png")
    except Exception:
        LOGGER.exception("Image processing failed for job %s, attempt %s", record_id, attempt)
        records.fail_attempt(record_id, attempt)
    else:
        records.transition(record_id, "processing", attempt, "completed", faces=faces)


def run() -> None:
    settings = Settings()
    images = Images(settings)
    records = Records(settings)
    blur = FaceBlur()
    while True:
        try:
            images.ensure_bucket()
            with connect(settings) as connection:
                consumer = connection.channel()
                consumer.queue_declare(
                    queue=settings.queue, durable=True, arguments={"x-single-active-consumer": True}
                )
                consumer.basic_qos(prefetch_count=1)
                publisher = connection.channel()
                publisher.confirm_delivery()
                next_cleanup = monotonic()
                for delivery, _, body in consumer.consume(settings.queue, inactivity_timeout=1):
                    if delivery is not None:
                        handle(body, records, images, blur, delivery.redelivered)
                        consumer.basic_ack(delivery.delivery_tag)
                    if settings.cloud_mode and monotonic() >= next_cleanup:
                        try:
                            records.purge_expired(images.remove_job)
                        except (HTTPError, MinioException, S3Error, OSError):
                            LOGGER.warning("Retention cleanup will retry after storage becomes available")
                        next_cleanup = monotonic() + 15
                    publish_due(publisher, settings.queue, records)
                    records.redis.set(HEARTBEAT, "ok", ex=45)
        except (pika.exceptions.AMQPError, RedisError, HTTPError, MinioException, S3Error, OSError):
            LOGGER.exception("Worker connection interrupted")
            sleep(3)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    run()
