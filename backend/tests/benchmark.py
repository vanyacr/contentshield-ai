"""Measure a bounded HTTP image workload against a local Compose stack."""

import argparse
import json
import math
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from statistics import median
from time import monotonic, sleep

from smoke import fetch, submit_png

FIXTURE = Path(__file__).parent / "fixtures" / "astronaut.png"


def run_job(base: str, png: bytes, index: int) -> dict:
    started = monotonic()
    try:
        job = submit_png(base, png, f"benchmark-{index}.png")
        accepted = monotonic()
        while monotonic() - accepted < 45:
            _, _, raw = fetch(base, "/api/images/" + job["id"])
            result = json.loads(raw)
            if result["status"] in {"completed", "failed"}:
                created = datetime.fromisoformat(result["created_at"])
                finished = datetime.fromisoformat(result["updated_at"])
                return {
                    "status": result["status"],
                    "submit_ms": (accepted - started) * 1000,
                    "processing_ms": (finished - created).total_seconds() * 1000,
                    "observed_ms": (monotonic() - started) * 1000,
                    "attempts": result["attempts"],
                }
            sleep(0.1)
        return {"status": "timeout"}
    except (OSError, RuntimeError, ValueError) as error:
        return {"status": "request_error", "error": str(error)}


def summary(values: list[float]) -> dict | None:
    if not values:
        return None
    ordered = sorted(values)
    return {
        "p50": round(median(ordered), 2),
        "p95": round(ordered[math.ceil(0.95 * len(ordered)) - 1], 2),
        "max": round(ordered[-1], 2),
    }


def run(base: str, count: int, concurrency: int) -> dict:
    png = FIXTURE.read_bytes()
    _, _, health = fetch(base, "/api/health/ready")
    if json.loads(health)["status"] != "ready":
        raise RuntimeError("Wait for Compose readiness before benchmarking.")
    if run_job(base, png, 0)["status"] != "completed":
        raise RuntimeError("The untimed warm-up job did not complete.")
    started = monotonic()
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        results = list(pool.map(lambda index: run_job(base, png, index), range(1, count + 1)))
    elapsed = monotonic() - started
    completed = [result for result in results if result["status"] == "completed"]
    failures = [result for result in results if result["status"] != "completed"]
    return {
        "jobs": count,
        "concurrency": concurrency,
        "fixture_bytes": len(png),
        "completed": len(completed),
        "failures": failures,
        "failure_rate_pct": round(100 * len(failures) / count, 2),
        "elapsed_s": round(elapsed, 3),
        "completed_per_second": round(len(completed) / elapsed, 2),
        "submit_ms": summary([result["submit_ms"] for result in completed]),
        "server_job_ms": summary([result["processing_ms"] for result in completed]),
        "observed_end_to_end_ms": summary([result["observed_ms"] for result in completed]),
        "retried_successes": sum(result["attempts"] > 1 for result in completed),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8080")
    parser.add_argument("--jobs", type=int, default=24)
    parser.add_argument("--concurrency", type=int, default=6)
    options = parser.parse_args()
    if not 1 <= options.concurrency <= min(options.jobs, 16) or options.jobs > 100:
        parser.error("Use 1–100 jobs and 1–16 concurrent clients, at most one client per job.")
    report = run(options.base_url.rstrip("/"), options.jobs, options.concurrency)
    print(json.dumps(report, indent=2))
    raise SystemExit(bool(report["failures"]))
