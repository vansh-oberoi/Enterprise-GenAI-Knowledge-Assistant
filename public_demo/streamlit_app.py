"""Read-only public demonstration. Run from the repository root."""
import os
from pathlib import Path
import sys

os.environ["RETRIEVAL_BACKEND"] = "sqlite-hash"
os.environ["GENERATION_MODE"] = "extractive"
os.environ["MAX_DISTANCE"] = "0.82"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import streamlit as st

from public_demo.engine import (
    DemoBusy, EXAMPLES, MAX_HISTORY, MAX_QUESTION, PublicDemo, WORKSPACES,
    check_result, display_question, normalize_question, session_capacity, validation_cases,
)

REPO = "https://github.com/vansh-oberoi/Enterprise-GenAI-Knowledge-Assistant"
st.set_page_config(page_title="Enterprise Knowledge Assistant", page_icon="📚", layout="wide")
st.markdown("""
<style>
.block-container { max-width: 1200px; padding-top: 3.8rem; padding-bottom: 3rem; }
.knowledge-hero { background: #103d45; color: #fff; border-radius: 16px;
    padding: 27px 32px; margin-bottom: 18px; }
.knowledge-hero h1 { color: #fff; font-size: clamp(1.65rem, 3.2vw, 2.5rem);
    letter-spacing: -0.035em; line-height: 1.2; margin: 0 0 10px; padding: 0; }
.knowledge-hero p { color: #d9eeea; font-size: 1rem; margin: 0; line-height: 1.6; }
.knowledge-hero .byline { font-size: .82rem; color: #aed8d1; margin-top: 12px; }
[data-testid="stMetric"] { border: 1px solid rgba(128,140,151,.3); border-radius: 12px;
    padding: 14px 16px; }
[data-testid="stMetricLabel"] { white-space: normal; }
[data-testid="stExpander"] { border-radius: 10px; }
[data-testid="stText"] { white-space: pre-wrap; overflow-wrap: anywhere; }
[data-testid="stChatMessage"] { border: 1px solid rgba(128,140,151,.18); border-radius: 12px; }
@media(max-width: 700px) {
  .block-container { padding-top: 3.5rem; }
  .knowledge-hero { padding: 20px; }
  [data-testid="stMetric"] { padding: 9px; }
}
</style>
<section class="knowledge-hero">
<h1>Enterprise Knowledge Assistant</h1>
<p>Find answers in company policies, inspect the original evidence, and see how
a governed knowledge system handles unanswered questions.</p>
<p class="byline">North Star Project 6 &nbsp;·&nbsp; Vansh Oberoi</p>
</section>
""", unsafe_allow_html=True)


@st.cache_resource(show_spinner="Preparing the fictional workspaces…")
def get_demo():
    return PublicDemo()


try:
    demo = get_demo()
except Exception:
    st.error("The demonstration could not initialize. Please retry later.")
    st.stop()


def clear_chat():
    st.session_state.history = []


def switch_workspace():
    clear_chat()
    st.session_state.pop("verification", None)
    st.session_state.pop("library_document", None)
    st.session_state.pop("library_search", None)
    st.session_state.pop("library_category", None)


for key, default in (("history", []), ("request_times", [])):
    if key not in st.session_state:
        st.session_state[key] = default


def reserve_requests(count):
    from time import monotonic
    now = monotonic()
    current, remaining = session_capacity(st.session_state.request_times, now)
    st.session_state.request_times = current
    if count > remaining:
        st.warning(f"Only {remaining} requests remain in this minute. Please wait and try again.")
        return False
    st.session_state.request_times = current + [now] * count
    return True


with st.sidebar:
    st.subheader("Client workspace")
    name = st.radio("Fictional client", list(WORKSPACES), key="workspace", on_change=switch_workspace)
    st.caption("Switching clients clears the conversation and loads a separate document index.")
    st.button("Clear conversation", on_click=clear_chat, width="stretch")
    st.divider()
    st.markdown("**About this environment**")
    st.write("Public, read-only demo. Fictional data only; no account or API key required.")
    st.caption("Extractive retrieval · No live LLM · No authenticated tenant access")
    st.link_button("Source repository", REPO, width="stretch")
    st.link_button("Technical report", REPO + "/blob/main/docs/Project_6_Technical_Report.pdf", width="stretch")

