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
