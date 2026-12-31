# Live release readiness

## Hosted CI

The first push published `0da0ff8`. GitHub reported a failed workflow before starting a job. The workflow had tried to look up the PostgreSQL service port in job-level environment configuration, where the `job` context is unavailable. Commit `c05f398` moved the resolver into a runner step. Its hosted job passed migration, tests, evaluation, Docker build, and smoke. [Initial run](https://github.com/punith26006/CodeSentinental_AI/actions/runs/52936396936) · [Passing run](https://github.com/punith26006/CodeSentinental_AI/actions/runs/52936837469) · [GitHub context availability](https://docs.github.com/en/actions/reference/workflows-and-actions/contexts)

## Gemini Free Tier

Google lists Gemini 3.5 Flash-Lite for free input and output on eligible Free Tier projects. The model uses a minimal thinking level and supports the review adapter's typed tool calls. Quotas are project-scoped. The account must confirm the selected project is Free, the model is available, and enough requests remain for the evaluation. Google's free-tier data terms make the original synthetic fixtures the appropriate evaluation input here. [Pricing](https://aistudio.google.com/docs/pricing#gemini-3.5-flash-lite) · [Thinking configuration](https://aistudio.google.com/docs/thinking) · [Rate limits](https://ai.google.dev/gemini-api/docs/rate-limits)

No project-scoped key, verified quota, or free-tier authorization record was available to this workspace. The browser could not establish a usable account session. The evaluation was not run against Gemini. The [held-out runner](../evaluation.md#gemini-held-out-evaluation) records provider usage, calls selected by the model, accepted findings, and the separate model-only and combined scores.

## Infrastructure selection

The preferred candidate is an existing, approved Oracle Cloud Always Free Ampere A1 VM in the tenancy home region, with a private PostgreSQL/pgvector service and Caddy on a user-controlled hostname. Oracle documents up to 2 Always Free A1 OCPUs and 12 GB of memory for the tenancy. Confirm remaining capacity, disks, public addressing, network usage, backups, and the hostname in the real account before selecting a host. Oracle may reclaim idle Always Free compute, so this is a portfolio deployment candidate. [Oracle Always Free limits](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm)

Northflank Sandbox fits the API, worker, and database resource count for a hosted demo and supports the `vector` extension. It requires a valid payment method, and Northflank documents Sandbox as unsuitable for production applications. Neon Free is a possible dedicated database option. Confirm its monthly compute limits against this worker's polling pattern before choosing it. These are documented product options, with no project-specific account or cost evidence available yet. [Northflank Sandbox](https://northflank.com/docs/v1/application/billing/pricing-on-northflank) · [Northflank pgvector](https://northflank.com/docs/v1/application/databases-and-persistence/deploy-databases-on-northflank/deploy-postgresql-on-northflank) · [Neon pricing](https://neon.com/pricing)

No approved host, DNS access, verified database TLS connection, runtime credentials, or account usage report was available. No cloud resources were provisioned. [Cost and authorization record](COST_AND_AUTHORIZATION.md)

## GitHub App and production smoke

Repository ownership, visibility, default branch, and repository ID were verified through GitHub. [Scoped App settings](../../infra/github-app/README.md) are ready. Live installation and webhook delivery need the account owner’s App registration and an approved HTTPS receiver. A signed local fixture remains the available event evidence.

The production smoke mode requires HTTPS and checks the source revision advertised by the built image before submitting jobs against an approved synthetic fixture. It verifies private metrics, authentication, queue completion, retrieval, and stable duplicate handling. Hosted CI exercises the loopback mode. No production smoke was run because there is no authorized endpoint. [Deployment command](../cloud-deployment.md)
