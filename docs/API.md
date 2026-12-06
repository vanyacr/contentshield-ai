# API reference

The local origin is `http://127.0.0.1:8080`. FastAPI exposes Swagger UI at `/api/docs` and the OpenAPI document at `/api/openapi.json`.

## Hosted access

The cloud launcher requires `Authorization: Bearer <invitation-key>` on API requests except public liveness. The hosted workspace hides documentation endpoints and gates readiness. CORS allows exact configured HTTPS frontend origins. Jobs, history, statistics, and media are scoped to the invitation's owner. Expired or other owners' records return 404, and app responses to authorized requests use `Cache-Control: private, no-store`.

The cloud API returns 401 for missing or invalid invites and 429 when rate limits are exceeded. Each invitation owner can make 180 authenticated requests and eight submissions per fixed minute, with a shared maximum of 32 submissions. If the rate store is unavailable or both text inference slots are busy, the API returns 503. See the [deployment guide](DEPLOYMENT.md) for retention, TLS, and provider settings.

| Method | Path | Result |
| --- | --- | --- |
| POST | `/api/images` | Accepts a multipart `file`, stores the original and returns a queued job with HTTP 202 |
| GET | `/api/images/{id}` | Returns one image job and its current processing state |
| GET | `/api/images/{id}/media/original` | Streams the original with its validated media type |
| GET | `/api/images/{id}/media/processed` | Streams a completed PNG. Add `?download=true` for an attachment |
| POST | `/api/text` | Accepts JSON with a `text` string and returns a saved toxicity result |
| GET | `/api/text/{id}` | Retrieves a saved toxicity result by ID |
| GET | `/api/history?limit=20&offset=0` | Lists image and text records newest first. Limit accepts 1–100 |
| GET | `/api/stats` | Returns aggregate moderation counters |
| GET | `/api/health/live` | Reports that the API is serving requests |
| GET | `/api/health/ready` | Checks the model, Redis, the storage bucket and a fresh worker heartbeat. Returns 503 when degraded |

## Image workflow

```sh
curl -F 'file=@backend/tests/fixtures/astronaut.png;type=image/png' http://127.0.0.1:8080/api/images
curl http://127.0.0.1:8080/api/images/JOB_ID
curl -OJ 'http://127.0.0.1:8080/api/images/JOB_ID/media/processed?download=true'
```

On Windows PowerShell, use `curl.exe` and double quotes for these arguments. Substitute the returned UUID for `JOB_ID`.

Image records contain `id`, `kind` (image), `name`, `status`, `created_at`, `updated_at`, `width`, `height`, `attempts`, `faces`, and `error`. `faces` is null until completion, and zero is valid. `error` contains a user-facing reason for failed jobs. Timestamps use UTC ISO 8601.

Uploads accept still JPEG, PNG and WebP, up to 10 MiB. Both dimensions must be between 32 and 4096 pixels, with at most 12 million pixels total. MIME mismatch or corrupt content returns 415, dimensions outside limits return 422, and oversized requests return 413. Processed media returns 409 until the job is complete.

## Text workflow

Send `Content-Type: application/json` with a body such as `{"text":"Thank you for the feedback."}`. The API accepts up to 4,000 characters after trimming whitespace. Invalid inputs return 422.

Text results include `id`, `kind` (text), `name`, `created_at`, `model`, `threshold`, `flagged`, `truncated`, and `scores`. The six score keys are `toxic`, `severe_toxic`, `obscene`, `threat`, `insult` and `identity_hate`. Each score is between 0 and 1. The review rule checks whether any score meets the reported threshold.

## Status and errors

The image state flow is `queued → processing → completed`. A retriable failure returns to `queued`. Three failed attempts produce `failed`. Statistics expose `images`, `queued`, `processing`, `completed`, `failed`, `faces`, `texts` and `flagged`. The image status counters are mutually exclusive and sum to `images`.

Unknown IDs return 404. Backing-service and inference failures can return 503. Application errors return a JSON `detail` string. Validation errors return a structured `detail` array with `loc`, `msg`, and `type` fields. Submitted values are omitted from those errors. Hostnames other than `localhost` and `127.0.0.1` are rejected at Nginx with HTTP 421. A POST with a mismatched browser `Origin` receives HTTP 403. A request rejected by Nginx may return HTML with the matching HTTP status.
