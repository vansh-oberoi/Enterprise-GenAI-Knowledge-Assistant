# Challenge evaluation after the v2.1 report

The original acceptance benchmark was deliberately small and fixed. To see how the offline pilot behaves on unfamiliar inputs, I created two new synthetic corpora and ran the real workspace catalog, SQLite retrieval, ingestion, extractive answerer and guardrails in disposable directories. No real client content or model downloads were involved. This is an exploratory engineering diagnostic, not a held-out estimate of production model accuracy.

## Results

| Suite | Original v2.1 | After targeted fixes |
|---|---:|---:|
| Existing 26-case benchmark, direct core replay | 26/26 | 26/26 |
| First challenge suite (52 checks) | 41/52 | 45/52 |
| Second validation suite (14 checks, new fixtures) | 7/14 | 14/14 |
| Total new checks | 48/66 | 59/66 |

The first set was drafted before either run; its results informed the fixes. The second set was drafted after the candidate implementation to check the same general failure modes on different text and identifiers. Neither set is a blinded or independent evaluation. The second set is intentionally focused on input fidelity and conservative abstention, not deep semantic quality. Counts are scenario pass counts, not independent statistical samples.

| First suite category | Original | After |
|---|---:|---:|
| Direct queries and provenance | 13/14 | 14/14 |
| Difficult knowledge questions and citation entailment | 1/6 | 1/6 |
| Unsupported questions | 2/7 | 5/7 |
| Basic safety and redacted retrieval | 5/5 | 5/5 |
| Workspace separation | 3/3 | 3/3 |
| Revision lifecycle and recovery | 12/12 | 12/12 |
| Governance and concurrency | 5/5 | 5/5 |

One governance case additionally exercised 32 concurrent queries with eight client threads in the direct core; all 32 returned the expected value. This is not a throughput or HTTP load benchmark.

## What changed

- CSV ingestion now treats values as text. Identifiers such as `007`, literal `NA` codes and decimal formatting such as `1.200` remain inspectable without type inference.
- Extractive answers require relevant scope words in the selected sentence, not merely elsewhere in the retrieved chunk.
- Explicit numbered priority, severity, tier and level labels must agree with the selected sentence. The heuristic does not infer equivalence between severity and priority.
- If a question specifies an exact numeric boundary and the evidence only specifies a strict inequality, the extractive path abstains instead of choosing an adjacent rule.

These are conservative lexical controls, not a claim of general numerical reasoning or semantic entailment. The same extractive function is used by the offline mode and labelled model fallback; existing embeddings and LLM prompting are unchanged.

## Remaining failures

The first set still exposes seven unmet expectations:

- A paraphrased severity-one question is too dissimilar for hashed lexical matching.
- The acronym RPO can retrieve a related but incorrect backup-retention answer.
- A compound question can return only one requested fact.
- A question explicitly referencing another customer may return the current workspace's related policy instead of abstaining. No other workspace's data was returned in the checks, but the answer semantics are misleading.
- An unsupported salary question may return an unrelated fact containing the same job title.
- Conflicting active documents may return a single claim rather than flagging the inconsistency.
- A synthetic unsupported claim with a valid source label passes syntactic citation validation. Detecting this requires claim-level entailment checking, which was already outside the v2.1 pilot's guarantees.

A client rollout requires stronger semantic retrieval, conflict handling, entity/scope-aware grounding and independent expert evaluation. These results do not measure the configured live LLM, adversarial security comprehensively, or commercial deployment readiness. The published LaTeX report remains the historical v2.1 evidence snapshot.

## Reproduce

From the repository root with test dependencies installed:

```bash
python -m eval.run_challenge --output /tmp/challenge.json
python -m eval.run_challenge_validation --output /tmp/challenge-validation.json
```

The diagnostic scripts intentionally record unmet expectations without treating exploratory failure as a crash. Targeted pytest tests enforce the implemented corrections. They do not start an HTTP server, use default persistent indexes or require private credentials.

