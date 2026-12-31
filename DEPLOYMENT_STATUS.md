# Deployment status

| Target | Status | Evidence |
| --- | --- | --- |
| Local Docker Compose | Verified | [Local smoke output](docs/evidence/local-smoke.json) |
| Real local embeddings | Verified | [Pinned MiniLM CPU run](eval/results/local-minilm.json) |
| Gemini and model-selected review | Mock SDK contract verified. Live run blocked | Held-out runner ready. No project-specific live key, approved data record, or verified billing and quota |
| GitHub App | Signed fixture and mocked metadata verification passed. Real delivery blocked | [Scoped settings ready](infra/github-app/README.md). No verified installation key or authorized test PR |
| Inline GitHub review | Dry-run verified | Local smoke generated nine grounded inline previews |
| Hosted GitHub Actions | Verified | [Passing hosted workflow on the published commit](https://github.com/punith26006/CodeSentinental_AI/actions/runs/52936837469) |
| Cloud HTTPS | Blocked | No approved host, DNS, managed DB, deployment access, or verified zero-additional-spend setup |
| Terraform | Validated synthetic plan | Built-in release inventory with no cloud resources |
| Cloud object storage | Mock contract verified | No approved cloud bucket or credentials for a live run |

The running local API is [on loopback](http://127.0.0.1:18765/docs). See [live readiness](docs/evidence/LIVE_READINESS.md) for the infrastructure selection and missing account evidence. The [acceptance audit](docs/evidence/ACCEPTANCE_AUDIT.md) records the status of all 51 criteria.
