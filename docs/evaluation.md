# Evaluation

The [original dataset](../eval/datasets/review_cases.json) contains 20 source changes across a 12-case development split and an eight-case holdout. Both runs use the same real base and head commits, signed fixture-compatible review path, PostgreSQL full-text and pgvector queries, and deterministic review provider. MiniLM replaces the embedding backend in its run. The Gemini API was not called.

| Embeddings | Held-out retrieval | Recall@1 | Recall@3 | Recall@5 | MRR |
| --- | --- | ---: | ---: | ---: | ---: |
| Either backend | Lexical | 12.5% | 12.5% | 12.5% | 0.125 |
| Fixture hashes | Vector | 75% | 87.5% | 87.5% | 0.8125 |
| Fixture hashes | Hybrid | 75% | 87.5% | 87.5% | 0.8125 |
| MiniLM | Vector | 100% | 100% | 100% | 1.000 |
| MiniLM | Hybrid | 100% | 100% | 100% | 1.000 |

The held-out review run found four of five labeled issues, with zero false positives and four valid citations. The missed case concerned empty input in an average function. The development set had five true positives, one false negative, and zero false positives. The missed development case concerned synchronization. Both provider modes ran the same static review, so the finding metrics do not measure Gemini quality or a model effect.

An expected retrieval span counts once when a returned chunk overlaps its path and lines. A query without a relevant label is excluded from recall and MRR. Findings match one-to-one on path, head line, and category. The clean-case false-positive rate counts clean cases with at least one false positive. A citation can point to the correct source line while the recommendation still needs human judgment.

Each mode ran 60 warm retrieval requests and five durable fixture reviews. The result JSON records p50/p95 latency, stage timings, queue wait, per-case ranks, failure counts, and usage. Fixture indexing reused one parsed file and two embeddings across two real commits. The strict lexical query requires all normalized terms, which missed synonym and intent cases. MiniLM vector and hybrid tied on this small holdout, and the measured hybrid p95 was higher.

## Reproduce

```text
uv run --locked python -m eval.run_eval --out eval/results/offline-fixture.json
uv sync --locked --extra embeddings
uv run --no-sync python -m scripts.fetch_embeddings
uv run --no-sync python -m eval.run_eval --model-path .models/snapshots/1110a243fdf4706b3f48f1d95db1a4f5529b4d41 --out eval/results/local-minilm.json
```

Set `CODESENTINEL_TEST_DATABASE_URL` to a migrated isolated PostgreSQL database first. The MiniLM run loads safetensors locally from the pinned Apache-2.0 model snapshot. Only the download step contacts Hugging Face. [Pinned MiniLM snapshot](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/tree/1110a243fdf4706b3f48f1d95db1a4f5529b4d41)

## Gemini held-out evaluation

Verify the selected AI Studio project is on the Free Tier, has quota for the chosen model, and is approved for the original fixture. Install the locked Gemini extra and set `ENABLE_LIVE_LLM=true`, `GEMINI_MODEL=gemini-3.5-flash-lite`, `GEMINI_AUTHORIZATION_ID` to the reviewed record, and `GEMINI_API_KEY` through private environment injection. Use a migrated disposable database in `CODESENTINEL_TEST_DATABASE_URL`.

```text
uv sync --locked --extra gemini
uv run --no-sync python -m eval.run_live_eval --case division_zero --output .local/gemini-division-zero.json
```

Each invocation submits one original held-out case to an isolated worker scope. The job can reserve at most four calls and does not retry automatically in the runner. It writes the truth-labeled scores, provider usage, and tool trace. Record a separate output path for each run. Model-selected read tools require an actual tool choice in that trace. The documented alternate cases are `empty_set` and `clean_build`.

- [Fixture JSON](../eval/results/offline-fixture.json) and [fixture CSV](../eval/results/offline-fixture.csv)
- [MiniLM JSON](../eval/results/local-minilm.json) and [MiniLM CSV](../eval/results/local-minilm.csv)
