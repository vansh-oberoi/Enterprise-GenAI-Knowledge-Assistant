# Client pilot charter and product roadmap

**Product:** Enterprise GenAI Knowledge Assistant  
**Release:** 2.1 — hardened local pilot  
**Owner:** Vansh Oberoi | Incedo NorthStar Project 6

## 1. Business problem and initial use case

Enterprises frequently store operational procedures, service-level agreements (SLAs), HR policies, knowledge-base articles and client-specific instructions across PDFs, spreadsheets and wikis. Staff spend time finding the current authoritative answer, and a wrong or superseded policy can create service delays or compliance risk. A conventional chatbot is insufficient: an answer must be attributable to the correct customer and the current approved document.

Start with a **client service-desk knowledge assistant** rather than an unconstrained autonomous agent. The solution supports first-line agents asking about incident response SLAs, escalation procedures, approved travel or onboarding rules. It suggests knowledge; it does not execute production actions, change a ticket, make an HR decision or replace an accountable policy owner.

| Stakeholder | Workflow | Expected business value (hypothesis) |
|---|---|---|
| Service-desk agent / employee | Ask a question; inspect a source and version; rate the response | Less manual searching, faster consistent answers |
| Knowledge curator | Publish revised procedure; inspect version history; retire outdated material | Fewer stale instructions and duplicate uploads |
| Client operations administrator | Monitor resolution proxies, refusals, fallback, feedback and audit activity | Identify knowledge gaps, quality regressions and operational issues |
| Security / compliance owner | Review workspace boundaries, roles, access-denied audit and retention plan | Traceability and explicit approval gates |

## 2. Pilot lifecycle and ownership

1. Client sponsor selects one team and a small, authorized fictional or sanitized corpus. Define in-scope questions, document owner, acceptable data classifications and escalation paths.
2. Admin assigns principals to a single client workspace with reader, curator or admin permissions. Curators are accountable for approved content; readers cannot change it.
3. Curator publishes a file. The system stages all chunks in a new revision and switches the active catalog entry only after successful indexing. Re-uploading identical content is a no-op.
4. The reader asks a question. The API resolves the workspace from the authenticated token; only active revisions from that workspace are searched. The response identifies the actual source, revision and page/row where available.
5. The reader inspects evidence and records feedback. Operations reviews feedback reasons, refusals, fallback rate and latency, with a request ID for correlation. Prompts and answers are not persisted in the audit catalog.
6. Curator corrects or retires content. Future queries exclude the retired revision immediately at the catalog boundary; retryable cleanup handles residual vectors. Existing browser chat history is not retroactively revoked.
7. Sponsor reviews results against the agreed gates before widening access.

Two fictional client workspaces intentionally contain the same filename and different SLAs. The tested system returns 15 minutes to Alpha and 90 minutes to Beta; after Alpha publishes 45 minutes, Alpha receives the new value. Retiring Alpha's document produces abstention without changing Beta. See [recorded pilot evidence](../eval/results/workspace_pilot.json).

## 3. Success measurement and go/no-go criteria

The current benchmark is synthetic, small and development-oriented. The thresholds below are **proposed pilot acceptance targets**, not measured business outcomes or contractual SLAs.

| Dimension | Proposed gate | Measurement |
|---|---|---|
| Knowledge accuracy | At least 90% grounded correct on an agreed held-out set; no critical wrong answer | Client SME reviews exact claim and citation, including version and scope |
| Tenant isolation | Zero cross-workspace disclosure in agreed regression and independent security tests | Positive and negative cases, same-name documents, request spoofing, deletion failure |
| Lifecycle | All agreed publication, retirement and retry scenarios pass | Fault injection and recovery exercises |
| Agent efficiency | Measure median time-to-answer before and during pilot; agree target with sponsor | Timed representative tasks, not synthetic savings estimates |
| User utility | Track helpful ratings and top review reasons; assess adoption after two weeks | Feedback and qualitative agent interviews |
| Performance and cost | Agree p95 latency and cost per successful answer for target workload | Model-specific load test, token/provider usage, infrastructure and human-review cost |
| Escalation | High-impact or ambiguous questions must have a documented manual escalation | SME acceptance and escalation drills |

