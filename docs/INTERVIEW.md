# ContentShield AI interview preparation

## Demo walkthrough

Start at Overview, then upload the included NASA astronaut photo. Follow the job to completion, compare the original and blurred images, and download the PNG. Analyze a neutral English comment and a clearly insulting one. Reopen a result from Job history and show the OpenAPI contract. Use the [release review](RELEASE-REVIEW.md) for the measured workload and recovery evidence.

## 25 technical questions and answers

**1. How does an image move through the system?**

Nginx proxies the browser upload to FastAPI. The API validates the file, stores the original in SeaweedFS, and creates a Redis job and dispatch intent. The worker publishes the attempt to RabbitMQ, handles the delivery, writes the processed PNG, and updates Redis. React polls the job until it reaches a terminal state.

**2. What work still happens during the upload request?**

FastAPI accepts and validates the multipart body, decodes the image to verify it and read its dimensions, and writes to S3 and Redis before returning HTTP 202. Face detection and PNG encoding happen in the worker.

**3. Why is there a Redis outbox alongside RabbitMQ?**

Writing the job and its intent in one Redis transaction avoids losing a submission between creating its status record and publishing to the broker. The worker can publish the intent later when RabbitMQ is reachable.

**4. What does a publisher confirm guarantee?**

It reports the broker's handling of a specific publish. The worker waits for confirmation before removing the Redis intent, and mandatory routing surfaces a publish with no matching queue. Consumer processing uses a separate acknowledgment.

**5. Why is the original written to S3 before Redis?**

A queued job can be picked up immediately, so the source image must already exist. The trade-off is that an S3 write followed by a Redis outage can leave an unindexed original.

**6. When is a RabbitMQ delivery acknowledged?**

The worker acknowledges after the handler returns. The handler has persisted completion, scheduled a retry, recorded failure, or identified a delivery that needs no state change. A state-write error escapes the handler so the channel can close with the delivery unacknowledged.

**7. How does the app handle duplicate delivery?**

Messages identify an image and an attempt number. A Redis WATCH transaction verifies the job's state and previous attempt count before the worker claims it. Replaying a completed attempt skips the image work and leaves counters unchanged.

**8. What happens if the worker crashes before claiming a job?**

RabbitMQ requeues an unacknowledged delivery when its connection closes. If Redis still shows the job queued for that attempt, the next delivery can claim it normally.

**9. What happens if the worker crashes after claiming a job?**

On a redelivery of the claimed attempt, the worker detects the interrupted processing state. It consumes that attempt from the retry budget and schedules the next one, or marks the job failed if the budget is exhausted.

**10. How do retries work?**

Redis stores a timestamped retry intent. The first and second failures schedule delays of two and four seconds, respectively. The third failure becomes terminal. Those delays determine eligibility, and the worker's poll loop can add scheduling time.

**11. Why are outputs written to deterministic S3 keys?**

Each job UUID maps to an original key and a processed PNG key. Repeating storage work for the same job can overwrite the same output without creating extra result objects. The original and output remain separate.

**12. How are statistics kept consistent?**

The state transition and its counter changes occur in one Redis transaction. When a job completes, the transaction also increments the face count. Replayed transitions do not update these aggregates again.

**13. How does the API guard image uploads?**

It bounds the request and file size, checks that the MIME declaration matches the decoded format, allows still JPEG, PNG, and WebP, and enforces both side-length and total-pixel limits. The original decoder validation happens before queueing.

**14. How does the computer-vision pipeline work?**

The worker applies EXIF orientation and converts image pixels to grayscale. It scales the grayscale input for the Haar cascade. Detected face rectangles are expanded, and their regions are downsampled then blurred at output resolution.

**15. Does a completed job guarantee anonymity?**

No. Completion means the pipeline produced a PNG. The frontal cascade can miss profiles, occluded faces, and very small faces. Background and other identifiers can remain visible, so the result needs review.

**16. What information is saved from a text submission?**

Redis stores the analysis ID, model, timestamp, scores, threshold, flag and truncation marker. The submitted text itself is used for inference and omitted from the persisted record and validation-error response.

**17. Why use an INT8 ONNX model?**

The quantized export runs on a CPU without a heavyweight training framework. The build fetches a pinned model revision, verifies file digests, and packages it for local inference.

**18. Why apply sigmoid rather than softmax to the logits?**

Toxicity labels can overlap. Each sigmoid score describes one label independently, so an input can score highly for both toxicity and insult. These confidences need calibration before being treated as probabilities in a new domain.

**19. How do the text length rules differ from the model limit?**

The API caps trimmed text at 4,000 characters. The tokenizer caps input at 512 model tokens, including special tokens. A result reports when tokenization created overflow.

**20. How is the local app protected from another browser origin?**

The published port binds to IPv4 loopback. Nginx accepts the documented localhost hostnames, and the API rejects submitted browser origins that differ from the request origin. The demo still relies on local access and has no user accounts.

**21. What is the difference between liveness and readiness?**

Liveness indicates the API can answer. Readiness checks the loaded model, Redis, a reachable bucket, and a fresh worker heartbeat. The heartbeat is an indirect signal that the worker has been servicing the queue.

**22. What does the small load test measure?**

The script measures HTTP submission time, server job duration from creation to completion, and observed client duration through polling. It divides completed jobs by elapsed batch time and counts failed or timed-out submissions. The included result covers one fixture and one local worker.

**23. How was crash recovery verified without changing production logic?**

A disposable Compose probe takes a real delivery, calls the production job handler, and exits after the Redis claim and before acknowledgment. The test observes the requeued message, restarts the normal worker, and checks the second-attempt completion and empty broker queue.

**24. How would you support multiple workers?**

Separate outbox dispatch from processing, coordinate dispatcher claims, and use expiring processing leases and a rule for reclaiming them. Adjust the queue topology and benchmark on representative input. The included Compose service intentionally uses one dispatcher and worker.

**25. What would need to change for a shared deployment?**

Add authenticated users and per-tenant authorization for jobs and media, TLS and managed secrets, retention and deletion policies, abuse limits, and observability. Use durable infrastructure with backups and define how to recover across Redis, S3, and RabbitMQ failure boundaries.

## Resume bullets

- Built a React and FastAPI moderation dashboard with asynchronous image jobs, original/output comparison, PNG downloads, and six-label toxicity screening.
- Implemented Redis-backed dispatch and status tracking with RabbitMQ publisher confirms, manual acknowledgments, bounded retries, and duplicate-delivery protection.
- Integrated OpenCV facial blurring, S3-compatible object storage, and CPU-only INT8 Toxic-BERT inference with verified model artifacts.
- Verified the Docker Compose stack with a clean checkout, a live recovery harness, and a documented concurrent upload test.
