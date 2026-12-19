"""Public demo entrypoint. Launch from the repository root using Streamlit."""
import os
from pathlib import Path
import sys
from time import monotonic

# Use an explicit offline profile, regardless of local .env defaults.
os.environ["RETRIEVAL_BACKEND"] = "sqlite-hash"
os.environ["GENERATION_MODE"] = "extractive"
os.environ["MAX_DISTANCE"] = "0.82"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import streamlit as st

from app.guardrails import redact_sensitive
from public_demo.engine import DemoBusy, EXAMPLES, MAX_QUESTION, PublicDemo, WORKSPACES

st.set_page_config(page_title="Enterprise Knowledge Assistant", page_icon="📚", layout="wide")
st.markdown("""
<style>
.block-container { max-width:1150px; padding-top:2rem; }
[data-testid="stSidebar"] { border-right:1px solid #d9e1eb; }
[data-testid="stMetric"] { border:1px solid #d9e1eb; border-radius:12px; padding:12px 16px; }
[data-testid="stExpander"] { border-radius:10px; }
</style>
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

if "history" not in st.session_state:
    st.session_state.history = []
if "request_times" not in st.session_state:
    st.session_state.request_times = []

with st.sidebar:
    st.subheader("Knowledge workspace")
    name = st.radio("Fictional client", list(WORKSPACES), key="workspace", on_change=clear_chat)
    st.caption("Switching clients clears the conversation and changes the actual indexed workspace.")
    st.button("Clear conversation", on_click=clear_chat, use_container_width=True)
    st.divider()
    st.markdown("**Public demonstration**")
    st.write("Read-only fictional policies. No account or API key required.")
    st.caption("SQLite retrieval · Extractive answers · Source citations")
    st.caption("Not a live LLM or an authenticated client tenant.")
    st.link_button("Source repository", "https://github.com/vansh-oberoi/Enterprise-GenAI-Knowledge-Assistant")
    st.link_button("Technical report", "https://github.com/vansh-oberoi/Enterprise-GenAI-Knowledge-Assistant/blob/main/docs/Project_6_Technical_Report.pdf")

st.title("Enterprise Knowledge Assistant")
st.caption(f"North Star Project 6  /  Vansh Oberoi  /  Client {name}")
st.info("Explore an isolated fictional knowledge base, inspect supporting documents, and test how the assistant handles unsupported questions. Please do not enter confidential or personal information.", icon="ℹ️")

docs = demo.documents(name)
a,b,c = st.columns(3)
a.metric("Active documents", len(docs))
b.metric("Indexed evidence chunks", sum(d["chunks"] for d in docs))
c.metric("Workspace", name)

chat_tab, library_tab, methodology_tab = st.tabs(["Ask knowledge", "Knowledge library", "How it works"])

def submit(question):
    question = question.strip()
    if not question or len(question) > MAX_QUESTION:
        st.warning("Enter a non-empty question of at most 600 characters.")
        return
    now = monotonic()
    st.session_state.request_times = [t for t in st.session_state.request_times if now - t < 60]
    if len(st.session_state.request_times) >= 10:
        st.warning("Please wait a minute before sending more questions.")
        return
    st.session_state.request_times.append(now)
    try:
        result = demo.ask(name, question)
    except (DemoBusy, ValueError) as exc:
        st.warning(str(exc))
        return
    except Exception:
        st.error("The request could not be completed. Try again later.")
        return
    st.session_state.history = (st.session_state.history + [
        {"question": redact_sensitive(question), "result": result}
    ])[-12:]

with chat_tab:
    st.subheader("Ask a policy or service question")
    with st.expander("Try sample questions", expanded=not st.session_state.history):
        choices = st.columns(2)
        for idx, question in enumerate(EXAMPLES):
            if choices[idx % 2].button(question, key=f"example_{idx}", use_container_width=True):
                submit(question)
    question = st.chat_input("Ask about HR, service SLAs, travel or security", max_chars=MAX_QUESTION)
    if question:
        submit(question)
    for item in st.session_state.history:
        with st.chat_message("user"):
            st.text(item["question"])
        result = item["result"]
        with st.chat_message("assistant"):
            if result["status"] == "answered":
                st.success("Evidence-backed extract")
                st.text(result["answer"])
            elif result["status"] == "blocked":
                st.warning("Request blocked by the demonstration's safety rules.")
                st.text(result["answer"])
            else:
                st.info("Insufficient evidence")
                st.text(result["answer"])
            for source in result["sources"]:
                loc = f" · page {source['page']}" if source.get("page") else f" · row {source['row']}" if source.get("row") else ""
                with st.expander(f"{source['citation']} · {source['source']}{loc} · v{source.get('version', 1)}"):
                    st.text(source["excerpt"])
                    st.caption(f"Lexical distance: {source['distance']:.3f} (lower is closer; not a confidence score)")
with library_tab:
    st.subheader(f"Client {name} · active documents")
    st.caption("Only the selected workspace's seeded, active revisions are searchable. No public write access.")
    st.dataframe(docs, hide_index=True, use_container_width=True)
    st.write("The other fictional workspace has a different incident response SLA; switch clients and ask the same question to compare.")
with methodology_tab:
    st.subheader("Read-only demonstration architecture")
    st.markdown("**Question → workspace scope check → active-document retrieval → evidence selection → citations or refusal.**")
    st.write("The hosted demo runs the repository's actual SQLite retrieval and conservative extractive grounding code. It does not call an LLM or persist visitor conversations or question text in an audit log.")
    st.write("The complete repository also includes FastAPI, role enforcement, controlled publishing, revision lifecycle, audit events, optional semantic retrieval and an LLM provider adapter. Client deployment needs private identities, approved storage and independent evaluation.")
    st.link_button("View tested scenarios", "https://github.com/vansh-oberoi/Enterprise-GenAI-Knowledge-Assistant/blob/main/docs/challenge_evaluation.md")