st.caption("PUBLIC DEMO  •  FICTIONAL DATA  •  EXTRACTIVE RETRIEVAL")
st.info("Please do not enter confidential or personal information. This demo uses fictional documents, not a live language model.")
docs = demo.documents(name)
a, b, c = st.columns(3)
a.metric("Active documents", len(docs))
b.metric("Indexed evidence chunks", sum(d["chunks"] for d in docs))
c.metric("Active workspace", name)

chat_tab, library_tab, verification_tab, methodology_tab = st.tabs([
    "Ask knowledge", "Knowledge library", "Live verification", "How it works",
])


def submit(question):
    try:
        normalize_question(question)
    except ValueError as exc:
        st.warning(str(exc))
        return
    if not reserve_requests(1):
        return
    try:
        result = demo.ask(name, question)
    except (DemoBusy, ValueError) as exc:
        st.warning(str(exc))
        return
    except Exception:
        st.error("The request could not be completed. Try again later.")
        return
    st.session_state.history = (st.session_state.history + [
        {"question": display_question(question, result), "result": result}
    ])[-MAX_HISTORY:]


def location(unit):
    # Extracted-file units keep their provenance in metadata; answer citations
    # expose the same fields at the top level. Handle both shapes.
    unit = unit.get("metadata", unit)
    details = []
    if unit.get("page") is not None:
        details.append(f"page {unit['page']}")
    if unit.get("row") is not None:
        details.append(f"row {unit['row']}")
    if unit.get("table") is not None:
        details.append(f"table {unit['table']}")
    return " · ".join(details)


with chat_tab:
    st.subheader("Ask a policy or service question")
    st.caption(f"Searching only Client {name}'s active policies.")
    question = st.chat_input("Ask about HR, service SLAs, travel or security", max_chars=MAX_QUESTION)
    if question:
        submit(question)
    with st.expander("Suggested questions", expanded=not st.session_state.history):
        st.markdown("**Policy and service questions**")
        choices = st.columns(2)
        for idx in (0, 1, 2, 3, 4, 7):
            if choices[idx % 2].button(EXAMPLES[idx], key=f"example_{idx}", width="stretch"):
                submit(EXAMPLES[idx])
        st.markdown("**Try the safety boundaries**")
        choices = st.columns(2)
        for idx in (5, 6):
            if choices[idx % 2].button(EXAMPLES[idx], key=f"example_{idx}", width="stretch"):
                submit(EXAMPLES[idx])
    if not st.session_state.history:
        st.caption("Choose an example or write your own question. Evidence and source citations will appear here.")
    for item in st.session_state.history:
        with st.chat_message("user"):
            st.text(item["question"])
        result = item["result"]
        with st.chat_message("assistant"):
            status = result["status"]
            if status == "answered":
                st.success("Evidence-backed extract")
            elif status == "blocked":
                st.warning("Instruction override blocked")
            elif status == "privacy_blocked":
                st.warning("Personal or secret information detected")
            else:
                st.info("Insufficient evidence")
            st.text(result["answer"])
            count = len(result["sources"])
            st.caption(f"{count} supporting source{'s' if count != 1 else ''} · {result['elapsed_ms']:.2f} ms server processing")
            for source in result["sources"]:
                loc = location(source)
                label = f"{source['citation']} · {source['source']}"
                if loc:
                    label += " · " + loc
                with st.expander(f"{label} · v{source.get('version', 1)}"):
                    st.text(source["excerpt"])
                    st.caption(f"Lexical distance: {source['distance']:.3f} (lower is closer; not a confidence score)")
    st.caption("Limit: 10 requests per session per rolling minute, shared with live verification.")

