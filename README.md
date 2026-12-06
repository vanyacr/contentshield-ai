# ContentShield AI

A local-first moderation workspace with a responsive React dashboard, a FastAPI backend, and an asynchronous RabbitMQ worker. Blur detected faces in images or screen English text against six toxicity categories with an INT8 ONNX model.

[Live demo](https://contentshield-ai.vercel.app) · [Get started](#run-from-a-clean-checkout) · [Architecture](#architecture) · [Deploy](docs/DEPLOYMENT.md) · [API reference](docs/API.md) · [Release review](docs/RELEASE-REVIEW.md)

## Features

- Preview a JPEG, PNG, or WebP before uploading. Follow the worker's status, inspect the detected face count, compare the original and blurred output with a keyboard-accessible slider, and download the processed PNG.
- See model scores for toxicity, severe toxicity, obscenity, threats, insults, and identity hate.
- Search and filter each page of Job history, preview results, and reopen the full detail. Overview shows recent activity, pipeline counts, and service readiness.
- Use the landing page and dashboard in light or dark mode on desktop and mobile. The browser-only demo replays labeled samples and runs without infrastructure.
- Run all six services locally with Docker Compose V2, or build an invite-only cloud workspace with isolated job history and expiring private media.

## Demo screenshots

The [public Vercel demo](https://contentshield-ai.vercel.app) uses predefined examples and simulated processing. Run Docker Compose to moderate your own images and text.

![ContentShield AI landing page with interactive sample](docs/screenshots/v2-landing.jpg)

![Dashboard overview with sample moderation statistics](docs/screenshots/v2-overview.jpg)

![Image comparison with the original and blurred NASA photo](docs/screenshots/v2-image.jpg)

[Mobile overview screenshot](docs/screenshots/v2-mobile.jpg)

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
    Local["React via local Nginx"] -->|Loopback| API["FastAPI"]
    Demo["Vercel portfolio demo"] --> Samples["Browser-only samples"]
    Cloud["Optional cloud-mode frontend"] -->|HTTPS and invite key| Gate["CORS, access checks and rate limits"]
    Gate --> API
    API -->|Original write and authorized media reads| S3["Private S3-compatible bucket"]
    API -->|Job, counters, and dispatch intent| Redis["Redis with AOF"]
    API -->|Text inference| NLP["Toxic-BERT INT8 via ONNX Runtime"]
    Worker["Python worker"] -->|Read outbox and persist state| Redis
    Worker -->|Persistent publish with confirms| MQ["RabbitMQ durable queue"]
    MQ -->|Delivery with manual acknowledgment| Worker
    Worker -->|Read original and write PNG| S3
    Worker -->|Remove expired cloud media| S3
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
| Separate the public demo from real moderation | The demo ships fixed samples. The hosted workspace requires an invite key, scopes records and counters by owner, limits requests, and expires records and media. |

## Deployment

The [deployment guide](docs/DEPLOYMENT.md) covers Vercel demo builds and the optional invite-only API and worker on Render or Railway, including model capacity, managed dependencies, retention, and hosting costs. Keep local Compose bound to loopback.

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

The local v2 regression run completed **12 of 12 uploads** with four concurrent clients at **1.85 jobs/s**, with **2.93 s p95 server job latency** and **3.16 s p95 client-observed latency**. This was a single-worker Compose test using repeated 791,555-byte fixtures. The [release review](docs/RELEASE-REVIEW.md) records the earlier release benchmark and recovery methodology. Use a separate idle Compose project for `queue_checks.py`, which stops and restarts that project's worker. The frontend supports an independent `npm ci` and `npm run build` from `frontend/`.

## Known limitations

- **Local workspace.** Only Nginx publishes a port, bound to IPv4 loopback. Anyone with access to the same local origin can read the workspace. Use the cloud launcher for a shared deployment.
- **Public demo and cloud.** The browser demo accepts the included image and text examples. Cloud mode requires managed services, invite keys, and staging validation. History filters apply to the current page, and the activity chart counts up to the most recent 100 records.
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