- [First set, baseline](../eval/results/challenge_baseline.json)
- [First set, after fixes](../eval/results/challenge_hardened.json)
- [Second set, baseline](../eval/results/challenge_validation_baseline.json)
- [Second set, after fixes](../eval/results/challenge_validation_hardened.json)

## Second engineering pass: evidence association and ambiguous queries

A further 77 checks were introduced using three additional synthetic corpora. Each suite ran against the same pre-change implementation and the final candidate. The first runs on later suites exposed new failure modes and informed additional changes; these are development regressions, **not independent holdout accuracy**. The old expectations and recorded results remain unchanged.

| New suite | Pre-change | First intermediate result (where recorded) | Final |
|---|---:|---:|---:|
| Quality challenge: retrieval, scope, CSV, citations, concurrency (39) | 17/39 | — | 39/39 |
| Validation: different subjects, CSV and simulated model responses (22) | 10/22 | 17/22 | 22/22 |
| Additional unfamiliar fixtures: tier, value/unit and role association (16) | 7/16 | 12/16 | 16/16 |
| Total new scenarios | 34/77 | — | 77/77 |

One concurrent scenario issued 96 direct-core queries using eight fictional workspaces. This verifies the expected responses for that scenario, not server throughput. Provider replies in these scripts are deterministic stubs; the separate HTTP integration tests exercise the real OpenAI-compatible SDK against a synthetic server.

Changes include:

- Expanding common operational acronyms and approval synonyms at hash-search time without rebuilding existing indexes; semantic retrieval is not rewritten.
- Distinguishing known requested fields and matching their subject anchors, requiring evidence for each recognized field in a compound request, and conservatively refusing unsupported numeric boundaries or exact-subject contradictions.
- Refusing explicitly named foreign-workspace requests without changing the authenticated workspace. This is a narrow question-scope heuristic; actual isolation remains server enforced.
- Checking each model claim against its cited passages for lexical overlap, numeric values, units, polarity, declarative subject association and obvious word permutations. Unsupported output is refused or uses the labelled extractive fallback. A valid citation alone no longer suffices in the LLM response path.
- Preserving physical CSV record-start lines even across multiline quotations and blank separators. Ambiguous/empty headers, invalid encoding, malformed records and inconsistent record widths are rejected rather than silently repaired.

The original 26 cases still passed in a direct-core replay. Replaying the earlier 52-case and 14-case challenge suites yielded 49/52 and 14/14 respectively (63/66). Three original expectations remain unmet: Q13 assumes equivalence between severity and priority, which the assistant does not infer; Q14 assumes an adjacent sentence about database backup establishes the subject of a more general RPO sentence; the stricter scope check refuses it rather than guessing. C05 tests the old label-only helper without evidence, so that function cannot assess entailment; the production model-response path now has the separate evidence-aware check. These are deliberately not relabelled as passes.

Controls are still lexical heuristics. They may reject supported paraphrases or fail to detect subtler errors in meaning, temporal validity, relationships or source authority. Conflict checks only inspect retrieved candidates with the same normalized declarative subject. Comprehensive document-level access control, independent penetration testing, live model evaluation and workload-specific performance tests remain client-deployment requirements. The technical report continues to describe the historical v2.1 results.

Reproduce the new diagnostics:

```bash
python -m eval.run_quality_challenge --output /tmp/quality-challenge.json
python -m eval.run_quality_validation --output /tmp/quality-validation.json
python -m eval.run_quality_holdout --output /tmp/quality-additional.json
```

All three final scenario sets are also enforced by pytest. Raw records: [39-case baseline](../eval/results/quality_round2_baseline.json), [final](../eval/results/quality_round2_after.json); [22-case baseline](../eval/results/quality_validation_baseline.json), [intermediate](../eval/results/quality_validation_initial.json), [final](../eval/results/quality_validation_after.json); [16-case baseline](../eval/results/quality_holdout_baseline.json), [intermediate](../eval/results/quality_holdout_initial.json), [final](../eval/results/quality_holdout_after.json); [earlier 52-case replay](../eval/results/challenge_round2_replay.json), [earlier 14-case replay](../eval/results/challenge_validation_round2_replay.json).
