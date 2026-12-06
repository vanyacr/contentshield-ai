"""Exercise the cloud boundary without introducing a public listener."""

import hashlib
import json
from dataclasses import replace

import fakeredis
import pytest
from fastapi.testclient import TestClient

from app.api import create_app
from app.cloud import validate_transports
from app.settings import Settings
from app.state import OUTBOX
from app.state import Records
from app.worker import handle
from test_moderation import MemoryImages, png, predict

ALICE = "test-invite-for-alice-only-000000000"
BOB = "test-invite-for-bob-only-00000000000"
ORIGIN = "https://demo.example.invalid"


def auth(key):
    return {"Authorization": "Bearer " + key, "Origin": ORIGIN}


@pytest.fixture
def cloud_workspace(monkeypatch):
    import app.state as state

    clock = [1700000000]
    monkeypatch.setattr(state, "time", lambda: clock[0])
    config = Settings(
        cloud_mode=True, web_origins=ORIGIN, retention_seconds=60,
        invite_hashes=json.dumps({hashlib.sha256(token.encode()).hexdigest(): name
                                  for token, name in ((ALICE, "alice"), (BOB, "bob"))}),
    )
    records = Records(config)
    records.redis = fakeredis.FakeRedis(decode_responses=True)
    images = MemoryImages()
    with TestClient(create_app(config, records, images, predict)) as client:
        yield client, records, images, clock


def test_cloud_requires_keys_and_exact_origin(cloud_workspace):
    client, _, _, _ = cloud_workspace
    assert client.get("/api/health/live").status_code == 200
    assert client.get("/api/health/ready").status_code == 401
    assert client.get("/api/history", headers=auth("wrong-token")).status_code == 401
    headers = {"Origin": ORIGIN, "Access-Control-Request-Method": "POST",
               "Access-Control-Request-Headers": "Authorization, Content-Type"}
    assert client.options("/api/text", headers=headers).headers["access-control-allow-origin"] == ORIGIN
    headers["Origin"] = "https://other.example.invalid"
    assert "access-control-allow-origin" not in client.options("/api/text", headers=headers).headers
    assert client.post("/api/text", json={"text": "That was a helpful answer."},
                       headers={**auth(ALICE), "Origin": headers["Origin"]}).status_code == 403


def test_tenants_isolate_jobs_media_history_and_totals(cloud_workspace):
    client, records, _, _ = cloud_workspace
    image = client.post("/api/images", headers=auth(ALICE), files={"file": ("case.png", png(), "image/png")})
    assert image.status_code == 202
    image_id = image.json()["id"]
    text = client.post("/api/text", headers=auth(ALICE), json={"text": "That was a helpful answer."})
    assert text.status_code == 200
    assert "owner" not in image.json() and "owner" not in text.json()
    text_id = text.json()["id"]
    for path in (f"/api/images/{image_id}", f"/api/images/{image_id}/media/original", f"/api/text/{text_id}"):
        assert client.get(path, headers=auth(BOB)).status_code == 404
        assert client.get(path, headers=auth(ALICE)).headers["cache-control"] == "private, no-store"
    assert client.get("/api/history", headers=auth(BOB)).json() == []
    assert client.get("/api/stats", headers=auth(BOB)).json()["images"] == 0
    assert client.get("/api/stats", headers=auth(ALICE)).json()["images"] == 1
    assert records.redis.zscore(OUTBOX, image_id) is not None


def test_rate_limit_runs_before_inference(cloud_workspace, monkeypatch):
    import app.access as access
    monkeypatch.setattr(access, "time", lambda: 1700000000)
    client, records, _, _ = cloud_workspace
    for _ in range(8):
        assert client.post("/api/text", headers=auth(ALICE), json={"text": "That was a helpful answer."}).status_code == 200
    response = client.post("/api/text", headers=auth(ALICE), json={"text": "Invalid classifier input."})
    assert response.status_code == 429
    assert response.headers["retry-after"] == "60"
    assert int(records.redis.get(f"cs:rate:global:write:{1700000000 // 60}")) == 8
    assert client.post("/api/text", headers=auth(BOB), json={"text": "That was a helpful answer."}).status_code == 200


def test_retention_hides_and_then_purges_media_and_index(cloud_workspace):
    client, records, images, clock = cloud_workspace
    image = client.post("/api/images", headers=auth(ALICE), files={"file": ("case.png", png(), "image/png")})
    job_id = image.json()["id"]
    clock[0] += 61
    assert client.get(f"/api/images/{job_id}", headers=auth(ALICE)).status_code == 404
    assert client.get("/api/history", headers=auth(ALICE)).json() == []
    handle(json.dumps({"id": job_id, "attempt": 1}).encode(), records, images,
           lambda _: pytest.fail("An expired image must not be processed"), False)
    records.purge_expired(lambda id: images.data.pop(f"{id}/original"))
    assert records.get(job_id) is None
    assert records.due() == []
    assert client.get("/api/stats", headers=auth(ALICE)).json()["images"] == 0
    assert images.data == {}


def test_misconfigured_cloud_mode_fails_closed():
    with pytest.raises(RuntimeError):
        create_app(Settings(cloud_mode=True))


def test_cloud_launcher_requires_authenticated_tls():
    settings = Settings(cloud_mode=True, redis_url="rediss://:example@redis.example.invalid:6380",
                        rabbit_url="amqps://user:example@broker.example.invalid/vhost", object_secure=True,
                        object_access_key="example", object_secret_key="example")
    validate_transports(settings)
    for url in ("redis://:example@redis.example.invalid", "rediss://redis.example.invalid",
                settings.redis_url + "?ssl_cert_reqs=none"):
        with pytest.raises(SystemExit):
            validate_transports(replace(settings, redis_url=url))