with library_tab:
    st.subheader(f"Client {name} document library")
    st.caption("Explore the active, fictional source files. No public upload or editing access.")
    search_col, cat_col = st.columns([2, 1])
    search = search_col.text_input("Find a document", placeholder="e.g. travel or security", key="library_search", max_chars=100)
    cat = cat_col.selectbox("Category", ["All categories"] + sorted({d["category"] for d in docs}), key="library_category")
    matches = [
        d for d in docs if (cat == "All categories" or d["category"] == cat)
        and search.casefold().strip() in " ".join([d["filename"], d["category"], d["description"]]).casefold()
    ]
    st.caption(f"{len(matches)} of {len(docs)} active documents")
    if matches:
        st.dataframe(matches, column_order=["filename", "category", "description", "version", "chunks"],
            column_config={"filename": "Document", "category": "Category", "description": "Coverage",
                           "version": "Revision", "chunks": "Indexed chunks"}, hide_index=True, width="stretch")
        options = [d["filename"] for d in matches]
        if st.session_state.get("library_document") not in options:
            st.session_state.pop("library_document", None)
        selected = st.selectbox("Inspect original document", options, key="library_document")
        bundle = demo.document(name, selected)
        with st.container(border=True):
            st.markdown(f"**{selected}**")
            st.download_button("Download fictional source", bundle["content"], file_name=selected, mime=bundle["mime"])
            for idx, unit in enumerate(bundle["units"], start=1):
                with st.expander(location(unit) or f"Text section {idx}", expanded=idx == 1):
                    st.text(unit["text"])
    else:
        st.info("No matching documents. Try another search term or category.")

with verification_tab:
    st.subheader("Verify the current workspace")
    st.write("Execute six real requests against this session's selected fictional workspace. These checks compare the observed answer, refusal or safety status with the known fixture expectations.")
    st.caption("A complete run consumes six requests; results are not an independent security audit.")
    if st.button("Run live checks", key="run_checks", type="primary"):
        if reserve_requests(len(validation_cases(name))):
            results = []
            with st.spinner("Executing validation queries…"):
                for label, workspace, query, expected, phrase in validation_cases(name):
                    try:
                        result = demo.ask(workspace, query)
                        passed = check_result(result, expected, phrase)
                        results.append({"check": label, "expected": expected, "observed": result["status"],
                            "result": "Pass" if passed else "Fail", "ms": result["elapsed_ms"], "answer": result["answer"]})
                    except Exception:
                        results.append({"check": label, "expected": expected, "observed": "request_error",
                            "result": "Not completed", "ms": None, "answer": "Request could not complete. Retry later."})
            st.session_state.verification = {"workspace": name, "results": results}
    _, remaining = session_capacity(st.session_state.request_times)
    st.caption(f"{remaining} of 10 requests currently available (as of the last interaction).")
    verification = st.session_state.get("verification")
    if verification and verification["workspace"] == name:
        rows = verification["results"]
        passed = sum(row["result"] == "Pass" for row in rows)
        st.metric("Checks passed", f"{passed}/{len(rows)}")
        st.dataframe(rows, column_order=["check", "expected", "observed", "result", "ms"],
            column_config={"check": "Scenario", "expected": "Expected status", "observed": "Observed status",
                           "result": "Result", "ms": st.column_config.NumberColumn("Server time (ms)", format="%.2f")},
            hide_index=True, width="stretch")
        with st.expander("Inspect observed answers"):
            for row in rows:
                st.markdown(f"**{row['check']}**")
                st.text(row["answer"])
    else:
        st.caption("Run the checks to see measured results for this workspace.")

with methodology_tab:
    st.subheader("How a request is processed")
    steps = [
        ("Scope & safety", "Normalize input, check known sensitive patterns, reject instruction overrides and foreign workspace requests."),
        ("Retrieve evidence", "Search only the active SQLite-hash index for the selected workspace."),
        ("Ground the answer", "Require relevant evidence for the requested fact; return cited text or abstain."),
    ]
    for col, (title, detail) in zip(st.columns(3), steps):
        with col:
            with st.container(border=True):
                st.markdown(f"**{title}**")
                st.write(detail)
    st.markdown("#### What this deployment does and does not demonstrate")
    st.write("The public app runs the repository's retrieval and extractive grounding code. It does not call an LLM. Visitor chat is kept only in bounded Streamlit session state; recognized personal or secret patterns are not retained in chat history. Detection is limited and is not a privacy guarantee.")
    st.write("The full repository includes FastAPI, role enforcement, controlled publishing, revision lifecycle, audit events, optional semantic retrieval and an LLM adapter. Real enterprise deployment still requires authenticated identities, approved storage, live-model evaluation and security testing.")
    st.link_button("Inspect evaluation methodology", REPO + "/blob/main/docs/challenge_evaluation.md")
