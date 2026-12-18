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
- The lock is process-local and serialized per workspace; deploy only a single API worker in the local pilot. Multiple workspaces can process in parallel. A real client rollout must handle distributed locking, crash recovery, verified physical erasure, retention and backups.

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
| Identity compromise | High-entropy bearer tokens, hashed policy re-read, per-role allowlists | SSO/MFA, secure secrets, TLS, rotation, token expiration, rate limits |
| Data leakage / logs | No prompt/answer/full provider response/token in audit; limited PII masking | Privacy assessment, secure log custody, redaction policy, encryption and retention |
| Availability / cost | Explicit provider outage fallback, bounded context/output, per-workspace counters | SLIs/SLOs, workload benchmarks, HA, circuit breaker, rate limiting, model usage/cost dashboard |
| Governance tampering | Durable local SQLite audit records | Protected external audit storage, restricted write access, retention and verification |

## Local container profile

The repository contains a local-only Dockerfile and Compose profile for the offline governed pilot. Docker was not available in the execution environment; these files are a run configuration, not a claim of a built or security-scanned container image. Follow the [README](../README.md) for native launch and verified tests. For production use, build a pinned and scanned image, use a non-root identity, secrets management, private routing, HTTPS, managed data volumes, backup/recovery and a deployment approval process.
