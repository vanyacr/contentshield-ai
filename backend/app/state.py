"""Persist moderation records, dispatch intents and counters in Redis."""

import json
from datetime import datetime, timezone
from time import time

from redis import Redis
from redis.exceptions import WatchError

from .settings import MAX_ATTEMPTS, Settings

HISTORY = "cs:history"
OUTBOX = "cs:outbox"
STATS = "cs:stats"
HEARTBEAT = "cs:worker:heartbeat"
STAT_NAMES = ("images", "queued", "processing", "completed", "failed", "faces", "texts", "flagged")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def record_key(record_id: str) -> str:
    return f"cs:record:{record_id}"


class Records:
    def __init__(self, settings: Settings):
        self.redis = Redis.from_url(settings.redis_url, decode_responses=True, socket_timeout=3)

    def create(self, record: dict) -> None:
        record_id = record["id"]
        with self.redis.pipeline() as tx:
            tx.set(record_key(record_id), json.dumps(record))
            tx.zadd(HISTORY, {record_id: time()})
            if record["kind"] == "image":
                tx.zadd(OUTBOX, {record_id: time()})
                tx.hincrby(STATS, "images", 1)
                tx.hincrby(STATS, "queued", 1)
            else:
                tx.hincrby(STATS, "texts", 1)
                tx.hincrby(STATS, "flagged", int(record["flagged"]))
            tx.execute()

    def get(self, record_id: str) -> dict | None:
        raw = self.redis.get(record_key(record_id))
        return json.loads(raw) if raw else None

    def history(self, limit: int, offset: int) -> list[dict]:
        ids = self.redis.zrevrange(HISTORY, offset, offset + limit - 1)
        return [json.loads(raw) for raw in self.redis.mget([record_key(item) for item in ids]) if raw] if ids else []

    def statistics(self) -> dict:
        values = self.redis.hgetall(STATS)
        return {name: int(values.get(name, 0)) for name in STAT_NAMES}

    def due(self) -> list[str]:
        return self.redis.zrangebyscore(OUTBOX, "-inf", time(), start=0, num=10)

    def mark_published(self, record_id: str) -> None:
        self.redis.zrem(OUTBOX, record_id)

    def transition(
        self, record_id: str, previous: str, attempt: int, status: str, faces: int | None = None,
    ) -> bool:
        key = record_key(record_id)
        with self.redis.pipeline() as tx:
            while True:
                try:
                    tx.watch(key)
                    raw = tx.get(key)
                    if not raw:
                        return False
                    record = json.loads(raw)
                    expected = attempt - 1 if status == "processing" else attempt
                    if record["status"] != previous or record["attempts"] != expected:
                        return False
                    record.update(status=status, attempts=attempt, updated_at=utc_now(), faces=faces)
                    tx.multi()
                    if status == "queued":
                        tx.zadd(OUTBOX, {record_id: time() + 2 ** attempt})
                    if status == "failed":
                        record["error"] = "Image processing failed after repeated attempts."
                    if faces is not None:
                        tx.hincrby(STATS, "faces", faces)
                    tx.set(key, json.dumps(record))
                    tx.hincrby(STATS, previous, -1)
                    tx.hincrby(STATS, status, 1)
                    tx.execute()
                    return True
                except WatchError:
                    continue

    def fail_attempt(self, record_id: str, attempt: int) -> None:
        next_status = "failed" if attempt >= MAX_ATTEMPTS else "queued"
        self.transition(record_id, "processing", attempt, next_status)
