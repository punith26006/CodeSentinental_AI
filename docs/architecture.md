# Architecture

```mermaid
flowchart LR
    U[CLI and developer] --> API[FastAPI]
    GH[Signed fixture or GitHub App] --> API
    API --> DB[(PostgreSQL and pgvector)]
    W[Worker] --> DB
    W --> G[Authorized local Git checkout]
    W --> A[Private content-addressed artifacts]
    W -. opt-in .-> M[Gemini]
```

```mermaid
sequenceDiagram
    participant C as API caller
    participant A as FastAPI
    participant P as PostgreSQL
    participant W as Worker
    participant G as Git object database
    C->>A: Submit pinned base and head
    A->>P: Authorize and enqueue
    A-->>C: 202 with job ID
    W->>P: Claim with lease
    W->>G: Resolve merge base and inspect changed head lines
    W->>P: Publish complete head snapshot
    W->>P: Retrieve scoped evidence
    W->>P: Finalize structured result using lease fence
    C->>A: Poll job
    A-->>C: Grounded findings and dry-run payload
```

```mermaid
stateDiagram-v2
    [*] --> Inspect : Validate commits and scope
    Inspect --> Analyze : Publish head and read changed lines
    Analyze --> Decide : AST checks and initial evidence
    Decide --> Tool : Valid read-only call
    Tool --> Decide : Bounded result
    Decide --> Ground : Submit findings
    Ground --> [*] : Fenced report
    Decide --> Failed : Invalid output or exhausted budget
```

```mermaid
flowchart TB
    Host[Local host loopback] --> API[Non-root API]
    subgraph Private Docker network
        API --> DB[(pgvector)]
        MIG[One-shot migration owner] --> DB
        W[Non-root worker] --> DB
        W --> F[Read-only fixture checkout]
        W --> V[Private artifact volume]
    end
```

## Data model

| Relation | Identity and purpose |
| --- | --- |
| Snapshots | Scope, immutable commit, and parser/embedding profile. File manifest and skip reasons publish with chunks in one transaction |
| Embeddings | Scope, profile, and source content checksum. Same-scope matching content can reuse vectors |
| Chunks | Scope, commit, profile, and stable chunk ID derived from path, starting line, and checksum. Foreign keys bind both snapshot and embedding |
| Jobs | UUID, authorized scope, operation/configuration key, retry schedule, lease token, and finalized JSON |
| Deliveries | GitHub delivery UUID, signed body checksum, scope, and a reference to the existing logical job |
| Usage reservations | Scoped job, conservative token allowance, actual token total when available, and creation time |

## Engineering decisions

1. **Git object reads.** Git identifies exact blobs without checking out reviewed code. The AST marks nested and decorated definitions where possible. Linear chunks retain line coordinates when a parser is unavailable. The tree always gets checked for a new commit. Same-profile matching blobs reuse parsed chunks, and renamed files get new citations.
2. **Exact pgvector with full-text retrieval.** SQL scopes by repository, commit, and profile before ranking. Exact cosine distance keeps the first release reproducible for small snapshots. PostgreSQL lexical matching uses the simple dictionary with identifier splitting. Reciprocal rank fusion with constant 60 combines orders without mixing incompatible scores.
3. **PostgreSQL leases.** The queue and report live beside the index. SKIP LOCKED allows concurrent claims. Retry preserves at-least-once execution, and a random lease fences stale completion.
4. **A bounded state machine.** Fixed evidence tools accept typed arguments. The default provider runs a deterministic route. Gemini can choose from the same tool registry when explicitly configured for an approved fixture repository. Workers reserve usage before calling the service.
5. **One trusted configuration boundary.** Runtime config maps bearer credentials to local repository identities and controls whether a repository may enter live model mode. The worker and API share the same trusted config. Database scoping supports isolated repository access within a single administrative deployment.
