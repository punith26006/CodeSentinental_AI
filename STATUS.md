# Project status

The local CodeSentinel release runs through Docker Compose. It indexes a pinned Git commit, retrieves scoped evidence with PostgreSQL and pgvector, processes durable jobs, accepts signed GitHub fixtures, and emits grounded dry-run reviews.

| Area | Current result |
| --- | --- |
| Repository and RAG | Local commit ingestion, AST and line chunks, incremental reuse, scoped full-text, vector, and hybrid search verified |
| Review | Bounded fixed offline workflow and typed provider contract verified. Genuine MiniLM embeddings evaluated locally |
| API and worker | API authorization, queue leases, fencing, retries, duplicate jobs, signed delivery replay, and line citations verified |
| Deployment and CI | Local Compose verified. Terraform synthetic plan and deployment files available. Hosted CI and HTTPS awaiting external prerequisites |
| Evaluation | 20 labeled cases, two independent embedding modes, eight-case holdout, five review job timing samples per mode |

The change set is local on the checkout of `punith26006/CodeSentinental_AI`. The repository was empty when cloned. [Full release evidence](docs/evidence/FINAL.md) and [deployment status](DEPLOYMENT_STATUS.md) record the measured results and open gates.
