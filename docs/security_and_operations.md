# Pilot security model and operations runbook

## Trust boundaries

```mermaid
flowchart LR
  U[Reader / curator / admin] -->|Bearer token| A[FastAPI policy enforcement]
  P[Server token hash policy] --> A
  A -->|Server-resolved workspace| C1[Client Alpha catalog + audit]
  A -->|Server-resolved workspace| C2[Client Beta catalog + audit]
  C1 -->|Active revision keys only| V1[(Alpha vector store)]
  C2 -->|Active revision keys only| V2[(Beta vector store)]
  V1 --> R[Evidence and guardrails]
  V2 --> R
  R --> L[Configured evidence-only model]
  L --> Q[Validated citations / labelled fallback]
  Q --> U
```

The client cannot provide a workspace selector. On every authorized API call, the server checks a token digest against the policy file and assigns one subject, workspace and role. Missing or wrong credentials return 401; unauthorized actions return 403; malformed identity policy fails closed with 503. Policy changes and token removal are checked on the next request. In legacy mode, these boundaries do not apply; do not use that mode for separated client data.

## Authorization matrix

| Action | Reader | Curator | Administrator |
|---|:---:|:---:|:---:|
| Ask / retrieve evidence | Yes | Yes | Yes |
| List workspace documents and version metadata | Yes | Yes | Yes |
| Rate own query | Yes | Yes | Yes |
| Publish / retire | No | Yes | Yes |
| Workspace metrics | No | Yes | Yes |
| Workspace audit / retry inactive cleanup | No | No | Yes |

## Document lifecycle

- Parse and redact all uploaded inputs before staging. Exact duplicate filenames in one batch are rejected. Identical active raw-content digest is a no-op; it does not allocate a new revision.
- Each upload receives a unique internal index key. A catalog row enters **staged** before indexing. Full success atomically switches the catalog pointer to the new **active** key, then marks the former revision **superseded**. A failed index leaves the old active revision visible and the new key **failed**.
- Every governed query applies the active-key predicate in the storage engine **before ranking**. Both SQLite and Chroma support this. Workspace directory separation controls the corpus available to the search. A stale revision remaining in a vector store is not queryable by the API.
- Retirement atomically removes the active pointer, marks the revision **retired**, then attempts physical removal. If cleanup fails, admins can retry. The version history retains metadata, not the full prior original. No restoration/rollback of prior content is provided; republish an approved original as a new revision.
- The lock is process-local and serialized per workspace; deploy only a single API worker in the local pilot. Multiple workspaces can process in parallel. Hardened mode acquires an exclusive OS-backed file lock for the configured data directory; it protects against another hardened process, not an unrelated process or a demo instance. A distributed rollout still needs transactional coordination, crash recovery, verified physical erasure and retention.

## Operational procedures

| Event | Action |
|---|---|
| Provider transient network failure, throttle, or server error | If enabled and sufficient evidence exists, explicitly labelled extractive fallback, otherwise abstain; strictly disabled fallback returns unavailable. Inspect provider availability and budget. |
| Unsupported / malicious document | Publish error or rejected receipt; active content stays unchanged. Curator checks origin and obtains an approved revision. |
| Index publication fails | Active catalog remains unchanged. Inspect error type and recorded failed revision, correct ingestion issue, republish. |
| Cleanup pending | Admin inspects metrics, uses retry inactive cleanup. Verify pending becomes zero and query no longer returns content; schedule production retention/backup handling separately. |
| Credentials suspected compromised | Remove affected digest from policy file, issue a new random token, review audit and restart/reconfigure clients if required. Never commit tokens or policy files. |
| Incorrect answer | Record a rating/reason, correlate request ID with authorized employee review, inspect current evidence and content version. Escalate critical operational decisions to human owner. |
| High latency / rising refusal | Compare p95 latency, fallback/refusal counts and feedback reasons; evaluate query distribution, corpus and provider. Pilot counters are durable per workspace; export real telemetry for production. |

## Risk register