Define baseline search time and query mix before launch. Estimated minutes saved = (baseline median task time - observed pilot median task time) × comparable successful tasks. Do not multiply a toy benchmark by a hypothetical workforce and present it as realized ROI.

## 4. Roadmap and release gates

| Phase | Deliverable | Exit criterion |
|---|---|---|
| **Now — governed local pilot** | Workspace-scoped data stores; reader/curator/admin; active revision catalog; citation metadata; audit, feedback; tested API/UI; offline and semantic backends | Reproduce acceptance scenario and unit/integration CI; documented limitations |
| **Phase 1 — controlled client pilot** | Client discovery, single workload, OIDC/SSO, approval workflow, data classification, actual held-out evaluation, incident escalation, model/provider assessment | Security and privacy sign-off; sponsor accepts quality, scope, budget, and operational owner |
| **Phase 2 — production hardening** | Managed identity and secret rotation, authorization per document, isolated service/database deployment, TLS/gateway rate limits, scanning/DLP, encrypted storage/backups, retention, telemetry, SLOs, disaster recovery | Independent penetration test, recovery drill, access reviews, load/cost tests, release and rollback approval |
| **Phase 3 — enterprise adoption** | Authorized connectors (SharePoint/wiki/ticket knowledge), incremental sync, graph/hybrid retrieval and reranking, multilingual support, tenant deployment templates, domain-specific semantic evaluation | Expansion approved per client; access, quality, cost and support measured per connector/workspace |
| **Future — bounded agentic workflows** | Retrieval-grounded ticket drafting or escalation recommendation with human approval, action-scoped identities, tool allowlists and idempotency | Threat model and end-to-end action audit; no autonomous high-impact actions without sign-off |

## 5. Proposed AWS adoption path (not deployed)

The local system keeps its ingestion, retrieval and generation contracts modular. A future architecture can evaluate a client-approved AWS account/network, private application service (containerized FastAPI; separate UI), identity federation with existing enterprise IdP, object storage for governed original documents, managed vector search/database, customer-approved Amazon Bedrock model integration, KMS-managed encryption policies, centralized logs/metrics, security monitoring and controlled CI/CD. AWS service choices, regions, model availability, costs, networking, IAM and retention must be validated for each client.

For clients requiring strict isolation, use distinct accounts or tenant-specific services/data stores rather than relying solely on application-level workspace permissions. The current local token policy, directory separation and hardened local request controls are not equivalent to that boundary.

## 6. Explicit boundaries

- This is a local pilot, not a deployed customer system, certified security product, or contracted SLA.
- Identity uses locally generated high-entropy bearer tokens and a server-side hash policy. It is not SSO; the operator must protect, rotate and revoke tokens and restrict file/system access.
- Workspace isolation is enforced in the application and storage paths. Users within a workspace can see its published documents; individual-document ACLs are future work.
- Catalog and vector persistence are coordinated through active revisions under a per-workspace process lock. Use one API worker; v2.1 also acquires an exclusive writer lock in hardened mode. Future multi-worker operation needs transactional coordination, fencing and an external durable job system.
- The audit log is durable but not tamper-proof, has no automatic retention schedule, and intentionally omits prompt/answer bodies. Full content review requires a client-approved consent, DLP, access and retention policy.
- Physical deletion is attempted and retryable; backup retention, secure erasure, snapshots and legal holds require separate infrastructure controls.
- Citation checks validate labels, not claim-level entailment. Responsible human review remains essential; no prompt filter is a security perimeter.
- Benchmark latency is local and synthetic; no live client ROI, external penetration test, production workload or AWS deployment is claimed.

See the [security and operations runbook](security_and_operations.md) and [architecture](architecture.md) for implementation boundaries.
