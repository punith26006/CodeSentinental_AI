# Handoff

The named GitHub repository is configured as the origin of the current local checkout. The local working tree contains the application, infrastructure, tests, original fixtures, and release evidence.

Run the Compose walkthrough in [README](../../README.md). The full test suite uses the isolated database specified by `CODESENTINEL_TEST_DATABASE_URL` and the locked environment. The worker and API use the generated private local config. The final measurements and smoke artifacts are referenced in [release evidence](../evidence/FINAL.md).

The first external release blockers are an approved deployment account and existing host, durable PostgreSQL with verified TLS, an authorized HTTPS domain, GitHub App installation credentials, and a project-specific Gemini authorization and quota record. The local demo can run offline after dependency installation. See [follow-up gates](../FOR_AFTER_TODAY.md) for the release order.
