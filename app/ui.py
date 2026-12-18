"""Role-aware Streamlit workspace for the FastAPI knowledge assistant."""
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
st.set_page_config(page_title="Enterprise Knowledge Assistant", page_icon="📚", layout="wide")
st.title("Enterprise Knowledge Assistant")
st.caption("Grounded decision support · controlled knowledge publishing · reviewable answers")

for key, default in (("messages", []), ("workspace_token", ""), ("identity", None)):
    if key not in st.session_state:
        st.session_state[key] = default


def request(method, path, *, token=None, **kwargs):
    token = st.session_state.workspace_token if token is None else token
    headers = {"X-API-Token": token} if token else {}
    response = requests.request(method, API_URL+path, headers=headers, timeout=kwargs.pop("timeout",180), **kwargs)
    response.raise_for_status()
    return response.json()


def reset_session():
    st.session_state.messages=[]
    st.session_state.identity=None
    st.session_state.workspace_token=""
    for k in list(st.session_state):
        if k.startswith("feedback_") or k in {"metrics_snapshot","audit_events"}:
            del st.session_state[k]


try:
    health = request("GET","/health",token="",timeout=5)
except requests.RequestException:
    st.error("API unavailable. Start the FastAPI service first.")
    st.stop()

governed = health.get("access_mode") == "governed"
scope_signature=(governed,health["retrieval_backend"],health["generation_mode"])
if st.session_state.get("scope_signature") not in (None,scope_signature):
    reset_session()
st.session_state.scope_signature=scope_signature

with st.sidebar:
    st.header("Workspace")
    st.success("Service connected")
    st.caption(f"{health['retrieval_backend']} · {health['generation_mode']}")
    if governed:
        if not st.session_state.workspace_token:
            st.info("Enter your assigned workspace token. Workspace and permissions are enforced by the API.")
            with st.form("connect",clear_on_submit=True):
                supplied=st.text_input("Workspace access token",type="password")
                if st.form_submit_button("Connect",type="primary"):
                    try:
                        identity=request("GET","/me",token=supplied,timeout=5)
                        reset_session()
                        st.session_state.identity=identity
                        st.session_state.workspace_token=supplied
                        st.rerun()
                    except requests.RequestException:
                        st.error("Token not accepted or identity service unavailable.")
            st.stop()
        try:
            identity=request("GET","/me",timeout=5)
        except requests.RequestException:
            reset_session()
            st.warning("Access is no longer valid. Reconnect with an authorized token.")
            st.stop()
        if st.session_state.identity and identity != st.session_state.identity:
            reset_session()
            st.warning("Identity or permissions changed. Please reconnect.")
            st.stop()
        st.session_state.identity=identity
        st.subheader(identity["workspace"])
        st.caption(f'{identity["subject"]} · {identity["role"].title()}')
        if st.button("Disconnect",use_container_width=True):
            reset_session()
            st.rerun()
    else:
        identity={"workspace":"Local demonstration","role":"admin","governed":False,
                  "permissions":["query","read","ingest","metrics"]}
        st.session_state.workspace_token=os.getenv("API_TOKEN","")
        st.warning("Local demo mode. Workspace isolation is not enabled.")
    if health["generation_mode"]=="extractive":
        st.info("Extractive mode: verbatim evidence, not a generative model.")
    st.divider()
    top_k=st.slider("Evidence chunks",1,10,5)
    if st.button("Clear conversation",use_container_width=True):
        st.session_state.messages=[]
        st.rerun()
    st.caption("Only upload authorized, non-sensitive data to this pilot.")

permissions=set(identity["permissions"])
names=["Ask knowledge","Knowledge library"]
if "metrics" in permissions:
    names.append("Operations")
tabs=st.tabs(names)


def ingest(payload):
    with st.spinner("Validating, embedding and publishing documents…"):
        try:
            receipt=request("POST","/ingest",files=payload,timeout=300)
            st.success(f"{receipt['total_chunks_indexed']} new chunks indexed.")
            for file in receipt["files"]:
                status=file.get("status","indexed")
                version=f" · v{file['version']}" if file.get("version") else ""
                st.caption(f"{file['filename']} · {status}{version} · {file['chunks_indexed']} chunks")
                if file.get("warning"):
                    st.warning(file["warning"])
                if file.get("cleanup_pending"):
                    st.warning("A superseded revision is excluded from retrieval; physical cleanup needs retry.")
        except requests.RequestException:
            st.error("Publishing failed. Check document format, permission and service logs.")


def show_answer(result):
    if result["status"]!="answered":
        st.warning(result["answer"])
    else:
        st.text(result["answer"])
    method=result.get("answer_method","none")
    st.caption({"llm":"Model-generated · citation labels validated",
                "extractive":"Verbatim evidence · extractive",
                "extractive_fallback":("Verbatim fallback · provider unavailable" if result.get("fallback_reason")=="provider_unavailable" else "Verbatim fallback · model citation could not be validated")}.get(method,result["status"]))
    if result.get("sources"):
        for source in result["sources"]:
            location="".join(f" · {key} {source[key]}" for key in ("version","page","row","table") if source.get(key) is not None)
            with st.expander(f"[{source['citation']}] {source['source']}{location}"):
                st.text(source["excerpt"])
                if source.get("distance") is not None:
                    st.caption(f"Cosine distance: {source['distance']:.3f} (lower is closer)")
    qid=result.get("query_id")
    if governed and qid:
        feedback_key=f"feedback_{qid}"
        if st.session_state.get(feedback_key):
            st.caption("Quality feedback recorded.")
        else:
            with st.popover("Rate answer"):
                rating=st.radio("Was this useful?",["Helpful","Needs review"],key=f"{feedback_key}_rating")
                reason="helpful"
                if rating=="Needs review":
                    reason=st.selectbox("Reason",["incorrect","missing_evidence","unclear","other"],key=f"{feedback_key}_reason")
                if st.button("Submit feedback",key=f"{feedback_key}_send"):
                    try:
                        request("POST","/feedback",json={"query_id":qid,"helpful":rating=="Helpful","reason":reason})
                        st.session_state[feedback_key]=True
                        st.rerun()
                    except requests.RequestException:
                        st.error("Feedback could not be recorded.")


