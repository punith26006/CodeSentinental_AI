# Interview notes

| Question | CodeSentinel answer |
| --- | --- |
| 1. Why retrieval for code review? | Retrieved evidence can change with a branch or commit without retraining anything. The reviewer sees the repository state associated with the requested head SHA. |
| 2. What does the embedding represent? | MiniLM returns a normalized 384-dimensional vector. The fixture backend hashes tokens into the same dimension so deterministic pipeline tests can run without a model. |
| 3. How are chunks made? | `app/indexing/chunking.py` assigns supported lines to their most specific AST definition, then bounds the result by lines and UTF-8 bytes. |
| 4. How is immutable provenance preserved? | `app/indexing/snapshot.py` reads blobs for a full commit from the Git object database. Dirty worktree content is irrelevant to that lookup. |
| 5. What is incremental? | A new tree gets a new manifest. Same-scope, same-profile object IDs can reuse source chunks, and equal content hashes can reuse embeddings. A rename gets a new path and chunk ID. |
| 6. Why exact pgvector? | Exact distance provides a predictable baseline for the small fixture and bounded snapshots. ANN becomes an optimization when real load justifies measuring its recall. |
| 7. How does lexical retrieval work? | Tokenization splits common identifier boundaries. PostgreSQL uses a simple dictionary, an indexed tsvector, and a scoped query. |
| 8. Why RRF? | `reciprocal_rank` adds one over the configured constant plus rank for each list. Full-text rank and vector distance retain their own scales. |
| 9. How are retrieval metrics computed? | Recall@k credits unique labeled spans retrieved, and MRR averages the reciprocal rank of the first hit. A missed relevant query contributes zero. |
| 10. How are finding metrics computed? | A prediction can claim one matching expected path, line, and category. Unmatched predictions are false positives, and unmatched labels are false negatives. |
| 11. What does the held-out set tell you? | It provides an eight-case check on these labels. Its size and synthetic construction limit generalization to real repositories. |
| 12. What distinguishes the two providers? | The default provider follows three fixed steps. The optional Gemini adapter requests a typed tool choice and returns the structured call to the workflow. |
| 13. How does a tool get permission? | `Evidence` owns the authorized repository and head. Tool schemas expose query, ID, or path arguments. All data access uses the trusted state. |
| 14. How is prompt injection handled? | Source is supplied as evidence. A string in a file cannot extend the typed tool registry or override the database scope. |
| 15. How is static analysis contained? | The worker parses bounded Python statements as an AST and reports a few fixed defensive signals. It does not import the reviewed files. |
| 16. When does a line become an inline position? | Its finding must anchor to a changed right-side line and a chunk from the head version. The preview carries the same head SHA. |
| 17. Why verify raw webhook bytes? | JSON reserialization can change byte representation. `signed_pull_request` uses the original body before validating separate installation and repository fields. |
| 18. How do retries deduplicate? | The SQL unique key is scoped by repository and hashes the operation, payload, and pipeline configuration. A delivery UUID also maps to its job. |
| 19. How do workers avoid taking the same row? | `app/jobs.py` claims with FOR UPDATE SKIP LOCKED, and assigns a UUID lease to the chosen row within one transaction. |
| 20. How does a crash recover? | An expired lease makes the job eligible again within its attempt budget. Finalization requires the current lease token. |
| 21. How would you reason about external posting? | The release emits a preview. An eventual remote poster needs a durable intent, a fresh head check, and explicit reconciliation for ambiguous delivery. |
| 22. Which GitHub permissions are used? | The optional App adapter asks for selected-repository Contents read and Pull requests read. It does not request Pull requests write. |
| 23. What protects artifacts? | `app/storage.py` uses a repository scope and content checksum as the key, validates the path, and installs completed local content with an atomic rename. |
| 24. What happens during migration? | A single Alembic runner holds an advisory lock. The schema owner creates the extension and tables, and the runtime role gets DML access. |
| 25. How do containers isolate the worker? | It has no published port, runs with a non-root user and dropped capabilities, and uses a read-only fixture bind and private data network. |
| 26. How are provider costs contained? | `app/usage.py` reserves a conservative allowance before calling. Unknown usage keeps the reservation, and caps cover job, repository, and global windows. |
| 27. Why is a budget alert insufficient? | Delayed accounting and provider-specific billing behavior require an approved account setup in addition to the application's counter. |
| 28. What is logged? | Worker events and job UUIDs, plus low-cardinality metrics on queue, requests, latency, and usage. Source and raw provider errors belong outside logs. |
| 29. What runs in CI? | Locked dependencies, linting, disposable pgvector migrations, tests, original fixture evaluation, and a Compose smoke test. |
| 30. What bottleneck would you measure first? | Review the ingest, retrieval, and queue latency in the measured artifacts, then profile database connection churn and scoped exact ranking under representative load. |
| 31. How would you handle higher PR volume? | Isolate bounded worker pools, partition queues by trusted repository scope, and load-test the claim path before adding replicas. |
| 32. How would you handle a provider outage? | Preserve reservations for ambiguous requests and use bounded transient retries. Keep locally configured fixture operation available as an explicit mode. |
| 33. How would you handle hostile repositories at scale? | Use separate ingestion processes with CPU, memory, time, network, and storage quotas. Keep explicit source allowlists and avoid evaluating repo tooling. |
| 34. How would you swap embedding models? | Publish a new profile with its revision, dimensions, and preprocessing. Reindex into it, compare evaluation results, then switch the profile used for requests. |
| 35. How would you support separate tenants? | Add a real tenant identity boundary and scoped roles or row-level security. Validate tenant changes across the API, worker, caches, object keys, and queue. |
