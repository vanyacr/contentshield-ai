# Release review

Review date 3 December 2026. The scope was a local, single-user portfolio demo.

## Engineering and security

| Finding | Release change |
| --- | --- |
| Pillow, the multipart parser, Starlette, and Pytest were on versions with reported advisories | Updated the affected packages, including the FastAPI version needed for updated Starlette. Re-ran the dependency audit and tests. |
| The original image and broker versions were older than the releases reviewed | Updated and pulled Redis 7.4.12, RabbitMQ 4.4.1, SeaweedFS 4.56, and unprivileged Nginx 1.30.8. [Redis releases](https://github.com/redis/redis/releases) · [RabbitMQ release support](https://www.rabbitmq.com/release-information) · [SeaweedFS releases](https://github.com/seaweedfs/seaweedfs/releases) · [Nginx image security policy](https://github.com/nginx/docker-nginx-unprivileged/security) |
| The loopback proxy accepted arbitrary hostnames and the API accepted browser submissions from unrelated origins | Added HTTP 421 for unsupported hosts and HTTP 403 for cross-origin submissions. Both were verified against the running stack. |
| Validation errors could return submitted values | Restricted the validation response to error location, message, and type. Added a regression test for submitted text. |
| A decoded file could be promoted to a format outside the MIME lookup | Reject unsupported decoded formats explicitly. Tested multi-frame PNG and MPO rejection. |
| Backend image roles installed unnecessary dependencies | Split API, worker, and shared requirements. The API image omits OpenCV and Pika. The worker image omits FastAPI, ONNX Runtime, and model assets. |
| The pinned model download lacked explicit content integrity checks | Added SHA-256 verification for the config, tokenizer, and ONNX file before installation. |
| Worker and broker probes timed out during a rebuild while the API still reported fresh worker activity | Reduced the worker probe to a Redis heartbeat read and adjusted probe timeouts for both services. |

`npm audit` and `pip-audit` reported no known vulnerabilities in the final npm lockfile, resolved development requirements, or exact Python packages installed in the Linux API and worker images. These checks and vendor-advisory review cover package data available on the review date. The OS packages in every container layer were outside the scan.

## Clean checkout and portability

A local Git snapshot containing only release files was cloned into a fresh x86-64 Alpine WSL 2 distribution with its own Docker Engine 28.3.3, Compose 2.36.2, project, volumes, and credentials. The documented `docker compose config --quiet` and build-and-start workflow brought up all six services. An alternate loopback port avoided competing with the demo's published port. The live smoke test verified the original image, processed PNG, real toxicity inference, and persisted history through the Nginx origin.

This verifies independence from the original dedicated distribution and its Docker state. Native macOS, ARM, Docker Desktop, and in-place migration of older volumes were outside this test.

## Test results

| Check | Result |
| --- | --- |
| Windows Python 3.13 Pytest | 13 passed |
| Linux Python 3.12 Docker test image | 13 passed |
| Frontend clean install and production build | Passed with `npm ci` and `npm run build` in Docker |
| Final live smoke test | Real face detection, original byte round-trip, processed PNG download, text flag, history, and statistics passed |
| Browser | Both comparison images loaded at 512 × 512, and submitting text showed all six score rows |

Both Pytest runs emitted one Starlette warning about its HTTP client integration. It did not fail a test.

## Concurrent upload measurement

One warm-up was excluded. The timed run submitted 24 copies of the bundled 791,555-byte, 512 × 512 PNG using six concurrent clients, a single worker, and a 100 ms polling interval. The client ran on the same x86-64 WSL environment as Docker, with eight logical CPUs and approximately 6.6 GiB of memory visible to WSL.

| Result | Observed |
| --- | ---: |
| Completed | 24 of 24 |
| Failed, timed out, or request errors | 0 of 24 (0%) |
| Successful jobs that retried | 0 |
| Batch wall time | 16.938 s |
| Throughput | 1.42 completed jobs/s |

| Latency | p50 | p95 | Max |
| --- | ---: | ---: | ---: |
| Upload request to HTTP 202 | 99.90 ms | 315.93 ms | 316.17 ms |
| Server job creation to persisted completion | 3,218.76 ms | 6,110.22 ms | 6,174.57 ms |
| Client upload start to observing completion | 3,302.34 ms | 6,287.00 ms | 6,340.97 ms |

Server job latency includes storage, dispatch, queue time, image processing, and the final state write. Client latency also includes the upload request and polling. The p95 is the nearest-rank value. This was one short local run with one image size and does not establish a production capacity or reliability limit.

## RabbitMQ fault checks

The [live queue probe](../backend/tests/queue_checks.py) ran on an idle, disposable Compose project.

| Scenario | Observed result |
| --- | --- |
| Normal delivery | Completed on attempt one. The queue reported zero ready and zero unacknowledged messages. |
| Confirmed duplicate of a completed attempt | The replay drained. The saved job and aggregate counters were identical before and after. |
| Consumer process exit after Redis claim and before acknowledgment | RabbitMQ requeued the unacknowledged message. The normal worker logged the interrupted attempt and completed the image on attempt two. |
| Missing original in S3 | Three attempts ran and the job became failed. The broker returned to zero ready and zero unacknowledged messages. |

Reproduce from the checkout root with a separate Compose project and port.

```sh
docker compose --project-name contentshield-release config --quiet
docker compose --project-name contentshield-release up -d --build --wait
python backend/tests/queue_checks.py --project contentshield-release --base-url http://127.0.0.1:18080
```

Set `APP_PORT=18080` before starting that project. The probe deliberately stops and restarts its worker.

## Release hygiene and remaining scope

- The staged release includes source, configuration, tests, fixture, README, and screenshots. Environment secrets, virtual environments, model binaries, dependency directories, build output, and caches are ignored. A redacted Gitleaks scan and staged path checks covered the release files. The original repository had no commits to review.
- The application remains loopback-only and single-user. It retains originals and results and has no built-in authorization, rate limiting, expiration, or recovery for permanent broker-volume loss. Swagger UI uses external static assets. The OpenAPI JSON and dashboard are served locally.
- The project has no selected source-code license.