with tabs[0]:
    st.subheader("Ask knowledge")
    st.caption("Answers only use the current indexed knowledge. Inspect source references before relying on an answer.")
    if not st.session_state.messages:
        st.info("Ask a question about a published policy, procedure, service-level agreement or other document. If the knowledge library is empty, publish a document first.")
        st.write("Try: What is the incident response SLA? · What is the annual leave allowance?")
    for message in st.session_state.messages:
        with st.chat_message(message["role"]):
            if message["role"]=="user":
                st.text(message["content"])
            else:
                show_answer(message["result"])
    question=st.chat_input("Ask about your authorized knowledge",max_chars=4000)
    if question and len(question.strip())>=3:
        st.session_state.messages.append({"role":"user","content":question})
        with st.chat_message("user"):
            st.text(question)
        with st.chat_message("assistant"),st.spinner("Retrieving authorized evidence…"):
            try:
                result=request("POST","/query",json={"question":question,"top_k":top_k})
                st.session_state.messages.append({"role":"assistant","result":result})
                show_answer(result)
            except requests.RequestException:
                st.error("Query could not complete. Check service health and model configuration.")

with tabs[1]:
    st.subheader("Knowledge library")
    if "ingest" in permissions:
        st.write("Publish structured or unstructured knowledge. In governed mode an identical file is unchanged, and a replacement receives a new version.")
        uploaded=st.file_uploader("Select documents",type=["pdf","docx","txt","md","csv"],accept_multiple_files=True)
        if st.button("Publish documents",type="primary",disabled=not uploaded):
            ingest([("files",(f.name,f.getvalue(),f.type or "application/octet-stream")) for f in uploaded])
        if st.button("Load fictional demo documents"):
            with TemporaryDirectory() as directory,ExitStack() as stack:
                paths=make_fixtures(Path(directory))
                ingest([("files",(p.name,stack.enter_context(p.open("rb")),"application/octet-stream")) for p in paths])
    else:
        st.info("Reader access: publishing and retirement are reserved for curators and administrators.")
    if governed:
        try:
            documents=request("GET","/documents",timeout=10)["documents"]
            if documents:
                st.dataframe([{k:v for k,v in d.items() if k!="document_id"} for d in documents],hide_index=True,use_container_width=True)
                by_label={f'{d["filename"]} · {d["state"]} · v{d["version"]}':d for d in documents}
                selection=st.selectbox("Inspect revision history",list(by_label))
                doc=by_label[selection]
                st.dataframe(request("GET",f"/documents/{doc['document_id']}/versions")["versions"],hide_index=True,use_container_width=True)
                if "retire" in permissions and doc["state"]=="active":
                    confirmed=st.checkbox("I understand retiring makes this document unavailable to future answers.",key=f"retire_{doc['document_id']}")
                    if st.button("Retire selected document",disabled=not confirmed):
                        request("DELETE",f"/documents/{doc['document_id']}")
                        st.session_state.messages=[]
                        st.rerun()
            else:
                st.info("No published documents in this workspace.")
        except requests.RequestException:
            st.error("Document inventory unavailable.")

if "metrics" in permissions:
    with tabs[2]:
        st.subheader("Operational review")
        st.caption("Workspace-specific persistent counters in governed mode; process-local counters in demo mode.")
        try:
            m=request("GET","/metrics",timeout=5)
            c=st.columns(4)
            c[0].metric("Queries",m["queries"])
            c[1].metric("Avg latency",f"{m['average_query_latency_ms']:.0f} ms")
            c[2].metric("Refused",m["refused_queries"])
            c[3].metric("Blocked",m["blocked_queries"])
            if governed:
                c=st.columns(4)
                c[0].metric("Active documents",m["active_documents"])
                c[1].metric("Feedback",m["feedback_count"])
                c[2].metric("Helpful",f"{m['helpful_count']}/{m['feedback_count']}")
                c[3].metric("Cleanup pending",m["cleanup_pending"])
            with st.expander("Detailed counters"):
                st.json(m)
            if "audit" in permissions and governed:
                st.subheader("Audit timeline")
                st.caption("Identity, action and outcome only; no answers, prompts or tokens.")
                events=request("GET","/audit?limit=100",timeout=5)["events"]
                st.dataframe([{**e,"details":str(e["details"])} for e in events],hide_index=True,use_container_width=True)
            if "purge" in permissions and governed and st.button("Retry inactive revision cleanup"):
                st.json(request("POST","/maintenance/purge"))
                st.rerun()
        except requests.RequestException:
            st.error("Operational data unavailable.")
