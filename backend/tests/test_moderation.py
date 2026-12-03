"""Exercise the API, job transitions, image pipeline and real model inference."""

from io import BytesIO
from pathlib import Path
from uuid import uuid4

import fakeredis
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageChops

from app.api import create_app
from app.images import FaceBlur
from app.settings import MAX_UPLOAD_BYTES, Settings
from app.state import HEARTBEAT, OUTBOX, Records
from app.toxicity import ToxicityModel
from app.worker import handle, publish_due

FIXTURE = Path(__file__).parent / "fixtures" / "astronaut.png"


class MemoryImages:
    def __init__(self):
        self.data = {}
        self.client = self

    def bucket_exists(self, _bucket):
        return True

    def put(self, key, data, _content_type):
        self.data[key] = data

    def read(self, key):
        return self.data[key]

    def open(self, key):
        class ObjectResponse(BytesIO):
            def stream(self, size):
                while chunk := self.read(size):
                    yield chunk

            def release_conn(self):
                pass

        return ObjectResponse(self.read(key))


class QueueChannel:
    def __init__(self):
        self.messages = []
        self.available = True

    def basic_publish(self, **message):
        if not self.available:
            raise OSError("Broker unavailable")
        self.messages.append(message)


def predict(text):
    assert text == "That was a helpful answer."
    return {"model": "Test classifier", "threshold": 0.5, "flagged": False,
            "scores": {"toxic": 0.04}, "truncated": False}


@pytest.fixture
def workspace():
    settings = Settings()
    records = Records(settings)
    records.redis = fakeredis.FakeRedis(decode_responses=True)
    images = MemoryImages()
    with TestClient(create_app(settings, records, images, predict)) as client:
        yield client, records, images


def png(size=(64, 64)):
    output = BytesIO()
    Image.new("RGB", size, (30, 70, 120)).save(output, format="PNG")
    return output.getvalue()


def submit(client, data=None, mime="image/png"):
    return client.post("/api/images", files={"file": ("test.png", png() if data is None else data, mime)})


@pytest.mark.parametrize(("payload", "media_type", "status"), [
    (b"not an image", "image/png", 415),
    (png(), "image/jpeg", 415),
    (png(), "text/plain", 415),
    (png((16, 64)), "image/png", 422),
    (png((4097, 32)), "image/png", 422),
    (png((4096, 3000)), "image/png", 422),
], ids=["corrupt", "mime-mismatch", "unsupported", "too-small", "too-wide", "too-many-pixels"])
def test_upload_validation(workspace, payload, media_type, status):
    client, records, images = workspace
    assert submit(client, payload, media_type).status_code == status
    assert not images.data
    assert records.statistics()["images"] == 0


def test_upload_size_and_body_limit(workspace):
    client, _, _ = workspace
    assert submit(client, b"x" * (MAX_UPLOAD_BYTES + 1)).status_code == 413
    assert client.post("/api/text", content=b"x" * (32 * 1024 + 1)).status_code == 413


def test_multiframe_images_are_rejected(workspace):
    client, _, _ = workspace
    image = Image.new("RGB", (64, 64), "red")
    other = Image.new("RGB", (64, 64), "blue")
    for image_format, mime in (("PNG", "image/png"), ("MPO", "image/jpeg")):
        output = BytesIO()
        image.save(output, format=image_format, save_all=True, append_images=[other])
        assert submit(client, output.getvalue(), mime).status_code == 415


def test_cross_origin_submissions_and_validation_privacy(workspace):
    client, records, _ = workspace
    forbidden = client.post(
        "/api/text", json={"text": "Untrusted submission"}, headers={"Origin": "https://example.invalid"},
    )
    assert forbidden.status_code == 403
    assert records.statistics()["texts"] == 0
    text = "Private invalid input. " * 200
    invalid = client.post("/api/text", json={"text": text})
    assert invalid.status_code == 422
    assert "Private invalid input" not in invalid.text
    assert set(invalid.json()["detail"][0]) == {"loc", "msg", "type"}
    same_origin = client.post(
        "/api/text", json={"text": "That was a helpful answer."}, headers={"Origin": "http://testserver"},
    )
    assert same_origin.status_code == 200


