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
