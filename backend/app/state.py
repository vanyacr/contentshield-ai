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
EXPIRY = "cs:expiry"
STAT_NAMES = ("images", "queued", "processing", "completed", "failed", "faces", "texts", "flagged")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def record_key(record_id: str) -> str:
    return f"cs:record:{record_id}"


def scoped(key: str, owner: str | None) -> str:
    return f"{key}:owner:{owner}" if owner else key


class Records:
    def __init__(self, settings: Settings):
        tls = {"ssl_check_hostname": True} if settings.redis_url.startswith("rediss://") else {}
        self.redis = Redis.from_url(settings.redis_url, decode_responses=True, socket_timeout=3,
                                    socket_connect_timeout=3, **tls)
        self.retention_seconds = settings.retention_seconds

    @staticmethod
    def visible(record, owner):
        return record.get("owner") == owner and record.get("expires_at", float("inf")) > time()

    def create(self, record: dict, owner: str | None = None) -> None:
        now = time()
        if owner:
            record = {**record, "owner": owner, "expires_at": now + self.retention_seconds}
        record_id = record["id"]
        stats = scoped(STATS, owner)
        with self.redis.pipeline() as tx:
            tx.set(record_key(record_id), json.dumps(record))
            tx.zadd(scoped(HISTORY, owner), {record_id: now})
            if owner:
                tx.zadd(EXPIRY, {record_id: record["expires_at"]})
            if record["kind"] == "image":
                tx.zadd(OUTBOX, {record_id: now})
                tx.hincrby(stats, "images", 1)
                tx.hincrby(stats, "queued", 1)
            else:
                tx.hincrby(stats, "texts", 1)
                tx.hincrby(stats, "flagged", int(record["flagged"]))
            tx.execute()

    def get(self, record_id: str) -> dict | None:
        raw = self.redis.get(record_key(record_id))
        return json.loads(raw) if raw else None

    def history(self, limit: int, offset: int, owner=None) -> list[dict]:
        ids = self.redis.zrevrange(scoped(HISTORY, owner), offset, offset + limit - 1)
        if not ids:
            return []
        records = (json.loads(raw) for raw in self.redis.mget([record_key(item) for item in ids]) if raw)
        return [record for record in records if self.visible(record, owner)]

    def statistics(self, owner=None) -> dict:
        values = self.redis.hgetall(scoped(STATS, owner))
        return {name: int(values.get(name, 0)) for name in STAT_NAMES}

    def purge_expired(self, remove_image) -> None:
        for record_id in self.redis.zrangebyscore(EXPIRY, "-inf", time(), start=0, num=10):
            key = record_key(record_id)
            with self.redis.pipeline() as tx:
                try:
                    tx.watch(key)
                    raw = tx.get(key)
                    if not raw:
                        self.redis.zrem(EXPIRY, record_id)
                        continue
                    record = json.loads(raw)
                    if record["kind"] == "image":
                        remove_image(record_id)
                    stats = scoped(STATS, record["owner"])
                    tx.multi()
                    tx.delete(key)
                    tx.zrem(scoped(HISTORY, record["owner"]), record_id)
                    tx.zrem(EXPIRY, record_id)
                    if record["kind"] == "image":
                        tx.zrem(OUTBOX, record_id)
                        tx.hincrby(stats, "images", -1)
                        tx.hincrby(stats, record["status"], -1)
                        tx.hincrby(stats, "faces", -(record.get("faces") or 0))
                    else:
                        tx.hincrby(stats, "texts", -1)
                        tx.hincrby(stats, "flagged", -int(record["flagged"]))
                    tx.execute()
                except WatchError:
                    continue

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
                    stats = scoped(STATS, record.get("owner"))
                    tx.multi()
                    if status == "queued":
                        tx.zadd(OUTBOX, {record_id: time() + 2 ** attempt})
                    if status == "failed":
                        record["error"] = "Image processing failed after repeated attempts."
                    if faces is not None:
                        tx.hincrby(stats, "faces", faces)
                    tx.set(key, json.dumps(record))
                    tx.hincrby(stats, previous, -1)
                    tx.hincrby(stats, status, 1)
                    tx.execute()
                    return True
                except WatchError:
                    continue

    def fail_attempt(self, record_id: str, attempt: int) -> None:
        next_status = "failed" if attempt >= MAX_ATTEMPTS else "queued"
        self.transition(record_id, "processing", attempt, next_status)
