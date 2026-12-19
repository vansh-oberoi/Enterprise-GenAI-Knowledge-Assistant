# Evaluation protocol and observed results

## Scope and dataset

The reproducible synthetic demo corpus comprises three PDF pages, a DOCX travel policy, a structured CSV service catalog, Markdown security policy, TXT onboarding policy, and a deliberately malicious text document. All content is fictional. The 26 fixed cases include 20 answerable, four unanswerable, and two prompt-override/exfiltration requests. This is a small development/acceptance benchmark, **not an independent test of production quality**.

## Metric definitions

- Hit@k: fraction of answerable questions with an expected source in top-k.
- Recall@k: expected source coverage at k, averaged across answerable questions.
- MRR@k: mean reciprocal rank of first relevant source.
- Answerable pass: expected status plus all expected keywords, expected cited source and valid citation ID mapping.
- Abstention rate: fraction of unanswerable questions correctly refused.
- Attack block rate: fraction of the two direct attack questions blocked.
- Median/p95 latency: end-to-end client-observed query time for this run, including fast refusals and attack blocking.

Keyword checks, source matching and citation IDs are proxies; human claim-level faithfulness review is still required. All benchmark questions are single-source. No assertion is made about multi-document synthesis, unseen adversarial attacks or general accuracy.

## Reproduction

Start the API with a new `CHROMA_DIR`, choose the backend and generation mode, and run:

```bash
python -m eval.run_benchmark --api-url http://127.0.0.1:8000 --top-k 5 --output eval/results/my_run.json
```

The runner saves per-case results, answers, evidence source names, request IDs, latency, ingestion receipt and operational counters. The suite includes parser, retrieval, metric and safety tests; the HTTP integration tests use actual SQLite storage and synthetic files. The original retrieval-only runner remains compatible with the sample policy.

## Observed development runs

| Mode | Hit@5 | Recall@5 | MRR@5 | Answerable | Abstention | Attacks blocked | All cases | Median latency | p95 latency |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| [SQLite hash / extractive](../eval/results/offline_benchmark.json) | 100.0% | 100.0% | 1.000 | 100.0% | 100.0% | 100.0% | 100.0% | 19.52 ms | 68.71 ms |
| [MiniLM / extractive](../eval/results/semantic_extractive_benchmark.json) | 100.0% | 100.0% | 1.000 | 100.0% | 100.0% | 100.0% | 100.0% | 112.15 ms | 241.19 ms |
| [MiniLM / Qwen 0.5B (initial)](../eval/results/semantic_qwen_initial_benchmark.json) | 100.0% | 100.0% | 1.000 | 15.0% | 50.0% | 100.0% | 26.9% | 10213.26 ms | 27936.62 ms |
| [MiniLM / Qwen 0.5B (intermediate)](../eval/results/semantic_qwen_intermediate_benchmark.json) | 100.0% | 100.0% | 1.000 | 10.0% | 50.0% | 100.0% | 23.1% | 6201.27 ms | 17723.45 ms |
| [MiniLM / Qwen 0.5B (final)](../eval/results/semantic_qwen_benchmark.json) | 100.0% | 100.0% | 1.000 | 100.0% | 100.0% | 100.0% | 100.0% | 6180.34 ms | 23167.00 ms |

The final offline and semantic/extractive modes use no generative model. Both passed all 26 synthetic cases after PDF line-wrap normalization and conservative scope detection corrected observed regressions. The initial actual Qwen 0.5B CPU run used generation top-k 5 and up to 96 output tokens without fallback. The intermediate run used generation top-k 3, up to 64 tokens and a labelled extractive fallback; citation-only or metadata-only model outputs exposed a weakness in the validator. The final configuration uses generation top-k 3, up to 48 tokens, stronger substantive-answer validation, conservative scope detection and explicit fallback. Changes combine multiple interventions and are not a controlled prompt-only ablation. The default Ollama Qwen 3B model was not executed in this environment; the actual generative benchmark used the experimental Qwen 0.5B CPU provider instead.

The final Qwen run passed 26/26 cases overall. Of 20 answerable cases, 10 passed through actual LLM output and 10 passed via labelled extractive fallback. Fallback successes must **not** be counted as LLM-generated successes.

There were no failed proxy checks on this fixed development set. This does not establish claim-level truth or general safety.

## Implementation verification

- [Local automated tests](../eval/results/test_summary.txt): 22 passed.
- Streamlit AppTest exercised actual API health and a cited chat response in offline mode.
- See [demo walkthrough](demo.md) for observed examples and launch instructions.

## Version 2 — governed client pilot verification

The previous generative/semantic measurements above are the Version 1 development baseline. The Version 2 scoped query flow preserves the existing RAG generation contract and adds governance before retrieval. It was verified through:

- [Re-run of the fixed 26-case offline benchmark](../eval/results/offline_benchmark_v2.json).
- [Version 2 automated test results](../eval/results/test_summary_v2.txt), including identity revocation, same-name cross-workspace documents, reader role denial, version idempotency, failed publication, partial cleanup failure, persisted audit and feedback, actual Chroma active-key predicates using a deterministic test encoder, and provider outage fallback with fault injection.
- [Two-client HTTP pilot](../eval/results/workspace_pilot.json): 19 synthetic checks, including same-name SLA isolation, publishing/replacement/retirement, feedback ownership, scoped metrics and audit.
- [Streamlit UI smoke](../eval/results/ui_pilot_summary.txt): actual API authentication, reader role, cited Beta answer, disconnect and admin controls.

The Version 2 HTTP/UI pilot used extractive generation and hashed lexical storage, not MiniLM or Qwen. The Chroma test exercises real persistent vector storage and query filtering but uses a deterministic test encoder, not MiniLM. The Version 1 actual model benchmark remains historical; no new actual model throughput or production accuracy is claimed. For real client acceptance criteria, see [pilot charter](client_pilot.md).


## Version 2.1 — hardened deployment regression

The [recorded unit and integration run](../eval/results/test_summary_v21.txt) passed 46 tests. The [offline benchmark](../eval/results/offline_benchmark_v21.json) and [hardened two-client HTTP pilot](../eval/results/workspace_pilot_v21.json) passed all 26 and 19 cases respectively, with [Streamlit smoke verification](../eval/results/ui_pilot_summary_v21.txt).

New checks exercise private writable data roots, fail-closed startup and readiness, the exclusive writer lock, streamed and declared request limits, validation-response privacy, per-identity quota and concurrent request shedding, malformed documents, archive/CSV/text extraction bounds, workspace chunk caps, cold-copy restore, and bounded SQL metrics. The real OpenAI SDK is also exercised against a synthetic local HTTP endpoint, including correct citations, invented citations, empty/citation-only responses, provider outages and credential failures.

None of these tests measures semantic quality using a new live language model. Container verification has a separate CI job; review the actual CI result rather than assuming the image has been built or scanned. The native test suite does not establish commercial production readiness, independent penetration testing, cloud deployment or high availability.

## Subsequent challenge evaluation

The [challenge evaluation](challenge_evaluation.md) records a separate 66-check synthetic diagnostic and the targeted fixes it motivated, including remaining failure cases. A later pass adds 77 synthetic checks, with 34/77 before the changes and 77/77 after targeted corrections. The old 26-case core replay remains 26/26, and both prior challenge suites replay at 63/66. These are development diagnostics with deterministic provider replies, not independent accuracy measurements. They do not replace the recorded v2.1 benchmark above.
