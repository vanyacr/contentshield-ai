"""Check broker acknowledgments and recovery on a disposable Compose project."""

import argparse
import json
import subprocess
from pathlib import Path
from time import monotonic, sleep

from smoke import fetch, require, submit_png

FIXTURE = Path(__file__).parent / "fixtures" / "astronaut.png"
QUEUE = "contentshield.images.v1"
WORKER_PROBE = """
import json
import os
import sys
from uuid import uuid4

import pika

from app.settings import Settings
from app.state import Records, utc_now
from app.storage import Images
from app.worker import connect, handle, publish_due

mode, record_id = sys.argv[1:]
settings = Settings()
records = Records(settings)
if mode == "missing-original":
    record_id = str(uuid4())
    now = utc_now()
    records.create({
        "id": record_id, "kind": "image", "name": "missing-original.png",
        "status": "queued", "created_at": now, "updated_at": now,
        "width": 512, "height": 512, "attempts": 0, "content_type": "image/png",
    })
    print(record_id)
else:
    with connect(settings) as connection:
        channel = connection.channel()
        channel.confirm_delivery()
        if mode == "duplicate":
            channel.basic_publish(
                "", settings.queue, json.dumps({"id": record_id, "attempt": 1}),
                pika.BasicProperties(delivery_mode=2), mandatory=True,
            )
        else:
            publish_due(channel, settings.queue, records)
            delivery, _, body = channel.basic_get(settings.queue, auto_ack=False)
            if delivery is None or json.loads(body) != {"id": record_id, "attempt": 1}:
                raise RuntimeError("Expected precisely the crash-test delivery.")
            def crash(_image):
                print("Claimed delivery without acknowledging it", flush=True)
                os._exit(73)
            handle(body, records, Images(settings), crash, delivery.redelivered)
            raise RuntimeError("Fault injection never reached the processing step.")
"""


class Compose:
    def __init__(self, project: str):
        self.command = ["docker", "compose", "--project-name", project]

    def run(self, *args: str, source=None, expected: int = 0) -> str:
        result = subprocess.run(
            self.command + list(args), input=source, capture_output=True, text=True, timeout=60,
        )
        if result.returncode != expected:
            raise RuntimeError(f"{' '.join(args[:3])} exited {result.returncode}: {result.stderr.strip()}")
        return result.stdout.strip()

    def queue_counts(self) -> tuple[int, int]:
        queues = self.run(
            "exec", "-T", "rabbitmq", "rabbitmqctl", "--quiet", "list_queues",
            "name", "messages_ready", "messages_unacknowledged", "--formatter=json",
        )
        (queue,) = [entry for entry in json.loads(queues) if entry["name"] == QUEUE]
        return queue["messages_ready"], queue["messages_unacknowledged"]

    def probe(self, mode: str, record_id: str = "", expected: int = 0) -> str:
        return self.run(
            "run", "--rm", "--no-deps", "-T", "worker", "python", "-", mode, record_id,
            source=WORKER_PROBE, expected=expected,
        )


def get(base: str, path: str) -> dict:
    return json.loads(fetch(base, path)[2])


def wait_for_job(base: str, record_id: str, status: str) -> dict:
    deadline = monotonic() + 30
    while monotonic() < deadline:
        record = get(base, "/api/images/" + record_id)
        if record["status"] == status:
            return record
        if record["status"] in {"completed", "failed"}:
            raise RuntimeError(f"Expected {status}, got {record['status']}.")
        sleep(0.2)
    raise RuntimeError(f"Job did not reach {status}.")


def wait_for_queue(compose: Compose, target: tuple[int, int]) -> None:
    deadline = monotonic() + 10
    while monotonic() < deadline:
        if compose.queue_counts() == target:
            return
        sleep(0.3)
    raise RuntimeError(f"Queue did not reach ready/unacknowledged counts {target}.")


def run(base: str, project: str) -> None:
    compose = Compose(project)
    require(compose.queue_counts() == (0, 0), "Use an idle, disposable Compose project.")
    png = FIXTURE.read_bytes()
    first = submit_png(base, png, "ack-check.png")
    complete = wait_for_job(base, first["id"], "completed")
    require(complete["attempts"] == 1, "Normal job unexpectedly retried.")
    wait_for_queue(compose, (0, 0))
    print("PASS: Normal delivery completed with zero ready or unacknowledged messages.", flush=True)

    before = get(base, "/api/stats")
    compose.probe("duplicate", first["id"])
    wait_for_queue(compose, (0, 0))
    require(get(base, "/api/stats") == before, "Duplicate delivery changed aggregate counters.")
    require(get(base, "/api/images/" + first["id"]) == complete, "Duplicate changed completed job.")
    print("PASS: Confirmed duplicate delivery drained without changing the job or counters.", flush=True)

    compose.run("stop", "worker")
    try:
        job = submit_png(base, png, "crash-check.png")
        captured = compose.probe("crash", job["id"], expected=73)
        require("without acknowledging" in captured, "The processing fault was not reached.")
        require(get(base, "/api/images/" + job["id"])["status"] == "processing", "Claim was not persisted.")
        wait_for_queue(compose, (1, 0))
    finally:
        compose.run("start", "worker")
    recovered = wait_for_job(base, job["id"], "completed")
    require(recovered["attempts"] == 2, "Expected recovery on attempt two.")
    wait_for_queue(compose, (0, 0))
    logs = compose.run("logs", "--no-color", "worker")
    require(f"Processing interrupted for job {job['id']}, attempt 1" in logs,
            "The worker did not report a redelivered interrupted claim.")
    print("PASS: A process exit after claim caused broker redelivery and success on attempt two.", flush=True)

    missing = compose.probe("missing-original")
    failed = wait_for_job(base, missing, "failed")
    require(failed["attempts"] == 3 and failed["faces"] is None, "Expected three failed attempts.")
    wait_for_queue(compose, (0, 0))
    print("PASS: Missing original exhausted three attempts and left the broker queue empty.", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:18080")
    parser.add_argument("--project", required=True, help="Name of an idle disposable Compose instance.")
    options = parser.parse_args()
    if options.project == "contentshield":
        parser.error("Use a separate Compose project so this check cannot stop the default worker.")
    run(options.base_url.rstrip("/"), options.project)
