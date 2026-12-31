# Runbook

## Local lifecycle

Run the four commands in [README](../README.md) from the checkout. The loopback port is generated in `.local/compose.env`. Mounts point to the original fixture, the private runtime config, and named database and artifact volumes. Stop with `docker compose --env-file .local/compose.env stop` to preserve state. Restart the worker with `docker compose --env-file .local/compose.env restart worker`. Graceful SIGTERM stops the claim loop after its current job, and a forced stop leaves a recoverable lease.

For an isolated native database, obtain a scoped database URL from a private environment variable or prompted entry. The following sample passwords are for a disposable local database only.

**PowerShell**

```powershell
$env:DATABASE_URL = 'postgresql://postgres:fixture-only@127.0.0.1:55432/codesentinel_test'
$env:CODESENTINEL_TEST_DATABASE_URL = $env:DATABASE_URL
$env:CODESENTINEL_CONFIG = (Resolve-Path .local/runtime-native.json).Path
uv run --locked alembic upgrade head
uv run --locked pytest -q
```

**Bash**

```bash
export DATABASE_URL='postgresql://postgres:fixture-only@127.0.0.1:55432/codesentinel_test'
export CODESENTINEL_TEST_DATABASE_URL="$DATABASE_URL"
export CODESENTINEL_CONFIG="$PWD/.local/runtime-native.json"
uv run --locked alembic upgrade head
uv run --locked pytest -q
```

The example host port assumes a separately created loopback test database. The demo Compose database is private and exposes no host port. Native API and worker commands are in the README. Run the migration role separately and switch to a runtime role with table-level DML and schema usage. The migrations create the vector extension if needed.

## Troubleshooting

- **Readiness returns 503.** Check database health, URI, extension availability, and the one-shot migration container status.
- **A job is queued or retrying.** Check worker availability and time-bound storage or provider failures. A lost worker's job becomes eligible after lease expiry. Inspect the authorized job status and worker logs by UUID.
- **Snapshot rejected.** Confirm the worker mount points to the authorized checkout and contains both full commits. A deleted or rejected input can have zero searchable chunks.
- **Webhook rejected.** Confirm exact raw bytes, secret, event IDs, and the installation mapping. Signed fixtures should not be replayed against a different runtime.
- **No source results.** Confirm the exact pinned commit, credential scope, indexing status, and current embedding profile.
- **Artifact storage.** Keep the private volume on a quota-limited filesystem. Apply a retention schedule in the production environment for database backups, indexed commits, reports, and artifacts.