| Risk | Implemented pilot control | Residual action before production |
|---|---|---|
| Cross-client retrieval | Server-assigned workspace, separate index/catalog directories, active-key predicates; regression + actual Chroma predicate test | External security review, service/account isolation, document ACL and ID federation |
| Stale policies | Stage then activate, version metadata and immediate retirement exclusion | Distributed coordination, content approval and connector sync; backup/retention/erasure |
| Retrieval prompt injection | Existing heuristic pattern detector, evidence-only prompt, source-label validation, output redaction | Adversarial test set, DLP, model safety evaluation, defense in depth |
| False or misleading response | Abstention and labelled fallback, cited excerpts, feedback | Claim-level validation, SME review, evaluation gate and escalation |
| Identity compromise | High-entropy bearer tokens, hashed policy re-read, per-role allowlists | SSO/MFA, secure secrets, TLS, rotation, token expiration and gateway-level quotas |
| Data leakage / logs | No prompt/answer/full provider response/token in audit; limited PII masking | Privacy assessment, secure log custody, redaction policy, encryption and retention |
| Availability / cost | Explicit provider outage fallback, bounded context/output, per-workspace counters | SLIs/SLOs, workload benchmarks, HA, circuit breaker, distributed/gateway quotas, model usage/cost dashboard |
| Governance tampering | Durable local SQLite audit records | Protected external audit storage, restricted write access, retention and verification |

## Local container profile

The repository contains a local-only Dockerfile and Compose profile for the offline governed pilot. Docker was not available in the native evaluation environment. The container-smoke GitHub Actions job builds and starts Compose, then checks the hardened API, UI health and the two-client pilot; consult the actual workflow status for results. An image security scan is still required before rollout. Follow the [README](../README.md) for native launch and verified tests. For production use, build a pinned and scanned image, use a non-root identity, secrets management, private routing, HTTPS, managed data volumes, backup/recovery and a deployment approval process.


## Hardened local operating profile (v2.1)

Set `DEPLOYMENT_PROFILE=hardened` along with `WORKSPACE_POLICY_FILE` and an isolated `CHROMA_DIR`. The process refuses to start without a syntactically valid policy, writable storage and an exclusive writer lock. On POSIX the data root must be owner-only (`chmod 700`); new data is created with a restrictive process umask. No encryption, secure erasure or tamper-proof audit is implied. The public OpenAPI/Swagger/ReDoc routes are disabled. Launch with `--workers 1 --no-access-log` and keep the API on a private interface.

| Control | Default / limit |
|---|---|
| Identity policy | Up to 1,000 principals; 512 Ki-character input cap; full validation on each authenticated request |
| Upload request body | 42 MiB aggregate, including multipart boundaries; at most 10 files, 20 MiB each |
| Other request body | 64 KiB, including chunked transfer |
| Concurrent API requests | 16 in-flight in hardened mode; excess returns 503 with Retry-After |
| Authenticated request quota | 120 per principal per 60-second window in hardened mode; excess returns 429 with Retry-After |
| Document extraction | 2 million extracted characters and 10,000 units/file; 500 PDF pages; 64 MiB expanded DOCX and 2,000 archive members; 10,000 CSV data rows; strict UTF-8 CSV with the standard parser field-size bound |
| Upload batch / corpus | 4 million extracted characters per batch; 200 active documents and 20,000 active chunks per governed workspace |
| Liveness | GET /health, configuration only |
| Readiness | GET /ready, validates identity policy and probes writable storage; 503 on failure |

Rate and in-flight limits are process-local; a shared ingress needs its own unauthenticated/IP quotas, upload timeouts, TLS and connection limits. They do not limit model tokens spent per customer, stop slow clients at the socket layer, scan malware or replace resource sizing. SQLite lexical retrieval streams ranked candidates and retains top-k rather than accumulating all vectors; the scan is still linear. Metrics use SQL aggregates rather than returning all history to Python, but history growth and retention require an operational policy. Log only route templates and request metadata; keep standard ASGI access logging disabled in hardened mode so arbitrary URL queries are not logged.

### Recovery and cold backup

1. Stop all writers and confirm the API process has stopped (for Compose, `docker compose stop api`). Do not copy a live SQLite/Chroma directory as a supported backup.
2. Use an authorized encrypted backup location. Copy the entire isolated data directory, preserving restrictive permissions. Exclude the transient `.assistant-writer.lock` marker. Back up identity policy securely and separately; never copy raw token files into a project artifact.
3. Restore to a new private directory, with the matching backend configuration. Keep the original directory intact until the restored index and audit are verified.
4. Start the hardened API with the restored path. Check `/ready`, verify approved identities and known cited queries for each workspace, verify revision states and metrics. Only then switch a client to the restored instance.
5. Conduct a separate recovery drill with approved production storage, encrypted backup/retention policies and measured recovery targets.

A regression test performs a stopped-service SQLite copy and restores scoped content and historical audit data. This is not yet a validated Chroma backup, point-in-time recovery or high-availability deployment.
