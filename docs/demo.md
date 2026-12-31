# Portfolio demo

## 60 to 90 seconds

1. Start the local demo and run `uv run --locked python -m scripts.smoke`.
2. Show the head SHA and a ranked result with commit, path, and inclusive line range.
3. Open the first grounded finding and point to its exact changed line. Show the GitHub dry-run payload and explain the offline fixture provider.
4. Show that duplicate API submissions and signed webhook replays return the same UUID. Point out the 401, 403, and 422 responses for the deliberately invalid requests.
5. Show the separately measured fixture and local MiniLM results in the evaluation files.

## Five-minute walkthrough

Spend the first minute on commit pinning and the real base/head fixture. In the second, explain AST chunking, same-scope embedding reuse, PostgreSQL search, and rank fusion. In the third, follow the FastAPI submission into the leased queue and worker. In the fourth, show how a cited line survives scope, checksum, and changed-line validation. Close with held-out retrieval and finding measurements, the difference between a scripted offline workflow and live model-selected tools, and the deployment status.
