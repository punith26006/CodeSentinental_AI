# CodeSentinel GitHub App

The intended installation target is the public repository `punith26006/CodeSentinental_AI`, GitHub repository ID `1506831973`. No open test pull request appeared in the repository when checked.

| Setting | Value |
| --- | --- |
| App name | CodeSentinel AI, or a unique name if GitHub already reserves it |
| Homepage | https://github.com/punith26006/CodeSentinental_AI |
| Installation scope | Only the owner account and only the selected CodeSentinental_AI repository |
| Repository permissions | Contents read, Pull requests read, and GitHub's required Metadata read |
| Events | Pull request after the HTTPS receiver is deployed |
| Webhook endpoint | The approved HTTPS deployment origin followed by `/v1/github/webhooks` |
| Webhook secret | A random value generated and stored in the approved deployment secret store |

Register the private App in [GitHub Developer settings](https://github.com/settings/apps). Keep webhook delivery inactive until there is a verified HTTPS receiver. Install the App only on the target repository. Record the numeric App ID and installation ID, generate a private key, and store it as a read-only runtime secret. Do not paste the private key or webhook secret into the repository.

Use the real IDs in the trusted runtime configuration for the GitHub-backed repository. Keep the local smoke fixture as a separate repository entry. Keep both immutable source revisions available in the worker's read-only Git checkout before sending a test event.

```json
{
  "id": "codesentinel",
  "checkout": "/approved/repositories/CodeSentinental_AI",
  "github_id": 1506831973,
  "installation": 123456,
  "github_name": "punith26006/CodeSentinental_AI",
  "allow_live_model": false
}
```

`123456` is an example. Set the actual ID from the installation. Use `GITHUB_APP_ID`, `GITHUB_PRIVATE_KEY_FILE`, and `GITHUB_WEBHOOK_SECRET` from the private runtime environment. Optional `GITHUB_LIVE_FETCH=true` enables fresh PR metadata checks. The worker reads source from the synchronized checkout and still produces the inline review payload as a preview.

Real delivery evidence is an authorized PR event in GitHub's webhook delivery history with a successful API response and matching durable job ID, followed by a reported head SHA and preview anchors. No write permission is needed for this verification. [Registering an App](https://docs.github.com/en/apps/creating-github-apps/registering-a-github-app/registering-a-github-app)
