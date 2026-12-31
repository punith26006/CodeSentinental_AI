# Cloud deployment

The project includes a production Compose configuration and a plan-only Terraform inventory for an existing host. The release depends on an approved host, verified PostgreSQL with pgvector and TLS, a domain, private runtime credentials, an approved image digest, and documented cost evidence. See [deployment status](../DEPLOYMENT_STATUS.md).

1. Review and record authorization for the host, database, domain, and costs. Verify database role scope, TLS certificates, quotas, backup access, and retention. Obtain or build the tested image by immutable digest. Pass the full Git commit as the Docker build argument `RELEASE_SOURCE_SHA`.
2. Place the production Compose and Caddy files in the existing host's private deployment directory. Set the inputs required by the Compose file. Give UID 10001 read access to the mounted runtime config and authorized fixture checkout. Mount private provider keys only when explicitly enabled. Use a runtime database URI with `sslmode=verify-full` and a trusted CA. Restrict database access and SSH at the network boundary.
3. Apply the approved migration using the migration role, then deploy the API, worker, and Caddy with `docker compose -f infra/compose.production.yaml up -d`. Prepare a private smoke manifest containing the authorized HTTPS origin as `url`, a narrowly scoped `api_token`, and the original fixture `base` and `head`. The deployed configuration must expose the isolated fixture under repository ID `demo`. Run `uv run --locked python -m scripts.smoke --production-revision FULL_SOURCE_COMMIT --manifest .local/production-smoke.json --output .local/production-smoke-result.json`. The check validates HTTPS, verifies the expected source revision before submitting fixture jobs, and tests that metrics are private. Verify the image digest and database role scope independently on the host.
4. The optional manual Actions workflow expects a protected `codesentinel-production` environment, a short-lived SSH certificate and ephemeral key, an approved host key, and an operator-provisioned `/usr/local/bin/deploy-codesentinel` wrapper restricted to the approved registry and release evidence. Keep DNS and firewall changes outside the workflow. Test the wrapper and rollback on isolated infrastructure first.

## GitHub App

See the [repository-specific settings](../infra/github-app/README.md) for registration and installation. Enable pull-request events once the authorized HTTPS receiver is ready. Keep GitHub delivery verification separate from the fixture production smoke. [GitHub App installation authentication](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/generating-an-installation-access-token-for-a-github-app)

## Gemini

Run the [isolated held-out evaluation](evaluation.md#gemini-held-out-evaluation) after the project-specific Free Tier, data authorization, and remaining quota are confirmed. The production Compose template keeps external model calls disabled during deployment smoke. [Function calling](https://ai.google.dev/gemini-api/docs/function-calling) · [Billing](https://ai.google.dev/gemini-api/docs/billing)

## Terraform

```text
terraform -chdir=infra/terraform fmt -check
terraform -chdir=infra/terraform validate
terraform -chdir=infra/terraform plan -input=false -lock=false -var-file=fixture.tfvars
```

The module validates a synthetic existing-host release inventory with a built-in Terraform resource. It does not provision an account, host, or database. Production inputs are reviewed against the recorded cost and deployment evidence.
