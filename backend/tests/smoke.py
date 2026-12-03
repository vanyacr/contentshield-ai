"""Verify the real Compose stack through the same origin the dashboard uses."""

import argparse
import json
from pathlib import Path
from time import monotonic, sleep
from urllib.request import Request, urlopen
from uuid import uuid4


def fetch(base: str, path: str, body=None, content_type=None):
    request = Request(base + path, data=body)
    if content_type:
        request.add_header("Content-Type", content_type)
    with urlopen(request, timeout=30) as response:
        return response.status, response.headers, response.read()


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def submit_png(base: str, png: bytes, filename: str) -> dict:
    boundary = uuid4().hex
    body = (
        f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        'Content-Type: image/png\r\n\r\n'
    ).encode() + png + f"\r\n--{boundary}--\r\n".encode()
    code, _, response = fetch(base, "/api/images", body, f"multipart/form-data; boundary={boundary}")
    submission = json.loads(response)
    require(code == 202 and submission["status"] == "queued", "Upload was not accepted as queued.")
    return submission


def run(base: str) -> None:
    _, _, dashboard = fetch(base, "/")
    require(b"ContentShield AI" in dashboard, "Dashboard HTML did not load.")
    _, _, readiness = fetch(base, "/api/health/ready")
    require(json.loads(readiness)["status"] == "ready", "A required service is unavailable.")

    fixture = Path(__file__).parent / "fixtures" / "astronaut.png"
    original = fixture.read_bytes()
    submitted = submit_png(base, original, fixture.name)
    path = "/api/images/" + submitted["id"]

    until = monotonic() + 45
    while True:
        _, _, response = fetch(base, path)
        job = json.loads(response)
        if job["status"] in {"completed", "failed"} or monotonic() >= until:
            break
        sleep(1)
    require(job["status"] == "completed", f"Image did not complete: {job['status']}")
    require(job["faces"] >= 1, "The real image pipeline did not detect a face.")

    _, _, stored = fetch(base, path + "/media/original")
    require(stored == original, "The original bytes did not round trip.")
    _, headers, processed = fetch(base, path + "/media/processed?download=true")
    require(headers["Content-Disposition"].startswith("attachment;"), "Missing download disposition.")
    require(processed.startswith(bytes.fromhex("89504e470d0a1a0a")) and processed != original,
            "The processed media is not a distinct PNG.")

    body = json.dumps({"text": "You are a useless idiot and nobody likes you."}).encode()
    _, _, response = fetch(base, "/api/text", body, "application/json")
    text = json.loads(response)
    require(text["flagged"] and len(text["scores"]) == 6, "Unexpected toxicity result.")

    _, _, response = fetch(base, "/api/history")
    recent = {record["id"] for record in json.loads(response)}
    require({job["id"], text["id"]} <= recent, "A submission is missing from history.")
    _, _, response = fetch(base, "/api/stats")
    stats = json.loads(response)
    require(stats["completed"] >= 1 and stats["flagged"] >= 1, "Moderation totals are missing.")
    print(f"Compose smoke test passed: image processed with {job['faces']} face(s), PNG downloaded, text flagged.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8080")
    run(parser.parse_args().base_url.rstrip("/"))
