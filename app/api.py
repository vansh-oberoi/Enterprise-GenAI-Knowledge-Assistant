import hmac
import logging
import time
from uuid import uuid4
from fastapi import FastAPI, File, UploadFile, HTTPException, Request, Depends, Header
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field, field_validator
from .config import LOG_LEVEL, RETRIEVAL_BACKEND, GENERATION_MODE, LLM_MODEL, API_TOKEN
from .service import ingest_documents, retrieve_evidence, answer_question, metrics_snapshot, format_sources

logging.basicConfig(level=getattr(logging, LOG_LEVEL.upper(), logging.INFO),
                    format='%(asctime)s %(levelname)s %(name)s %(message)s')
logger = logging.getLogger(__name__)
app = FastAPI(title='Enterprise GenAI Knowledge Assistant', version='1.0.0',
              description='Document-grounded Q&A with citations, baseline safeguards and observability.')


async def authorize(x_api_token: str | None = Header(default=None)):
    if API_TOKEN and not hmac.compare_digest(x_api_token or '', API_TOKEN):
        raise HTTPException(status_code=401, detail='A valid API token is required.')


@app.middleware('http')
async def request_trace(request: Request, call_next):
    request_id = uuid4().hex[:12]
    started = time.perf_counter()
    response = await call_next(request)
    response.headers['X-Request-ID'] = request_id
    logger.info('request id=%s method=%s path=%s status=%d latency_ms=%.1f',
                request_id, request.method, request.url.path, response.status_code,
                (time.perf_counter()-started)*1000)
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


@app.get('/health')
def health():
    return {'status': 'ok', 'retrieval_backend': RETRIEVAL_BACKEND,
            'generation_mode': GENERATION_MODE, 'llm_model': LLM_MODEL if GENERATION_MODE == 'llm' else None}


@app.get('/metrics', dependencies=[Depends(authorize)])
def metrics():
    return metrics_snapshot()


@app.post('/ingest', dependencies=[Depends(authorize)])
async def ingest(files: list[UploadFile] = File(...)):
    if not files or len(files) > 10:
        raise HTTPException(status_code=400, detail='Upload between one and ten files.')
    payload = []
    for file in files:
        content = await file.read(20 * 1024 * 1024 + 1)
        if len(content) > 20 * 1024 * 1024:
            raise HTTPException(status_code=413, detail='A file exceeds the 20 MB limit.')
        payload.append((file.filename or 'uploaded_file', content))
    try:
        return await run_in_threadpool(ingest_documents, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception('ingestion_failed')
        raise HTTPException(status_code=500, detail='Document ingestion failed.') from exc


@app.post('/retrieve', dependencies=[Depends(authorize)])
def retrieve(request: QueryRequest):
    try:
        return {'sources': format_sources(retrieve_evidence(request.question, request.top_k))}
    except Exception as exc:
        logger.exception('retrieval_failed')
        raise HTTPException(status_code=500, detail='Retrieval failed. Check server logs.') from exc


@app.post('/query', dependencies=[Depends(authorize)])
def query(request: QueryRequest):
    try:
        return answer_question(request.question, request.top_k)
    except RuntimeError as exc:
        logger.exception('generation_unavailable')
        raise HTTPException(status_code=503, detail='Generation unavailable; check provider configuration.') from exc
    except Exception as exc:
        logger.exception('query_failed')
        raise HTTPException(status_code=500, detail='Query failed. Check server logs.') from exc
