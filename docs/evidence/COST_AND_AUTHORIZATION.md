# Cost and authorization

Local scope covered the named GitHub repository, its local checkout, public dependency and model downloads, fixture tests, and a loopback Docker deployment. The external model, a cloud database, production compute, GitHub posting, and infrastructure changes were outside the verified local run.

| Gate | Evidence |
| --- | --- |
| Existing deployment account and host | No project-owned host, account, region, domain, or deployment credentials were supplied |
| Database and storage | Local PostgreSQL plus pgvector and a local private volume. No managed DB, cloud bucket, or backup account was connected |
| Model access | Public pinned MiniLM weights for local CPU inference. No approved Gemini billing configuration, free quota, or live key was provided for this project |
| GitHub App | Signed original events exercised locally. No registered installation credentials and no authorized live test PR were configured |
| Cost estimate and billed usage | No cloud plan could be priced from a verified account inventory. No account usage or billed amount was observed |
| Runtime cost controls | Provider use disabled in the local Compose stack. Enabled native operation requires an opt-in repository, configuration, and a PostgreSQL usage allowance |

An approved deployment requires evidence of plan, expiry, remaining credits/quota, compute, storage, data transfer, public IP/DNS, backup and log costs, provider token limits, and billing behavior. Confirm exact account controls against current provider terms before connecting resources. [Gemini billing documentation](https://ai.google.dev/gemini-api/docs/billing)
