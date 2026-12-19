# Hosted public demonstration

[Open the live application](https://enterprise-knowledge-assistant-vansh.streamlit.app/). Deployed on Streamlit Community Cloud on 19 December 2026 with Python 3.12. Public sharing was enabled and verified in the hosting UI. Live browser checks confirmed Alpha's 30-minute SLA and Beta's 90-minute SLA, visible source excerpts, conversation reset on workspace changes, insufficient-evidence refusal, and blocking the sample instruction override. The public demo is a read-only demonstration rather than live generative inference.

The public demo is a separate read-only deployment profile, not the production
client API. It calls the same Python retrieval, scope and answer-selection
code and seeds the existing synthetic fixtures into two distinct SQLite
workspaces. There are no model downloads, external inference calls, public
uploads, credentials or private client documents. Workspace selection is
deliberately public, not authentication. Questions are limited to 600
characters, with bounded history, per-session and process-wide rate limits,
and bounded concurrent execution. Data is disposable; the demo does not
write visitors' questions to the workspace audit database.

## Public interface update

The hosted interface now puts free-text questions before guided examples, uses page/row labels in document previews, and shows the remaining session request allowance after each operation. It has a scoped source library
with filtered search and original **fictional** file downloads, and a live
verification tab. The verification tab executes six fixture-based checks
on demand, displaying expected versus observed status, supporting answers
and server-processing time. It shares the rolling ten-request session limit
with chat. Workspace switching resets chat, document selection and
verification results without resetting the request allowance.

The adapter normalizes compatibility Unicode and removes invisible format
characters before checking input. Detected personal/secret patterns are
refused without recording the submitted question in chat history.
These checks are heuristic, not a comprehensive privacy or security system.
Do not supply real personal data, credentials or confidential documents.

### Reproducible test evidence

| Suite | Result |
|---|---:|
| Public demo regression, before changes | 18/35 |
| Same regression, after changes and final replay | 35/35 |
| Additional 15-question evaluation, initial | 14/15 |
| Same additional set, final replay | 15/15 |
| Original offline benchmark replay | 26/26 |
| Existing quality challenge | 39/39 |
| Existing quality validation | 22/22 |
| Existing quality holdout | 16/16 |
| Local pytest suite | 61 passed |

The regression is a development suite, not blind evaluation. The extra
15-question set surfaced a false refusal: "Are employees required to encrypt
customer data?" The corresponding policy exists, but this wording did not
retrieve it above the relevance threshold. A narrow encryption inflection and obligation expansion corrected this
refusal; the same set now passes 15/15 on replay. Additional tests confirm
that questions about unrecorded encryption algorithms, keys, laptop encryption
and costs are still refused. The replay is not an unseen holdout. These results describe synthetic
fixtures, not live LLM generation or external security testing. The JSON
files preserve all expected and observed outcomes.

- [Before](../eval/results/public_demo_before.json)
- [After](../eval/results/public_demo_after.json)
- [Final regression replay](../eval/results/public_demo_regression_replay.json)
- [Additional question set, initial](../eval/results/public_demo_holdout.json)
- [Additional question set, final replay](../eval/results/public_demo_holdout_replay.json)

```bash
python eval/run_public_demo_challenge.py --output /tmp/public-demo-regression.json
python eval/run_public_demo_challenge.py --holdout --output /tmp/public-demo-holdout.json
python -m pytest -q tests/test_public_demo.py
```

The holdout command exits nonzero when an expected answer is not returned.
The UI test exercises workspace switching, searchable document previews,
page/row provenance, personal-data handling, the six live checks, accurate
post-request capacity display, session capacity, and shared
engine concurrency. No new client data is exposed.

## Run locally

From the repository root using Python 3.12:

```bash
python -m pip install -r public_demo/requirements.txt
streamlit run public_demo/streamlit_app.py
```

## Deploy on Streamlit Community Cloud

Use the public GitHub repository `vansh-oberoi/Enterprise-GenAI-Knowledge-Assistant`,
branch `main`, and entry point `public_demo/streamlit_app.py` (Python 3.12).
The entry point's own dependency file avoids installing the larger local
semantic/model stack. No secrets are required. The platform may sleep an idle
app; use the wake-up control if shown.

After deployment, verify the actual public URL from a signed-out browser.
Ask the incident response SLA in Alpha and Beta (30 and 90 minutes),
inspect citations, try the unsupported salary question, and check that the
instruction-override sample is blocked. Verify switching the workspace clears
the conversation. If the hosted URL is not yet verified, do not represent
it as deployed.

## Client deployment boundary

The full governed FastAPI + Streamlit architecture stays available via
the existing Compose and hardened profiles. A paid or privately managed
deployment may use the semantic index and a real model provider. Client SSO,
document-level authorization, secrets management, encrypted storage, external
security validation, privacy and retention controls, model evaluation and
workload capacity planning are separate requirements. The public demo is not a
substitute for those controls.

