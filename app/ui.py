"""Local Streamlit client for the document-grounded FastAPI service."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import ExitStack

import requests
import streamlit as st
from dotenv import load_dotenv
from demo.fixtures import make_fixtures

load_dotenv()
API_URL = os.getenv("ASSISTANT_API_URL", "http://127.0.0.1:8000").rstrip("/")
TOKEN = os.getenv("API_TOKEN", "")
HEADERS = {"X-API-Token": TOKEN} if TOKEN else {}
st.set_page_config(page_title="Enterprise Knowledge Assistant", page_icon="📚", layout="wide")
st.title("Enterprise Knowledge Assistant")
st.caption("Search your indexed documents and receive evidence-backed answers.")
if "messages" not in st.session_state:
    st.session_state.messages = []

def request(method, path, **kwargs):
    response = requests.request(method, API_URL+path, headers=HEADERS, timeout=kwargs.pop("timeout", 180), **kwargs)
    response.raise_for_status()
    return response.json()

def ingest(payload):
    with st.spinner("Extracting, embedding and indexing documents…"):
        try:
            receipt = request("POST", "/ingest", files=payload, timeout=300)
            st.success(f"Indexed {receipt['total_chunks_indexed']} chunks.")
            for file in receipt["files"]:
                st.caption(f"{file['filename']}: {file['chunks_indexed']} indexed • {file['chunks_filtered']} filtered")
                if file.get("warning"):
                    st.warning(file["warning"])
        except requests.RequestException as exc:
            st.error(f"Indexing failed: {exc}")

with st.sidebar:
    st.header("Knowledge library")
    try:
        health = request("GET", "/health", timeout=5)
        st.success("API connected")
        st.caption(f"Retrieval: {health['retrieval_backend']} · Generation: {health['generation_mode']}")
        if health["generation_mode"] == "extractive":
            st.info("Offline extractive demonstration — no language model is used.")
    except requests.RequestException:
        st.error("API unavailable. Start FastAPI first.")
    uploaded = st.file_uploader("Upload documents", type=["pdf","docx","txt","md","csv"], accept_multiple_files=True)
    if st.button("Index documents", type="primary", disabled=not uploaded, use_container_width=True):
        ingest([("files", (f.name, f.getvalue(), f.type or "application/octet-stream")) for f in uploaded])
    if st.button("Load fictional demo documents", use_container_width=True):
        with TemporaryDirectory() as directory, ExitStack() as stack:
            paths = make_fixtures(Path(directory))
            ingest([("files", (p.name, stack.enter_context(p.open("rb")), "application/octet-stream")) for p in paths])
    st.divider()
    top_k = st.slider("Evidence chunks", 1, 10, 5)
    if st.button("Refresh metrics", use_container_width=True):
        try:
            st.session_state.metrics = request("GET", "/metrics", timeout=5)
        except requests.RequestException as exc:
            st.error(str(exc))
    if "metrics" in st.session_state:
        m = st.session_state.metrics
        cols = st.columns(2)
        cols[0].metric("Queries", m["queries"])
        cols[1].metric("Avg latency", f"{m['average_query_latency_ms']:.0f} ms")
        cols[0].metric("Refused", m["refused_queries"])
        cols[1].metric("Blocked", m["blocked_queries"])
        with st.expander("All counters"):
            st.json(m)
    if st.button("Clear chat", use_container_width=True):
        st.session_state.messages = []
        st.rerun()
    st.caption("Local MVP. Upload only authorized, non-sensitive documents.")

def show_answer(result):
    if result["status"] != "answered":
        st.warning(result["answer"])
    else:
        st.markdown(result["answer"])
    if result.get("answer_method") == "extractive_fallback":
        st.caption("Evidence excerpt fallback: the model's citation could not be validated.")
    if result.get("sources"):
        st.markdown("**Cited evidence**")
        for source in result["sources"]:
            location = "".join(f" · {key} {source[key]}" for key in ("page","row","table") if source.get(key) is not None)
            with st.expander(f"[{source['citation']}] {source['source']}{location}"):
                st.write(source["excerpt"])
                if source.get("distance") is not None:
                    st.caption(f"Cosine distance: {source['distance']:.3f} · lower is closer")

for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        if message["role"] == "user":
            st.write(message["content"])
        else:
            show_answer(message["result"])

if not st.session_state.messages:
    st.markdown("### Ask about your documents")
    st.write("Index files from the sidebar or load the fictional demo corpus.")
    st.caption("Example: What is the annual leave allowance? · What is the response SLA for an account lockout?")

question = st.chat_input("Ask a question about your knowledge library", max_chars=4000)
if question and len(question.strip()) >= 3:
    st.session_state.messages.append({"role":"user", "content":question})
    with st.chat_message("user"):
        st.write(question)
    with st.chat_message("assistant"):
        with st.spinner("Retrieving evidence and preparing an answer…"):
            try:
                result = request("POST", "/query", json={"question":question, "top_k":top_k})
                show_answer(result)
                st.session_state.messages.append({"role":"assistant","result":result})
            except requests.RequestException as exc:
                st.error(f"Query failed: {exc}")
