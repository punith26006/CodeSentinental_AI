# Project status

The local CodeSentinel release runs through Docker Compose. It indexes a pinned Git commit, retrieves scoped evidence with PostgreSQL and pgvector, processes durable jobs, accepts signed GitHub fixtures, and emits grounded dry-run reviews.

| Area | Current result |
| --- | --- |
| Repository and RAG | Local commit ingestion, AST and line chunks, incremental reuse, scoped full-text, vector, and hybrid search verified |
| Review | Bounded fixed offline workflow and typed provider contract verified. Genuine MiniLM embeddings evaluated locally |
| API and worker | API authorization, queue leases, fencing, retries, duplicate jobs, signed delivery replay, and line citations verified |
| Deployment and CI | Local Compose and hosted CI verified. Terraform synthetic plan and an HTTPS smoke command are ready. Cloud and real GitHub delivery await approved infrastructure and credentials |
| Evaluation | 20 labeled cases, two independent embedding modes, eight-case holdout, five review job timing samples per mode |

Source is published on the `main` branch of `punith26006/CodeSentinental_AI`. The [51-criterion audit](docs/evidence/ACCEPTANCE_AUDIT.md), [release evidence](docs/evidence/FINAL.md), and [deployment status](DEPLOYMENT_STATUS.md) record the measured results and open gates.