def test_job_lifecycle_download_and_duplicate(workspace):
    client, records, images = workspace
    original = FIXTURE.read_bytes()
    submission = submit(client, original)
    assert submission.status_code == 202
    job = submission.json()
    assert job["status"] == "queued"
    path = "/api/images/" + job["id"]
    assert client.get(path + "/media/processed").status_code == 409
    assert client.get(path + "/media/original").content == original
    channel = QueueChannel()
    channel.available = False
    with pytest.raises(OSError):
        publish_due(channel, "images", records)
    assert records.due() == [job["id"]]

    channel.available = True
    publish_due(channel, "images", records)
    message = channel.messages[0]
    assert message["properties"].delivery_mode == 2
    assert message["mandatory"]
    assert not records.due()
    detector = FaceBlur()
    handle(message["body"], records, images, detector, redelivered=False)
    handle(message["body"], records, images, detector, redelivered=True)
    result = client.get(path).json()
    assert result["status"] == "completed"
    assert result["attempts"] == 1
    assert result["faces"] >= 1
    download = client.get(path + "/media/processed?download=true")
    assert download.status_code == 200
    assert download.headers["content-type"] == "image/png"
    assert download.headers["content-disposition"].startswith("attachment;")
    with Image.open(BytesIO(original)) as before, Image.open(BytesIO(download.content)) as after:
        assert before.size == after.size
        assert ImageChops.difference(before.convert("RGB"), after.convert("RGB")).getbbox()
    assert client.get("/api/stats").json() == {
        "images": 1, "queued": 0, "processing": 0, "completed": 1, "failed": 0,
        "faces": result["faces"], "texts": 0, "flagged": 0,
    }
    assert client.get("/api/history").json()[0]["id"] == job["id"]


def test_bounded_retries_and_interrupted_delivery(workspace):
    client, records, images = workspace
    job_id = submit(client).json()["id"]
    channel = QueueChannel()

    def unavailable(_data):
        raise OSError("Transient storage failure")

    publish_due(channel, "images", records)
    first = channel.messages[-1]["body"]
    assert records.transition(job_id, "queued", 1, "processing")
    handle(first, records, images, unavailable, redelivered=True)
    assert records.get(job_id)["status"] == "queued"
    assert records.due() == []
    for attempt in (2, 3):
        records.redis.zadd(OUTBOX, {job_id: 0})
        publish_due(channel, "images", records)
        handle(channel.messages[-1]["body"], records, images, unavailable, redelivered=False)
        assert records.get(job_id)["attempts"] == attempt
    result = client.get("/api/images/" + job_id).json()
    assert result["status"] == "failed"
    assert result["error"]
    assert client.get("/api/stats").json()["failed"] == 1
    assert records.due() == []


def test_text_results_history_and_health(workspace):
    client, records, _ = workspace
    assert client.post("/api/text", json={"text": "  "}).status_code == 422
    assert client.post("/api/text", json={"text": "a" * 4001}).status_code == 422
    response = client.post("/api/text", json={"text": " That was a helpful answer. "})
    assert response.status_code == 200
    result = response.json()
    assert result["scores"] == {"toxic": 0.04}
    assert client.get("/api/text/" + result["id"]).json() == result
    assert client.get("/api/images/" + result["id"]).status_code == 404
    assert client.get("/api/text/" + str(uuid4())).status_code == 404
    assert client.get("/api/history?limit=1&offset=1").json() == []
    assert client.get("/api/history").json() == [result]
    assert "helpful" not in records.redis.get("cs:record:" + result["id"])
    assert client.get("/api/health/live").json()["status"] == "ok"
    assert client.get("/api/health/ready").status_code == 503
    records.redis.set(HEARTBEAT, "ok")
    assert client.get("/api/health/ready").status_code == 200


def test_actual_pretrained_model():
    directory = Settings().model_dir
    if not (directory / "model_int8.onnx").exists():
        pytest.skip("Download model assets with fetch_model.py to run real inference.")
    model = ToxicityModel(directory)
    benign = model("Thank you for the constructive feedback.")
    insulting = model("You are a useless idiot and nobody likes you.")
    assert len(benign["scores"]) == 6
    assert all(0 <= score <= 1 for score in insulting["scores"].values())
    assert insulting["scores"]["toxic"] > benign["scores"]["toxic"]
    assert not benign["flagged"]
    assert insulting["flagged"]
    assert model("word " * 700)["truncated"]
