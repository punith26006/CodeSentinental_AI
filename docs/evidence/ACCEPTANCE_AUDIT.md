# Acceptance audit

Reviewed December 31, 2026 against the combined master prompt. This audit covers all 51 criteria. Verified means the available evidence exercises the criterion at its stated scope. Partial means a component passed with a remaining condition. Blocked means the next verification needs access or authorization the project lacks.

| Priority | Verified | Partial | Blocked | Deferred | Total |
| --- | ---: | ---: | ---: | ---: | ---: |
| P0 | 37 | 1 | 0 | 0 | 38 |
| P1 | 2 | 2 | 8 | 0 | 12 |
| P2 | 0 | 0 | 0 | 1 | 1 |
| Total | 39 | 3 | 8 | 1 | 51 |

## Retrieval and indexing

| ID | Priority | Result | Evidence or blocker |
| --- | --- | --- | --- |
| R01 | P0 | Verified | `test_reads_pinned_commit_with_exact_nested_citations` reads an actual Git fixture commit by full SHA. [Source](../../tests/test_indexing.py) |
| R02 | P0 | Verified | Indexing tests cover binary files, disallowed paths and entries, suspected credentials, and aggregate bounds. [Source](../../tests/test_indexing.py) |
| R03 | P0 | Verified | Tests verify AST nesting, decorators, Unicode, inclusive line spans, and fallback for malformed Python. [Source](../../tests/test_indexing.py) |
| R04 | P0 | Verified | The fixture and local MiniLM implement the same `Embedder` contract. Tests enforce vector dimensions and the model is revision-pinned. [Contract](../../app/indexing/embeddings.py) |
| R05 | P1 | Verified | The pinned safetensors checkpoint ran on local CPU. The separate evaluation records its revision, retrieval outcomes, and timings. [Evidence](../../eval/results/local-minilm.json) |
| R06 | P0 | Verified | Hosted CI applied the Alembic migration to PostgreSQL with pgvector and exercised the resulting schema. [Run](https://github.com/punith26006/CodeSentinental_AI/actions/runs/52936837469) |
| R07 | P0 | Verified | The platform tests exercise PostgreSQL lexical and vector queries, stable fusion order, and ties. [Tests](../../tests/test_platform.py) |
| R08 | P0 | Verified | Tests reject access across repository scopes, commits, and embedding profiles. Signed delivery tests verify installation scope. [Tests](../../tests/test_platform.py) |
| R09 | P0 | Verified | Local smoke returns the exact head SHA, chunk ID, checksum, path, and inclusive citation lines. [Evidence](local-smoke.json) |
| R10 | P0 | Verified | Platform integration covers changed, renamed, deleted, and unchanged files. The evaluation records reused chunks and embeddings. [Tests](../../tests/test_platform.py) |
| R11 | P0 | Verified | An injected embedding failure rolls back a partial snapshot, and concurrent publication creates one complete index before readers see it. [Tests](../../tests/test_platform.py) |
| R12 | P0 | Verified | The original dataset matches path and line labels against lexical, vector, and hybrid rankings in each embedding mode. [Evaluation](../evaluation.md) |

## Provider and grounded review

| ID | Priority | Result | Evidence or blocker |
| --- | --- | --- | --- |
| A01 | P0 | Verified | The provider contract separates the default deterministic fixture from the opt-in Gemini adapter. [Source](../../app/review/providers.py) |
| A02 | P0 | Verified | The bounded workflow validates decisions against typed tools. The policy tests exercise invalid actions and early termination. [Tests](../../tests/test_platform.py) |
| A03 | P0 | Verified | Evidence lookup, diff inspection, and defensive analysis read approved Git objects or scoped snapshots without executing repository source. [Source](../../app/review/workflow.py) |
| A04 | P0 | Verified | The offline release returns typed findings, severity, remediation, and test suggestions. [Evaluation evidence](../../eval/results/offline-fixture.json) |
| A05 | P0 | Verified | Invalid and ungrounded model suggestions are rejected. Accepted findings require the head revision, authorized evidence, and a changed line at the indicated path. [Tests](../../tests/test_platform.py) |
| A06 | P0 | Verified | The original injection case and tool policy tests exercise untrusted text, malformed arguments, and out-of-scope access. This confirms code-level enforcement in fixture mode. [Tests](../../tests/test_platform.py) |
| A07 | P0 | Verified | The SDK test covers mocked timeout and deadline handling. Queue integration covers retry and failed terminal states. [Provider tests](../../tests/test_providers.py) |
| A08 | P0 | Verified | PostgreSQL reserves usage atomically, fences stale claims, reconciles actual usage, and keeps the reservation when the outcome is unknown. [Tests](../../tests/test_platform.py) |
| A09 | P1 | Blocked | The held-out harness is ready. This workspace has no verified Gemini Free Tier project, current model quota, authorization record, or API credential. [Live readiness](LIVE_READINESS.md) |
| A10 | P1 | Blocked | A real Gemini response must select a permitted read tool and produce a validated trace. The offline route and mocked SDK output do not satisfy this criterion. [Live readiness](LIVE_READINESS.md) |

## API, jobs, and GitHub

| ID | Priority | Result | Evidence or blocker |
| --- | --- | --- | --- |
| D01 | P0 | Verified | FastAPI integration covers authenticated submission, status, authorized history and retrieval, and denial across scopes. [Tests](../../tests/test_platform.py) |
| D02 | P0 | Verified | Compose smoke signs raw fixture bytes and confirms tampered content is rejected. [Evidence](local-smoke.json) |
| D03 | P0 | Verified | Installation/repository IDs are checked, delivery IDs are durable, and repeat deliveries resolve to the existing logical job. [Tests](../../tests/test_platform.py) |
| D04 | P0 | Verified | Queue integration exercises concurrent submits and claims against PostgreSQL and checks idempotent result publication. [Tests](../../tests/test_platform.py) |
| D05 | P0 | Verified | Lease expiry and retries are exercised in the platform tests. The Docker worker restart smoke preserved the job and its result. [Evidence](local-restart-smoke.json) |
| D06 | P0 | Partial | Dry-run right-side lines and stale-head rejection passed. The release implements no ambiguous-write reconciliation because it never posts. [Tests](../../tests/test_providers.py) |
| D07 | P1 | Blocked | App registration settings are ready. No installed App ID, installation credential, HTTPS receiver, or real event delivery has been verified. [App setup](../../infra/github-app/README.md) |
| D08 | P1 | Blocked | No approved test pull request or authorization to write a real review. The App configuration requests read-only repository permissions. [App setup](../../infra/github-app/README.md) |

## Storage, security, and deployment

| ID | Priority | Result | Evidence or blocker |
| --- | --- | --- | --- |
| C01 | P0 | Verified | Local storage tests cover scoped keys, traversal, checksum verification, and denial outside the repository scope. [Tests](../../tests/test_platform.py) |
| C02 | P1 | Partial | S3-compatible storage passed a mocked contract. No authorized cloud bucket or real compatibility run was available. [Tests](../../tests/test_platform.py) |
| C03 | P0 | Verified | Local build and inspection confirmed separate read-only, non-root API and worker containers, private DB, and no bundled runtime secret files. [Evidence](FINAL.md) |
| C04 | P0 | Verified | Authorized metrics, redacted worker logs, and durable usage bounds are covered by platform tests and local smoke. [Tests](../../tests/test_platform.py) |
| C05 | P1 | Blocked | Local pgvector and schema are verified. There is no approved cloud database connection to validate with hostname and certificate verification. [Live readiness](LIVE_READINESS.md) |
| C06 | P1 | Blocked | Provider documentation identifies candidates. Account tier, available quota, selected region, and actual zero-additional-cost exposure are unverified. [Live readiness](LIVE_READINESS.md) |
| C07 | P1 | Blocked | No authorized deployed host, TLS hostname, or verified least-privilege production configuration. [Deployment status](../../DEPLOYMENT_STATUS.md) |
| S01 | P0 | Verified | The original corpus contains 20 labeled changes with a 12-case development and 8-case held-out split. [Dataset](../../eval/datasets/review_cases.json) |
| S02 | P0 | Verified | Fixture and MiniLM results record Recall@k, MRR, finding precision and recall, false positives, and citation validity. [Evaluation](../evaluation.md) |
| S03 | P0 | Verified | Both runs record retrieval and job latency, queue wait, failures, and offline usage. Actual Gemini usage belongs to A09. [Evidence](../../eval/results/local-minilm.json) |
| S04 | P0 | Verified | Fixtures and integration tests exercise secret exclusion, cross-scope access, unsafe paths, fixed-host GitHub requests, untrusted model inputs, and malformed webhooks. [Threat model](../threat-model.md) |
| S05 | P0 | Verified | Tests verify bounded ingestion and refusal of unsupported objects and invalid tool requests. Source is inspected without loading reviewed code. [Tests](../../tests/test_indexing.py) |
| S06 | P0 | Verified | The threat model records security controls, tested boundaries, and residual risks. Genuine and fixture evidence are separated. [Threat model](../threat-model.md) |
| O01 | P0 | Verified | Locked dependencies, versioned migrations, pinned service images, and Compose config/build passed. [Hosted run](https://github.com/punith26006/CodeSentinental_AI/actions/runs/52936837469) |
| O02 | P0 | Verified | The local smoke succeeded, including signed fixture replays and the 401, 403, and 422 failure cases. [Evidence](local-smoke.json) |
| O03 | P0 | Verified | The corrected workflow validates, and hosted CI ran lint, migrations, tests, evaluation, Docker build, and smoke. [Hosted run](https://github.com/punith26006/CodeSentinental_AI/actions/runs/52936837469) |
| O04 | P1 | Verified | Hosted CI completed successfully for source commit `c05f398b63e4f12394e500026e6a08323c527171`. [Hosted run](https://github.com/punith26006/CodeSentinental_AI/actions/runs/52936837469) |
| O05 | P1 | Partial | Terraform 1.13.5 validated and planned a synthetic inventory. Planning against real infrastructure requires an authorized account. No apply ran. [Evidence](FINAL.md) |
| O06 | P1 | Blocked | The HTTPS smoke mode checks the expected source revision and private metrics boundary. No approved remote deployment, running image digest, or HTTPS result exists. [Runbook](../cloud-deployment.md) |
| O07 | P0 | Verified | README, architecture and API diagrams, evidence, deployment and rollback instructions, interview notes, and résumé materials are present. [README](../../README.md) |
| O08 | P2 | Deferred | The optional dashboard follows completion of the release gates. [Project status](../../STATUS.md) |

The local release remains usable. The incomplete live criteria prevent a full release sign-off.
