# Architecture and design notes

## Project objective

Create a local-first, source-grounded enterprise document assistant implementing Incedo NorthStar Project 6. The assistant reduces knowledge search friction by retrieving evidence before generation. Its design prioritizes traceable answers and observable failure modes over unrestricted chat.

## Components and flow

| Component | Implementation | Responsibility |
|---|---|---|
| UI | Streamlit, `app/ui.py` | Document upload, Q&A, inspect evidence, metrics |
| API | FastAPI, `app/api.py` | Input validation, token option, endpoints, request IDs |
| Ingestion | `app/ingestion.py` | Extract formats, normalize PDF wraps, preserve provenance, chunk |
| Safety | `app/guardrails.py` | Detect common override patterns, mask selected sensitive patterns, check citation labels |
| Knowledge store | `app/retrieval.py` | Normalize Sentence Transformer embeddings, ChromaDB persistence, cosine top-k |
| Offline store | SQLite + hashed lexical vectors | Deterministic lightweight baseline; not semantic search |
| Orchestration | `app/service.py` | Ingest, retrieval filters, bounded context, output validation and metrics |
| Generation | `app/generation.py` | Evidence-only prompt via OpenAI-compatible API; optional extractive baseline |
| Evaluation | `eval/run_benchmark.py` | Retrieval/answer/guardrail proxies, raw case-level outputs |

### Ingestion path

1. Validate supported format and upload count/size. Extract PDF pages, DOCX paragraphs and tables, text, Markdown, and structured CSV rows.
2. Normalize text-block wrapping, mask supported sensitive patterns before chunking, and retain source/file/page/table/row/offset metadata.
3. Divide units into configurable character windows with overlap. Stable chunk IDs include the unit index and location. Filter common malicious instruction patterns before storing.
4. Encode text as L2-normalized dense vectors (MiniLM default, 384 dimensions), then persist vectors, text and metadata in ChromaDB. Same-name source replacement removes previous chunks; unsafe/empty uploads leave the prior index unchanged. Chroma replacement is not crash-atomic.

### Query path

1. Validate question length, apply optional API token, detect common direct instruction-override patterns, redact supported sensitive patterns.
2. Embed query, search top-k by cosine distance, drop hits above configured maximum distance, filter suspicious evidence and limit total context characters.
3. Send a compact labelled evidence representation of the question, source IDs, provenance and evidence to the configured LLM. System instructions distinguish data from commands, require a bracketed source prefix using a concise format example, and explicitly require abstention. A configurable generation top-k (default three) reduces distractor evidence. Default low temperature (0.1) and output token limit reduce variability/cost.
4. Reject answers without citations or containing out-of-range references; mask supported sensitive patterns. If the model emits invalid or missing citations, a conservative sentence-extractive fallback may return a verbatim matching passage, explicitly marked extractive_fallback. Return only cited excerpts. This is **syntactic citation validation**; semantic entailment is not proven.
5. Capture query and stage latency, error/refusal/block counters, and a request ID in response headers and operational logs.

## Trust boundaries and risk controls

Uploaded documents, user messages, retrieved chunks and model outputs are untrusted. A system prompt and regex filters reduce common failure modes but do not provide comprehensive attack detection or privacy protection. Pattern masking covers email addresses, Luhn-valid card numbers, and common credential assignments. It neither discovers every type of PII nor replaces a policy/DLP system. The shared optional API token is intended for trusted demos; there is no tenant isolation or document authorization. Secrets go in local environment variables; never commit them. The app defaults to localhost.

## Observability

The health endpoint reports the configured retrieval/generation modes (not a live dependency readiness check). Metrics contain counts, mean latency, query errors, refusals, blocks and filtered chunks. Event logs record request ID, route, status and timing; question/answer contents are not intentionally logged. Metrics reset on restart. The benchmark calculates client-side median/p95. Production deployment would require persistent metrics/traces with privacy controls and full dependency readiness checks.

## Deployment options

- Primary: MiniLM + ChromaDB + local Ollama (qwen2.5:3b).
- Alternative: MiniLM + ChromaDB + a configured compatible hosted endpoint or optional local CPU Transformers demo provider.
- Offline: SQLite hashed bag-of-words + extractive generation (no neural model).

Use isolated persistent storage per evaluation. Local CLI and UI are provided; no public cloud deployment is claimed.
