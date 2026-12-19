# Enterprise GenAI Knowledge Assistant

Incedo NorthStar, January 2027 — Project 6  
Vansh Oberoi | Individual project | v2.1

I started with a fairly practical problem: if an employee needs to check a company policy or a client procedure, how can they find the answer quickly and verify where it came from?

Retrieval-augmented generation (RAG) is a good starting point, but in a service-desk setting, two clients might have different SLAs for the same incident. Policies also change over time. I wanted the assistant to account for both of these situations. The application is currently a working local pilot that could be adapted for a real client.

[Live application](https://enterprise-knowledge-assistant-vansh.streamlit.app/) · [Technical report (PDF)](docs/Project_6_Technical_Report.pdf) · [Demo walkthrough](docs/demo.md) · [Evaluation results](docs/evaluation.md) · [Client pilot and roadmap](docs/client_pilot.md)

## Try the hosted demonstration

The [public app](https://enterprise-knowledge-assistant-vansh.streamlit.app/) is a read-only, model-free way to explore the project. It includes two fictional workspaces, cited policy answers, a searchable library with downloadable sample files, and a live six-check verification panel. Switch Alpha and Beta to compare their public demo incident response SLAs (30 and 90 minutes). The deployment is intentionally separate from the governed pilot below, which has a different test scenario and lifecycle.

A public-demo regression replay improved from 18/35 to 35/35 cases after grounding and input handling changes; a separate 15-question check initially passed 14/15, then passed 15/15 on replay after a targeted encryption-policy grounding fix. See [deployment and verification notes](docs/public_demo.md) and the [recorded results](eval/results/public_demo_after.json). These are small fictional-corpus checks, not guarantees of general accuracy or security.

## A small example

To test the client-specific behavior, I used two fictional workspaces, Alpha and Beta. Both contain a file named `incident_sla.txt`, but their incident response policies are different.

| Operation | Alpha | Beta |
|---|---|---|
| Ask for the incident response SLA | 15 minutes | 90 minutes |
| Alpha publishes an updated policy | 45 minutes | 90 minutes |
| Alpha retires the policy | Insufficient evidence | 90 minutes |

A reader can ask questions but cannot publish or retire documents. Curators can manage the knowledge library, while administrators can also inspect operations and audit activity. Each request is assigned to a workspace by the backend using the user's token; the caller cannot simply request another client's workspace.

The full sequence is covered by the recorded [two-client HTTP acceptance test](eval/results/workspace_pilot.json).

## How it works

The ingestion layer supports text-based PDFs, DOCX files, TXT, Markdown and CSV. It extracts text and tables, masks some common sensitive-data patterns, splits the text into chunks and keeps page or row information for citations.

Sentence Transformers and ChromaDB handle semantic retrieval using cosine distance. The language model receives the relevant excerpts, and the user can inspect the sources behind its answer. A new document revision becomes active only after indexing succeeds. Retired revisions are excluded from search, and uploading an identical file is a no-op.

```mermaid
flowchart LR
    A[Documents] --> B[Parse, redact and chunk]
    B --> C[Embeddings and index]
    C --> D[Active document versions]
    E[User question] --> F[Check workspace and permissions]
    F --> G[Retrieve relevant evidence]
    D --> G
    G --> H[Build context]
    H --> I[LLM or extractive answer]
    I --> J[Validate citations]
    J --> K[Answer and source excerpts]
    F --> L[Audit and metrics]
    J --> L
```

The full RAG mode uses a compatible LLM; the offline mode quotes matching evidence without a model. Invalid model citations or transient provider failures can trigger a labelled extractive fallback. If evidence is insufficient, the assistant can refuse to answer.

Stack: FastAPI, Streamlit, SQLite, ChromaDB, Sentence Transformers and an OpenAI-compatible model provider. See the [architecture notes](docs/architecture.md).

## Running the project

### 1. Offline two-client pilot

This is the easiest option for reviewing the project. It does not require a paid API key, Ollama or downloaded model weights. Python 3.11 or 3.12 is recommended.

```bash
git clone https://github.com/vansh-oberoi/Enterprise-GenAI-Knowledge-Assistant.git
cd Enterprise-GenAI-Knowledge-Assistant

python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-demo.txt
python -m demo.bootstrap_pilot
```

The bootstrap command creates two local files under `.local/pilot/`: a workspace policy containing token hashes and a private file containing the actual tokens. Keep both files private. If credentials already exist, reuse them rather than running the bootstrap command again.

Start the API in the first terminal:

```bash
DEPLOYMENT_PROFILE=hardened WORKSPACE_POLICY_FILE=.local/pilot/workspace-policy.json \
RETRIEVAL_BACKEND=sqlite-hash GENERATION_MODE=extractive MAX_DISTANCE=0.82 \
CHROMA_DIR=./chroma_db/governed-pilot \
python -m uvicorn app.api:app --host 127.0.0.1 --port 8000 --workers 1 --no-access-log
```

In a second terminal, activate the same virtual environment and start the UI:

```bash
source .venv/bin/activate
python -m streamlit run app/ui.py --server.address 127.0.0.1
```

Open [http://localhost:8501](http://localhost:8501). Use a token from `.local/pilot/workspace-tokens.json` to connect to a workspace.

- `alpha-curator`: publish fictional or authorized test documents and manage revisions.
- `alpha-reader` or `beta-reader`: ask questions, inspect citations and submit feedback.
- `alpha-admin` or `beta-admin`: manage knowledge and view workspace operations and audit records.

To populate a fresh client index with the two-client test scenario, run the following in another terminal with the virtual environment active:

```bash
python -m demo.run_pilot --output eval/results/my_workspace_pilot.json
python -m demo.run_ui_smoke --output eval/results/my_ui_pilot.txt
```

The test deliberately publishes, updates and retires Alpha's policy and leaves Beta's policy active. Use a fresh isolated index each time. Once the tests finish, connect as `beta-reader` and ask: **What is the incident response SLA?**

The offline backend uses hashed lexical vectors in SQLite and returns extractive answers. No semantic model or LLM is used in this mode.

### 2. Semantic RAG with Ollama

Install [Ollama](https://ollama.com/download), then install the full Python dependencies and download the default language model:

```bash
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env  # first-time setup only
ollama pull qwen2.5:3b
```

The defaults are `all-MiniLM-L6-v2` embeddings and Qwen 2.5 3B through Ollama. The embedding model downloads on first use; model and provider settings live in `.env`.

With Ollama running, start the API and UI in separate terminals. The default single-workspace demo can be launched with:

```bash
RETRIEVAL_BACKEND=chroma GENERATION_MODE=llm MAX_DISTANCE=0.80 \
CHROMA_DIR=./chroma_db/semantic-demo \
python -m uvicorn app.api:app --host 127.0.0.1 --port 8000
```

```bash
python -m streamlit run app/ui.py --server.address 127.0.0.1
```

To run the semantic backend with workspace access controls, also set `WORKSPACE_POLICY_FILE=.local/pilot/workspace-policy.json` in the API environment after bootstrapping the credentials. Use a separate index and re-index the documents when switching backends.

Open **Knowledge library** and select **Load fictional demo documents**. Some questions to try:

- What is the annual leave allowance?
- What is the response SLA for an account lockout?
- Who approves domestic travel?
- What is the cafeteria lunch menu? (Not covered by the sample documents.)

You can also use the semantic retrieval backend without an LLM by setting `GENERATION_MODE=extractive`.

<details>
<summary>Experimental CPU model provider or Docker setup</summary>

There is also an experimental CPU-only Transformers provider (with the full requirements installed):

```bash
python -m uvicorn demo.transformers_provider:app --host 127.0.0.1 --port 8001
```

Set `LLM_BASE_URL=http://127.0.0.1:8001/v1`, `LLM_API_KEY=local-demo`, `LLM_MODEL=Qwen/Qwen2.5-0.5B-Instruct` and `GENERATION_MODE=llm` before launching the API. It downloads the model on first request and caps deterministic output at 128 tokens.

A Dockerfile and Compose configuration are also included for the offline pilot. After generating the pilot credentials, on macOS or Linux with Docker installed:

```bash
mkdir -p -m 700 .local/container-data
chmod 700 .local/container-data
PILOT_UID=$(id -u) PILOT_GID=$(id -g) docker compose up --build
```

The API and UI are bound to localhost, and Compose runs the API in hardened mode. A dedicated GitHub Actions job builds both services and checks API readiness, UI health and the two-client scenario. Docker was not available in my local evaluation environment; see [CI runs](https://github.com/vansh-oberoi/Enterprise-GenAI-Knowledge-Assistant/actions) for the actual container result. See the [operations runbook](docs/security_and_operations.md) for configuration details.

</details>

## Using the API

The interactive API reference is available at [http://localhost:8000/docs](http://localhost:8000/docs) in demo mode. The hardened profile disables public API documentation routes.

| Endpoint | Purpose |
|---|---|
| `GET /health`, `GET /ready`, `GET /me` | Liveness, readiness and current identity |
| `POST /ingest` | Upload and index documents |
| `POST /retrieve`, `POST /query` | Retrieve evidence or answer a question |
| `GET /documents`, `GET /documents/{id}/versions` | Document inventory and version history |
| `DELETE /documents/{id}` | Retire a document |
| `POST /feedback` | Rate one's own answer |
| `GET /metrics`, `GET /audit` | Operational counters and scoped audit records |
| `POST /maintenance/purge` | Retry cleanup of inactive revisions |

In governed mode, all business endpoints (except public liveness/readiness probes) require the assigned `X-API-Token` header, and permissions are checked on the server. For example, after publishing a policy to Beta:

```bash
TOKEN=$(python -c 'import json; print(json.load(open(".local/pilot/workspace-tokens.json"))["beta-reader"])')
curl -s http://localhost:8000/query \
  -H "X-API-Token: $TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"question":"What is the incident response SLA?","top_k":5}'
unset TOKEN
```

Responses include a status such as `answered`, `insufficient_evidence`, `blocked` or `invalid_citation`, a request ID in the response headers, and an `answer_method` indicating whether the answer came from the model or an extractive path. Missing or invalid citations are checked before returning an answer.

## Public demonstration

The [live Streamlit application](https://enterprise-knowledge-assistant-vansh.streamlit.app/) runs the existing Python retrieval and grounding engine on read-only fictional client workspaces. It is hosted on Streamlit Community Cloud and does not call a live model or accept public uploads. The governed FastAPI and Streamlit client pilot remains a separate deployment.

## Testing and results

| Check | Recorded result |
|---|---:|
| Automated regression tests | 59/59 passed |
| Offline RAG benchmark | 26/26 passed |
| Two-client HTTP acceptance scenarios | 19/19 passed |
| Streamlit UI smoke test | Passed |
| Hardened Docker Compose two-client pilot | 19/19 passed |

Verified on the [post-hardening CI run](https://github.com/vansh-oberoi/Enterprise-GenAI-Knowledge-Assistant/actions/runs/50465855339). The PDF reports historical v2.1 measurements; subsequent diagnostics and their raw records are kept separately.

The 26-case benchmark contains 20 answerable questions, four questions without supporting information and two direct prompt-override attempts. These are fictional documents and fixed development cases, not an independent estimate of real-world accuracy.

I also ran a [separate challenge evaluation](docs/challenge_evaluation.md) using unfamiliar synthetic documents. The original release passed 48 of 66 new checks; narrow CSV and extractive-scope fixes raised that to 59 of 66. A further engineering pass added 77 checks across three new synthetic corpora: 34 passed before the changes and all 77 passed afterward. The original 26-case direct-core replay still passed, and the earlier challenges replayed at 63/66. The remaining failures and intermediate results are documented. These were development diagnostics, not live-model benchmarks or independent production accuracy estimates.

An earlier MiniLM/Qwen 0.5B CPU experiment passed 26/26 cases: 10 of 20 answerable cases passed with model-generated answers and 10 with the labelled extractive fallback. The default Ollama 3B model was not evaluated. The Version 2 pilot uses offline retrieval and extraction; only the separate Chroma storage test uses real Chroma with a deterministic test encoder.

To run the same isolated checks used by GitHub Actions (macOS/Linux):

```bash
python -m pip install -r requirements-test.txt
python -m pytest -q
bash demo/ci_http_checks.sh local_demo
bash demo/ci_http_checks.sh governed
```

The scripts start fresh local APIs on separate ports, verify liveness, readiness and the expected profile, and shut down their servers when finished. The governed scenario now runs in hardened mode. See the [latest CI runs](https://github.com/vansh-oberoi/Enterprise-GenAI-Knowledge-Assistant/actions), [evaluation methodology](docs/evaluation.md) and [raw results](eval/results).

## Deployment hardening

I added a separate hardened profile so that a client demonstration cannot silently fall back to unauthenticated local operation. The API requires a valid workspace policy and private writable storage at startup. A file lock prevents two hardened API processes from writing to the same data directory at once. Use one worker and do not run a demo process against that directory.

The service also enforces request byte limits (including streamed bodies), per-identity request quotas, concurrent-request capacity, document extraction limits and workspace corpus limits. Malformed documents are rejected before publication. Readiness checks verify the identity policy and storage; they do not claim that a model provider is online. Validation responses avoid echoing submitted input.

The hardened profile uses owner-only storage permissions on POSIX, disables public documentation routes and returns non-cacheable responses. A cold backup/restore test verifies document versions, scoped retrieval and audit history. The [operations runbook](docs/security_and_operations.md) gives the limits, recovery steps and deployment boundaries.

Version 2.1 was tested against a simulated local OpenAI-compatible provider using the real SDK, including invalid citations and an HTTP 503 outage. This verifies the integration and fallback path, not the accuracy of a live model. Actual model measurements remain the earlier experiments.

## Where I would take it next

I would start with a controlled trial involving one client team and approved documents. A subject-matter expert could review the answers and citations, while the team measures how much time employees spend looking for information before and after adoption.

Before wider deployment, the main changes would be SSO, document-level access control, TLS and gateway quotas, encrypted storage, retention, external monitoring and independent security testing. AWS and Bedrock are possible deployment options. I'd also like to improve scanned PDF support, hybrid retrieval, semantic conflict handling and independent evaluation on unseen questions. Integration with service desks could follow, with human approval for actions that change operational systems.

The [client pilot charter](docs/client_pilot.md) discusses these steps and proposed acceptance criteria in more detail.

## A few things to keep in mind

This is a local, single-worker pilot. Workspace controls, redaction and prompt-attack checks do not replace a production security review. The model-response path checks citation IDs and conservative lexical evidence support, including numeric values, units, negation and subject association. This does not establish semantic truth or exhaustive entailment. Chat history is displayed in the UI, but retrieval is still question-by-question. Structured CSV rows can be searched; this is not a reliable engine for exact SQL-style calculations.

The application binds to localhost by default. Use only authorized, non-sensitive documents, and never commit tokens, `.env` files, uploaded private documents or persistent vector data.

See the [security and operations notes](docs/security_and_operations.md) for the deployment and privacy considerations.

