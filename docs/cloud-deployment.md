# Cloud deployment

The project includes a production Compose configuration and a plan-only Terraform inventory for an existing host. The release depends on an approved host, verified PostgreSQL with pgvector and TLS, a domain, private runtime credentials, an approved image digest, and documented cost evidence. See [deployment status](../DEPLOYMENT_STATUS.md).

1. Review and record authorization for the host, database, domain, and costs. Verify database role scope, TLS certificates, quotas, backup access, and retention. Obtain or build the tested image by immutable digest.
2. Place the production Compose and Caddy files in the existing host's private deployment directory. Set the inputs required by the Compose file. Give UID 10001 read access to the mounted runtime config and authorized fixture checkout. Mount private provider keys only when explicitly enabled. Use a runtime database URI with `sslmode=verify-full` and a trusted CA. Restrict database access and SSH at the network boundary.
3. Apply the approved migration using the migration role, then deploy the API, worker, and Caddy with `docker compose -f infra/compose.production.yaml up -d`. Run the smoke checks over the authorized HTTPS URL and verify certificate, host identity, role separation, application auth, and private metrics.
4. The optional manual Actions workflow expects a protected `codesentinel-production` environment, a short-lived SSH certificate and ephemeral key, an approved host key, and an operator-provisioned `/usr/local/bin/deploy-codesentinel` wrapper restricted to the approved registry and release evidence. Keep DNS and firewall changes outside the workflow. Test the wrapper and rollback on isolated infrastructure first.

## GitHub App

Register an App for the approved synthetic repository and subscribe to pull-request events at `/v1/github/webhooks`. Use Contents read and Pull requests read. GitHub adds required Metadata read. Register the installation ID, numeric repository ID, and optionally owner/repository in the private configuration. Configure the webhook secret, and optionally set the App ID and private-key file for live PR metadata verification. Keep the worker's read-only authorized checkout synchronized with the pinned local Git objects before processing events. The App credential can check current PR metadata. Source ingestion consumes the local checkout, and the release generates preview JSON for an operator to inspect. Use GitHub deliveries to inspect or redeliver an authorized test event and revoke the installation from GitHub when finished. [GitHub App installation authentication](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/generating-an-installation-access-token-for-a-github-app)

## Gemini

The native worker accepts an explicitly configured model supporting typed function calls and a zero thinking budget. Install the locked Gemini extra, record current account, model, billing and data authorization under an evidence ID, opt the synthetic repository in with `allow_live_model: true`, and set `ENABLE_LIVE_LLM=true`, `GEMINI_AUTHORIZATION_ID`, `GEMINI_MODEL`, and `GEMINI_API_KEY` in the private runtime environment. Start the worker and submit only the approved fixture review. Use the report's provider mode, tool trace, and usage fields as evidence. The limits supplement account controls. [Function calling](https://ai.google.dev/gemini-api/docs/function-calling), [billing](https://ai.google.dev/gemini-api/docs/billing)

## Terraform

```text
terraform -chdir=infra/terraform fmt -check
terraform -chdir=infra/terraform validate
terraform -chdir=infra/terraform plan -input=false -lock=false -var-file=fixture.tfvars
```

The module validates a synthetic existing-host release inventory with a built-in Terraform resource. It does not provision an account, host, or database. Production inputs are reviewed against the recorded cost and deployment evidence.
