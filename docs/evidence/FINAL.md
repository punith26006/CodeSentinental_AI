# CodeSentinel AI release evidence

| Field | Result |
| --- | --- |
| Date | December 31, 2026, IST |
| Repository | `punith26006/CodeSentinental_AI` on local `main` |
| Verified source | Initial working tree before the first project commit. Fixture commits are recorded separately |
| Tested local image | `codesentinel-ai@sha256:0da0595c97c6685606498c1fa7bde889943f10c2fb263655c75b4618ef433f37` |
| Local demo | Verified on loopback with separate API and worker processes |
| Full brief release | NO-GO for external release gates. The local preview is usable |
| Embedding model | Genuine MiniLM CPU inference verified at the pinned safetensors revision |
| Gemini and model-selected tools | Live run not performed. SDK request, timeout, and tool contract exercised with mocks |
| GitHub App | Live event not performed. Signed replay and scoped metadata checks exercised with fixtures and mocks |
| Inline posting | Dry-run verified |
| Cloud | Blocked. No public HTTPS URL was observed |
| Billing | No live-provider requests or external account usage observed. Actual billed usage unavailable |
| Hosted CI | Passed on the published CI fix. [Run for c05f398](https://github.com/punith26006/CodeSentinental_AI/actions/runs/52936837469) |

## Verified runs

| Command or check | Observed result |
| --- | --- |
| Ruff lint and format checks | Passed |
| `python -B -m pytest -q` | 16 passed and 9 subtests passed with PostgreSQL integration and optional adapter dependencies |
| Follow-up local test suite | 21 passed and 9 subtests passed, including the original-fixture Gemini harness with a mocked provider and production smoke origin checks |
| `python -B -m alembic upgrade head` | Schema revision `0001_initial` on PostgreSQL 17.8 and pgvector 0.8.1 |
| Upgrade, downgrade, and re-upgrade | Passed in a separate empty disposable database. Final revision `0001_initial` |
| Docker Compose config, build, and `up --wait` | Passed. API and worker share the same image, run as UID 10001, and have read-only roots. Only API is published on 127.0.0.1:18765 |
| `python -B -m scripts.smoke` | Real fixture commits, retrieved citations, nine grounded inline previews, duplicate job, valid replay, and rejected 401, 403, and 422 requests. [Raw smoke](local-smoke.json) |
| Worker restart then smoke | Same durable job returned after restart. [Raw restart smoke](local-restart-smoke.json) |
| Terraform 1.13.5 format, validate, and plan | Validated network-isolated synthetic inventory. One local `terraform_data` record and zero infrastructure resources |
| Production Compose and Caddy validation | Passed with synthetic production inputs and an offline Caddy validation container |
| pip-audit 2.9.0 | 44 locked runtime Python distributions checked. No known advisories reported in that run. Optional MiniLM and image OS packages were excluded from this audit. [Audit JSON](dependency-audit.json) |

The environment was Windows 11 with Python 3.13.15, Git for Windows 2.49.0, and Docker Desktop 29.9.1. The first native fixture run under the shell sandbox could not initialize Windows Temp Git repositories. The verified runs had access to the disposable fixture directories. The first MiniLM revision lacked safetensors weights. The replacement pinned revision was loaded offline and evaluated. A Terraform invocation with unquoted options failed under PowerShell and the quoted network-isolated plan passed.

## Measurement

| Held-out, eight cases | Recall@5 | MRR | Search p50/p95 |
| --- | ---: | ---: | ---: |
| Fixture lexical | 12.5% | 0.125 | 30.65 / 39.78 ms |
| Fixture vector | 87.5% | 0.8125 | 31.44 / 40.11 ms |
| Fixture hybrid | 87.5% | 0.8125 | 36.08 / 41.90 ms |
| MiniLM lexical | 12.5% | 0.125 | 36.53 / 45.80 ms |
| MiniLM vector | 100% | 1.000 | 100.48 / 122.90 ms |
| MiniLM hybrid | 100% | 1.000 | 118.44 / 184.62 ms |

On the eight-case holdout, the offline review had four true positives, zero false positives, one false negative, and four valid citations. These results give 100% precision and 80% recall in this fixture. Each mode measured five durable review jobs. Fixture p50/p95 was 5.37/6.22 seconds and MiniLM p50/p95 was 5.40/6.33 seconds. Both used the same static review provider, with zero live provider requests and zero live tokens.

[Evaluation method](../evaluation.md) · [Fixture raw results](../../eval/results/offline-fixture.json) · [MiniLM raw results](../../eval/results/local-minilm.json)

## Brief gates

| Priority | Verified | Open |
| --- | --- | --- |
| P0 | 37 of 38 | D06 partial. Local inline preview and stale metadata rejection passed. Remote publication and ambiguous-write reconciliation are outside the dry-run implementation |
| P1 | 2 of 12 | Genuine embeddings R05 and hosted CI O04 passed. Cloud storage and Terraform stay partial. The remaining gates need live-provider, GitHub installation, or cloud account evidence |
| P2 | 0 of 1 | Editable dashboard deferred |

Tests cover the main boundaries for scope, queue races, model usage, secrets, and grounding. [Threat model](../threat-model.md) records the residual risks. [Cost and authorization](COST_AND_AUTHORIZATION.md) records the external blockers. [Rollback](../rollback.md) separates tested worker and schema recovery from the documented production rollback.

The [complete acceptance audit](ACCEPTANCE_AUDIT.md) maps each of the 51 gates to evidence or an open prerequisite. The [live readiness record](LIVE_READINESS.md) documents the corrected CI run and the remaining account and deployment gates.
