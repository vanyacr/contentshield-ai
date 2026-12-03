# ContentShield AI

A local-first moderation workspace built with React, FastAPI, RabbitMQ, Redis, and S3-compatible storage. Submit an image for asynchronous face blurring, or score English text against six toxicity labels using an INT8 ONNX model.

[Get started](#run-from-a-clean-checkout) · [Architecture](#architecture) · [API reference](docs/API.md) · [Release review](docs/RELEASE-REVIEW.md)

## Features

- Upload a still JPEG, PNG, or WebP, track the job, compare the original and blurred output, and download the processed PNG.
- See model scores for toxicity, severe toxicity, obscenity, threats, insults, and identity hate.
- Reopen image and text results from Job history. Overview shows completed, processing, queued, and failed image jobs.
- Run the same six services on a stock Docker Engine with Compose V2.

## Demo screenshots

These captures show the moderation workflows in the initial demo.

![Earlier dashboard overview with moderation statistics](docs/screenshots/overview.jpg)

**Image comparison with the NASA astronaut test fixture**

![The original and face-blurred photo side by side with the PNG download control](docs/screenshots/comparison.jpg)

## Run from a clean checkout

1. Start Docker Desktop or Docker Engine with Compose V2. The first build requires network access to container registries, PyPI, npm, and Hugging Face. The pinned model download is about 110 MB.

   ```sh
   git clone https://github.com/vanyacr/contentshield-ai.git
   cd contentshield-ai
   ```
2. Create a local environment file. Use one of these commands from the checkout root.

   ```sh
   cp .env.example .env
   ```

   ```powershell
   Copy-Item .env.example .env
   ```

3. Set unique, randomly generated alphanumeric values for `RABBITMQ_PASSWORD`, `S3_ACCESS_KEY`, and `S3_SECRET_KEY` in `.env`. Keep `RABBITMQ_USER` set to the provided local username or choose your own. The file is Git-ignored.
4. Validate the configuration and bring the services up.

   ```sh
   docker compose config --quiet
   docker compose up -d --build --wait --wait-timeout 180
   docker compose ps
   ```

5. Open the [dashboard](http://127.0.0.1:8080) or [Swagger UI](http://127.0.0.1:8080/api/docs). If port 8080 is occupied, set `APP_PORT` and substitute that port in the URLs and test commands.

Run `docker compose logs --tail 100 api worker` for diagnostic messages. Stop the project with `docker compose down`. Named volumes preserve the queue, history, and images. Evaluate upgrades in a fresh project first, for example with `docker compose -p contentshield-release up -d --build --wait` and an alternate `APP_PORT`. The reviewed RabbitMQ and SeaweedFS versions changed from the MVP. Existing volumes need a supported migration path.

## Architecture

```mermaid
flowchart LR
    UI["React dashboard"] -->|Same-origin HTTP| Proxy["Nginx"]
    Proxy --> API["FastAPI"]
    API -->|Original write and media reads| S3["SeaweedFS private S3 bucket"]
    API -->|Job, counters, and dispatch intent| Redis["Redis with AOF"]
    API -->|Text inference| NLP["Toxic-BERT INT8 via ONNX Runtime"]
    Worker["Python worker"] -->|Read outbox and persist state| Redis
    Worker -->|Persistent publish with confirms| MQ["RabbitMQ durable queue"]
    MQ -->|Delivery with manual acknowledgment| Worker
    Worker -->|Read original and write PNG| S3
    Worker -->|Frontal detection and blur| CV["OpenCV"]
```

## Design decisions

| Decision | Implementation and trade-off |
| --- | --- |
| Accept images asynchronously | FastAPI validates and stores the original before returning HTTP 202. The worker does OpenCV detection and PNG encoding separately. |
| Use a Redis outbox | One transaction writes the job, history index, initial counters, and dispatch intent. The worker removes the intent after a RabbitMQ publisher confirm. |
| Use at-least-once delivery | Each message carries a job UUID and attempt number. Redis checks the current state before work begins and commits state and counters together. Replaying a completed attempt leaves the result and counters unchanged. |
| Bound worker retries | Failed attempts become eligible for redispatch after two and four seconds. The third failure is terminal. Redelivery after an interrupted claim consumes that attempt. |
| Keep binaries in private S3 storage | The API proxies media reads. Original and generated PNG use separate, deterministic keys. |
| Run text inference locally | The build verifies the SHA-256 digests of a pinned model revision. Independent sigmoid scores allow labels to overlap. Any score at or above 0.50 flags the input. Only the scores and metadata are saved. |

## API endpoints

| Method and path | Purpose |
| --- | --- |
| `POST /api/images` | Submit multipart field `file` and receive an image job |
| `GET /api/images/{id}` | Read status, dimensions, attempts, and face count |
| `GET /api/images/{id}/media/{variant}` | Stream `original` or `processed`. Add `?download=true` to download the PNG |
| `POST /api/text` | Score JSON field `text` and save the result |
| `GET /api/text/{id}` | Read a saved text result |
| `GET /api/history` and `GET /api/stats` | List recent records and read counters |
| `GET /api/health/live` and `GET /api/health/ready` | Check service liveness and readiness |

See the [API reference](docs/API.md) for payloads, limits, and error responses. The machine-readable schema is available at `/api/openapi.json`.

## Tests and measurements

With the project running, use Python 3.12 or newer to exercise the live stack.

```sh
python backend/tests/smoke.py --base-url http://127.0.0.1:8080
python backend/tests/benchmark.py --base-url http://127.0.0.1:8080 --jobs 24 --concurrency 6
```

Both commands create sample records. Run the automated test suite in Docker with the packaged model.

```sh
docker build --target test -t contentshield-tests backend
docker run --rm -e MODEL_DIR=/opt/toxicity-model contentshield-tests
```

For native testing, create a Python virtual environment, then run these commands from `backend/`. The real-model test skips if model assets are missing.

```sh
python -m pip install -r requirements-dev.txt
python fetch_model.py models
python -m pytest -q
```

The reviewed local run completed **24 of 24 uploads** with six concurrent clients at **1.42 jobs/s**, with **6.11 s p95 server job latency**. The [release review](docs/RELEASE-REVIEW.md) records the environment, workload, and recovery results. Use a separate idle Compose project for `queue_checks.py`, which stops and restarts that project's worker. The frontend supports an independent `npm ci` and `npm run build` from `frontend/`.

## Known limitations

- **Local demo.** Only Nginx publishes a port, bound to IPv4 loopback. The app rejects unexpected hostnames and cross-origin submissions. Anyone with access to the same local origin can read the workspace. A shared deployment requires authentication, per-tenant authorization, TLS, rate limits, and operational monitoring.
- **Face blurring.** The frontal cascade can miss small, occluded, or non-frontal faces. Review the output before relying on it for anonymity. A completed image with zero detections is valid.
- **Text screening.** The model is English-focused, limits inference to 512 model tokens, and may miss context or reflect training-data biases. The threshold is a review rule.
- **Storage and queue.** Originals and results persist in local volumes without automatic expiry. An object can become unindexed if Redis fails after the S3 write. This deployment uses a single dispatcher/worker, Redis AOF with one-second fsync, and a single broker. Permanent broker-volume loss after a confirmed publish can require reconciliation.

## Project notes

- [25 interview questions and resume bullets](docs/INTERVIEW.md)
- [Release review and benchmark methodology](docs/RELEASE-REVIEW.md)
- [Original Toxic-BERT model](https://huggingface.co/unitary/toxic-bert)
- [Pinned INT8 export](https://huggingface.co/Xenova/toxic-bert/tree/65cbc2607cb7fad64f98d1e8a5a3d1f8577895fd/onnx)
- [NASA photograph of Eileen Collins, included by scikit-image](https://github.com/scikit-image/scikit-image/blob/v0.25.2/skimage/data/astronaut.png)
- [Architectural inspiration](https://github.com/shivukc-04/Cloud_based_content_moderation)
