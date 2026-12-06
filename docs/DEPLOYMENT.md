# Deployment guide

## Public portfolio demo on Vercel

Import the GitHub repository into a personal Vercel Hobby project. Set **Root Directory** to `frontend` and leave the framework preset as Vite. Set `VITE_APP_MODE=demo` for the environments you intend to share. The Vercel build also defaults to demo when there is no API URL. Enable public access for the intended demo deployment. [Vite on Vercel](https://vercel.com/docs/frameworks/frontend/vite) · [Vercel pricing](https://vercel.com/pricing)

The demo works entirely in the browser. It includes a real before/after sample generated offline with the project's OpenCV worker and predefined toxicity scores. Sample job transitions are simulated, custom image uploads are disabled, and the health indicator reads “Sample data.” Hash routes begin at `/#/overview` and work with static hosting.

A local demo build can be tested before deploying.

```powershell
cd frontend
npm ci
$env:VITE_APP_MODE = 'demo'
npm run build
npm run preview
```

Under Bash, replace the assignment with `export VITE_APP_MODE=demo`. For direct Vercel CLI deployment, authenticate with `npx vercel login` and deploy from `frontend` using `npx vercel --prod` after confirming the linked personal Hobby project and its settings.

## Optional invite-only backend

Use one FastAPI web service and one persistent worker. Public traffic reaches only the API's HTTPS endpoint. The worker connects outward to the broker and storage. Keep the worker at one replica because it owns both outbox publishing and retention cleanup.

Build the existing Docker targets and push the resulting images to a registry you control. Pin the registry images by digest when configuring services. Use the existing image build rather than downloading model assets on each API startup.

```sh
docker build --target api -t REGISTRY/contentshield-api:VERSION backend
docker build --target worker -t REGISTRY/contentshield-worker:VERSION backend
docker push REGISTRY/contentshield-api:VERSION
docker push REGISTRY/contentshield-worker:VERSION
```

On Railway, create two image-backed services. On Render, create an image-backed web service and a background worker. Set their start commands to `python -m app.cloud api` and `python -m app.cloud worker` respectively. The launch command enforces cloud access mode, TLS endpoints, and storage credentials. Configure the provider health check to use `/api/health/live`, which checks process reachability without disclosing dependencies. Query `/api/health/ready` with an invitation key to check backend readiness. Leave the worker without a public hostname. [Render image deployment](https://render.com/docs/deploying-an-image) · [Railway Docker images](https://docs.railway.com/guides/services)

| Setting | Where | Purpose |
| --- | --- | --- |
| `CS_CLOUD_MODE=1` | API and worker | Enables access isolation and retention cleanup |
| `CS_WEB_ORIGINS` | API | Comma-separated exact HTTPS frontend origins. Set production and any specifically authorized preview origins. |
| `CS_INVITE_HASHES` | API secret store | JSON map of SHA-256 digests to owner IDs. Give each invitee a distinct owner. |
| `CS_RETENTION_SECONDS=86400` | API and worker | Time from submission to expiry. Use the same value on both services. |
| `REDIS_URL` | API and worker | Authenticated `rediss://` URL. The server must support transactions, WATCH, sorted sets, and expiry options. |
| `RABBITMQ_URL` | API and worker | `amqps://` URI with the managed broker's vhost and credential |
| `S3_ENDPOINT`, `S3_BUCKET`, `S3_REGION` | API and worker | S3 endpoint hostname, private bucket, and provider region, such as `auto` on R2 |
| `S3_ACCESS_KEY`, `S3_SECRET_KEY`, `S3_SECURE=true` | API and worker | Bucket-scoped credentials, stored only in the hosting secret store |
| `MODEL_DIR=/opt/toxicity-model` | API | Existing location in the API image |
| `PORT` | API | Hosting provider's assigned web port |
| `VITE_APP_MODE=cloud`, `VITE_API_BASE_URL` | Separate Vercel environment | Hosted workspace mode and public HTTPS API origin. Both are public browser configuration. |

Generate a different high-entropy invitation for each owner. Run this in a private terminal and deliver the plain key only to its intended recipient. Store only the digest in the API configuration. Rotating the key for the same owner keeps that owner's history accessible.

```sh
python -c "import hashlib,secrets; k=secrets.token_urlsafe(32); print('Invitation key:',k); print('SHA-256 digest:',hashlib.sha256(k.encode()).hexdigest())"
```

Keep the original demo URL in sample mode. Share a cloud-mode frontend only with invited users. The browser holds its invitation key in memory until the workspace is locked or reloaded, and media is fetched with authorization before it is rendered. Use separate infrastructure from local Compose, a private bucket with no public listing or reads, and bucket credentials with only the operations the service needs.

### Capacity and cost

- The API packages an approximately 110 MB quantized ONNX artifact. That is a file size. Start capacity testing around 1 GiB RAM for the API and validate cold start and peak RSS with maximum-size inputs and concurrent inference. Size the separate OpenCV worker with representative full-size images. These are starting allocations, not measured production requirements.
- Render's free offering covers web services and some datastores, with sleep and resource limits. It does not include persistent background workers. Railway lists a Free plan with a 0.5 GB per-service memory ceiling and usage constraints, and Hobby has a $5 minimum, with additional usage billed. Confirm worker persistence, networking, current metering and region before provisioning. [Render Free](https://render.com/docs/free) · [Render pricing](https://render.com/pricing) · [Railway pricing](https://railway.com/pricing)
- CloudAMQP lists a shared free RabbitMQ plan suitable for development. Upstash lists a free Redis command quota. A continuously polling outbox can burn that quota even without uploads, so measure idle command use or choose a fixed-capacity Redis-compatible service. Verify the hosted provider's transaction behavior as part of staging. Private S3-compatible storage such as R2 has usage-based billing beyond included amounts. [CloudAMQP plans](https://www.cloudamqp.com/plans/) · [Upstash Redis pricing](https://upstash.com/pricing/redis) · [R2 pricing](https://developers.cloudflare.com/r2/pricing/)

### Before opening live access

- Use provider ingress request limits and budgets alongside the application's per-owner and global write limits, inference slots, body caps, and single worker. Budget for outbound traffic and quota exhaustion.
- Configure object lifecycle expiry as a backstop for interrupted writes and prolonged worker outages. Stay at or above the application's retention window and account for the storage provider's expiry granularity. The worker removes up to 16 expired records and their media every 15 seconds while idle, with capacity above the 32 submissions per minute write cap. API reads deny expired records even while cleanup is delayed. Configure backing-service backup retention separately.
- Verify for two distinct invitation keys that records, stats and images stay isolated. Exercise expiry, sample-vs-live configuration and CORS against the real hosted services before putting the cloud URL in a public README.
- Keep the public demo active independently of the cloud workspace. Give guests access to the sample demo by default.
