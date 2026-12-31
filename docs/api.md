# API

Use `Authorization: Bearer <token>` for the application routes. Health endpoints are public. Webhooks use GitHub's signature header and provisioned installation and repository IDs. Requests are limited to 128 KiB.

| Route | Request and result |
| --- | --- |
| `GET /health/live` | Returns process liveness |
| `GET /health/ready` | Checks the PostgreSQL schema and vector extension |
| `POST /v1/repositories/{id}/index` | A full `commit` returns HTTP 202 and `job_id` |
| `POST /v1/repositories/{id}/reviews` | Full `base` and `head` plus an optional `pull_request` return HTTP 202 and `job_id` |
| `GET /v1/reviews/{id}` | Returns state, attempts, timestamps, failure classification, and finalized result |
| `GET /v1/repositories/{id}/reviews` | Accepts `limit` and an optional `before` UUID from the preceding page |
| `POST /v1/repositories/{id}/search` | Accepts `commit`, `query`, `k` up to 20, and lexical, vector, or hybrid `mode` |
| `POST /v1/github/webhooks` | Accepts raw bytes and GitHub event, delivery, and signature headers. A signed supported event returns its durable job ID |
| `GET /metrics` | Requires a credential marked for metrics. Exposes low-cardinality queue, provider, and search measures |

The worker uses queued, running, retry_wait, succeeded, and failed states. Failed jobs return a safe code. Unknown or unauthorized resources return 404 while missing authentication returns 401. Invalid typed input returns 422, oversized bodies return 413, throttled requests return 429, and unavailable dependencies return 503. Exact request retries return the same job UUID. Equivalent signed deliveries for that PR and configuration resolve to the same job.

A citation identifies the repository, head commit, parser and model profile, chunk ID, path, line range, and checksum. Search and report content needs escaping if displayed outside the JSON API.
