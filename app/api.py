import hmac
import logging
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path
from filelock import FileLock, Timeout
from uuid import uuid4
from typing import Literal
from fastapi import FastAPI, File, UploadFile, HTTPException, Request, Depends, Header, Query
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator
from .config import LOG_LEVEL, RETRIEVAL_BACKEND, GENERATION_MODE, LLM_MODEL, API_TOKEN, WORKSPACE_POLICY_FILE
from . import config
from .access import Principal, authenticate
from .runtime import FixedWindowQuota, RequestBudgetMiddleware, verify_dependencies
from .governance import get_workspace
from .service import ingest_documents, retrieve_evidence, answer_question, metrics_snapshot, format_sources

logging.basicConfig(level=getattr(logging, LOG_LEVEL.upper(), logging.INFO),
                    format='%(asctime)s %(levelname)s %(name)s %(message)s')
logger = logging.getLogger(__name__)
@asynccontextmanager
async def lifespan(app):
    # Keep the offline architecture single-writer even if a second API process
    # is launched accidentally against the same qualified data directory.
    lock = None
    previous_umask = None
    try:
        if config.DEPLOYMENT_PROFILE == "hardened":
            previous_umask = os.umask(0o077)
            verify_dependencies(WORKSPACE_POLICY_FILE, config.CHROMA_DIR, require_policy=True)
            lock = FileLock(str(Path(config.CHROMA_DIR) / ".assistant-writer.lock"), mode=0o600)
            try:
                lock.acquire(timeout=0)
            except Timeout:
                raise RuntimeError("Data directory already owned by another hardened API process.") from None
        yield
    finally:
        if lock is not None:
            lock.release()
        if previous_umask is not None:
            os.umask(previous_umask)


hardened = config.DEPLOYMENT_PROFILE == "hardened"
app = FastAPI(title='Enterprise GenAI Knowledge Assistant', version='2.1.0',
              description='Document-grounded Q&A with citations, workspace authorization, lifecycle governance and quality feedback.',
              lifespan=lifespan, docs_url=None if hardened else "/docs",
              redoc_url=None if hardened else "/redoc", openapi_url=None if hardened else "/openapi.json")
app.add_middleware(RequestBudgetMiddleware)
quota = FixedWindowQuota()


@app.exception_handler(RequestValidationError)
async def invalid_request(request: Request, exc: RequestValidationError):
    # Pydantic's default errors include submitted values. Keep those out of
    # error responses (and avoid raw request bodies in logging).
    return JSONResponse(status_code=422, content={"detail": "Invalid request parameters or body."})


async def authorize(x_api_token: str | None = Header(default=None)) -> Principal:
    if WORKSPACE_POLICY_FILE:
        if not x_api_token or len(x_api_token) > 512:
            raise HTTPException(status_code=401, detail='A valid workspace API token is required.')
        try:
            principal = await run_in_threadpool(authenticate, WORKSPACE_POLICY_FILE, x_api_token)
        except (ValueError, OSError, UnicodeError):
            logger.error("workspace_policy_unavailable")
            raise HTTPException(status_code=503, detail='Workspace identity policy unavailable.') from None
        if principal is None:
            raise HTTPException(status_code=401, detail='A valid workspace API token is required.')
        if config.DEPLOYMENT_PROFILE == "hardened":
            quota.check((principal.workspace, principal.subject), config.REQUESTS_PER_MINUTE)
        return principal
    if config.DEPLOYMENT_PROFILE == "hardened":
        raise HTTPException(status_code=503, detail="Hardened identity policy unavailable.")
    if API_TOKEN and not hmac.compare_digest((x_api_token or '').encode(), API_TOKEN.encode()):
        raise HTTPException(status_code=401, detail='A valid API token is required.')
    return Principal("local", "local", "admin", governed=False)


def require(permission):
    def check(request: Request, principal: Principal = Depends(authorize)):
        if permission not in principal.permissions:
            if principal.governed:
                get_workspace(principal.workspace).record(principal.subject, request.state.request_id,
                    "authorization", "denied", {"permission": permission})
            raise HTTPException(status_code=403, detail='Your role is not authorized for this operation.')
        return principal
    return check


def governed_workspace(principal):
    if not principal.governed:
        raise HTTPException(status_code=409, detail='Enable WORKSPACE_POLICY_FILE for governed workspace operations.')
    return get_workspace(principal.workspace)


@app.middleware('http')
async def request_trace(request: Request, call_next):
    request_id = uuid4().hex
    request.state.request_id = request_id
    started = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception as exc:
        logger.error("request_failed id=%s type=%s", request_id, type(exc).__name__)
        response = JSONResponse(status_code=500, content={"detail": "Request failed. Check server logs."})
    response.headers['X-Request-ID'] = request_id
    response.headers['Cache-Control'] = 'no-store'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Referrer-Policy'] = 'no-referrer'
    # No query string, token, body, answer or provider response is logged.
    logger.info('request id=%s method=%s path=%s status=%d latency_ms=%.1f',
                request_id, request.method, request.scope.get("route").path if request.scope.get("route") else "unmatched",
                response.status_code, (time.perf_counter()-started)*1000)
    return response


class QueryRequest(BaseModel):
    question: str = Field(min_length=3, max_length=4000)
    top_k: int = Field(default=5, ge=1, le=10)

    @field_validator('question')
    @classmethod
    def nonblank(cls, value):
        if len(value.strip()) < 3:
            raise ValueError('Question must contain at least three non-whitespace characters.')
        return value.strip()


