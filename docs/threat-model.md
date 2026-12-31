# Threat model

Protected assets include source and snippets, application and provider credentials, repository scope, the usage ledger, and review integrity. The service trusts its deployment config, installed binaries, Git object stores prepared by the operator, and PostgreSQL role. It treats source text, incoming API and webhook data, and model output as untrusted.

| Surface | Control and verification |
| --- | --- |
| Unauthorized job, repository, or commit | Credential scopes and composite SQL filters. Integration tests check foreign scope job IDs, chunk IDs, and searches |
| Untrusted source and paths | Bounded raw Git reads, no checkout, no external diff drivers, safe path filters, and no project imports or execution. Tests use old commits, binary data, symlink entries, submodule entries, and ignored files |
| Secrets in source or output | Suspected secret files are excluded before indexing. The reviewer filters suspected credentials in model explanations. Worker logs contain job UUIDs and error classes |
| Prompt injection and malformed tools | Fixed schemas reject extra fields and scope arguments. The server derives the authorized commit for every tool and checks candidate evidence before accepting claims |
| Webhook spoofing or replay | Compare a raw-body signature, then independently verify installation and repository identities. Durable delivery IDs and logical review IDs prevent duplicate execution |
| Stale result or inline comments | Reports bind to a SHA and accepted findings require anchored changed head lines. Optional GitHub metadata checks reject a moved PR. The preview is generated without an outbound write |
| Worker crash and retry | Lease expiry allows recovery, SKIP LOCKED controls claims, and fencing rejects obsolete completion. Tests simulate expiry, retries, and concurrent claims |
| Unbounded API, provider, or Git resource use | Bounded input, queue depth, concurrency, call count, and provider deadline. PostgreSQL serializes usage reservations before any outbound model request |
| Untrusted display | API content is JSON. GitHub dry-run text escapes markup and mentions. The application includes no general-purpose rendered source panel |
| Container and storage | Private DB and artifact volumes, read-only application root and source bind, non-root API and worker, and narrowly scoped local artifact keys |

The five largest residual risks are incomplete secret detection, incorrect findings despite valid citations, authorization mistakes in trusted runtime mappings, workload and storage growth on a shared DB, and billing behavior outside application counters. The local Git authorization model assumes an operator-prepared object store. Local storage assumes a private root writable only by the service account. Production needs disk quotas, retention, verified TLS, dedicated credentials, a private overlay or firewall, and independent monitoring.
