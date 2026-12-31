# Deployment status

| Target | Status | Evidence |
| --- | --- | --- |
| Local Docker Compose | Verified | [Local smoke output](docs/evidence/local-smoke.json) |
| Real local embeddings | Verified | [Pinned MiniLM CPU run](eval/results/local-minilm.json) |
| Gemini and model-selected review | Mock SDK contract verified. Live run blocked | No project-specific live key, approved data record, or verified billing and quota |
| GitHub App | Signed fixture and mocked metadata verification passed. Real delivery blocked | No live installation key or authorized test PR |
| Inline GitHub review | Dry-run verified | Local smoke generated nine grounded inline previews |
| Hosted GitHub Actions | Configured | No hosted CI run |
| Cloud HTTPS | Blocked | No approved host, DNS, managed DB, deployment access, or verified zero-additional-spend setup |
| Terraform | Validated synthetic plan | Built-in release inventory with no cloud resources |
| Cloud object storage | Mock contract verified | No approved cloud bucket or credentials for a live run |

The running local API is [on loopback](http://127.0.0.1:18765/docs). See [cost and authorization](docs/evidence/COST_AND_AUTHORIZATION.md) for the external prerequisites.