class FeedbackRequest(BaseModel):
    query_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    helpful: bool
    reason: Literal["helpful", "incorrect", "missing_evidence", "unclear", "other"]


@app.get('/health')
def health():
    return {'status': 'ok', 'retrieval_backend': RETRIEVAL_BACKEND,
            'generation_mode': GENERATION_MODE, 'llm_model': LLM_MODEL if GENERATION_MODE == 'llm' else None,
            'access_mode': 'governed' if WORKSPACE_POLICY_FILE else 'local_demo',
            'deployment_profile': config.DEPLOYMENT_PROFILE}


@app.get('/ready')
def ready():
    try:
        verify_dependencies(WORKSPACE_POLICY_FILE, config.CHROMA_DIR, require_policy=config.DEPLOYMENT_PROFILE == 'hardened')
    except (OSError, ValueError, UnicodeError):
        return JSONResponse(status_code=503, content={'status': 'not_ready'})
    return {'status': 'ready'}


@app.get('/me')
def me(principal: Principal = Depends(authorize)):
    return {"subject": principal.subject, "workspace": principal.workspace, "role": principal.role,
            "governed": principal.governed, "permissions": sorted(principal.permissions)}


@app.get('/metrics')
def metrics(principal: Principal = Depends(require("metrics"))):
    return get_workspace(principal.workspace).metrics() if principal.governed else metrics_snapshot()


@app.post('/ingest')
async def ingest(request: Request, files: list[UploadFile] = File(...),
                 principal: Principal = Depends(require("ingest"))):
    if not files or len(files) > 10:
        raise HTTPException(status_code=400, detail='Upload between one and ten files.')
    payload = []
    for file in files:
        content = await file.read(20 * 1024 * 1024 + 1)
        if len(content) > 20 * 1024 * 1024:
            raise HTTPException(status_code=413, detail='A file exceeds the 20 MB limit.')
        payload.append((file.filename or 'uploaded_file', content))
    try:
        if principal.governed:
            workspace = get_workspace(principal.workspace)
            return await run_in_threadpool(workspace.ingest, payload, principal.subject, request.state.request_id)
        return await run_in_threadpool(ingest_documents, payload)
    except ValueError as exc:
        if principal.governed:
            workspace.record(principal.subject, request.state.request_id, "ingest", "invalid")
        raise HTTPException(status_code=400, detail='Invalid or unsupported document upload.') from exc
    except Exception as exc:
        logger.error('ingestion_failed type=%s', type(exc).__name__)
        raise HTTPException(status_code=500, detail='Document ingestion failed.') from exc


@app.get('/documents')
def documents(principal: Principal = Depends(require("read"))):
    return {"documents": governed_workspace(principal).documents()}


@app.get('/documents/{document_id}/versions')
def versions(document_id: str, principal: Principal = Depends(require("read"))):
    rows = governed_workspace(principal).versions(document_id)
    if not rows:
        raise HTTPException(status_code=404, detail='Document not found in your workspace.')
    return {"versions": rows}


@app.delete('/documents/{document_id}')
def retire(document_id: str, request: Request, principal: Principal = Depends(require("retire"))):
    result = governed_workspace(principal).retire(document_id, principal.subject, request.state.request_id)
    if result is None:
        raise HTTPException(status_code=404, detail='Active document not found in your workspace.')
    return result


@app.post('/maintenance/purge')
def purge(request: Request, principal: Principal = Depends(require("purge"))):
    return governed_workspace(principal).purge_inactive(principal.subject, request.state.request_id)


@app.get('/audit')
def audit(limit: int = Query(default=50, ge=1, le=200), principal: Principal = Depends(require("audit"))):
    return {"events": governed_workspace(principal).audit(limit)}


@app.post('/feedback')
def feedback(payload: FeedbackRequest, request: Request, principal: Principal = Depends(require("feedback"))):
    if payload.helpful != (payload.reason == "helpful"):
        raise HTTPException(status_code=422, detail='Feedback reason must match the rating.')
    if not governed_workspace(principal).leave_feedback(payload.query_id, principal.subject, payload.helpful,
            payload.reason, request.state.request_id):
        raise HTTPException(status_code=404, detail='Query not found for this identity.')
    return {"status": "recorded"}


@app.post('/retrieve')
def retrieve(payload: QueryRequest, request: Request, principal: Principal = Depends(require("query"))):
    try:
        if principal.governed:
            return {'sources': get_workspace(principal.workspace).retrieve(
                payload.question, payload.top_k, principal.subject, request.state.request_id)}
        return {'sources': format_sources(retrieve_evidence(payload.question, payload.top_k))}
    except Exception as exc:
        logger.error('retrieval_failed type=%s', type(exc).__name__)
        raise HTTPException(status_code=500, detail='Retrieval failed. Check server logs.') from exc


@app.post('/query')
def query(payload: QueryRequest, request: Request, principal: Principal = Depends(require("query"))):
    try:
        if principal.governed:
            return get_workspace(principal.workspace).query(
                payload.question, payload.top_k, principal.subject, request.state.request_id)
        return answer_question(payload.question, payload.top_k)
    except RuntimeError as exc:
        logger.error('generation_unavailable type=%s', type(exc).__name__)
        raise HTTPException(status_code=503, detail='Generation unavailable; check provider configuration.') from exc
    except Exception as exc:
        logger.error('query_failed type=%s', type(exc).__name__)
        raise HTTPException(status_code=500, detail='Query failed. Check server logs.') from exc
