import logging
import time
from pathlib import Path
from threading import Lock
from .config import CHUNK_SIZE, CHUNK_OVERLAP, TOP_K, MAX_DISTANCE, CONTEXT_CHAR_LIMIT, GENERATION_MODE, GENERATION_TOP_K, ENABLE_EXTRACTIVE_FALLBACK
from .ingestion import extract_file, chunk_units
from .retrieval import get_store, SQLiteHashStore
from .generation import generate_answer, extractive_answer, ProviderUnavailable
from .grounding import expand_query, grounded_model_output
from .guardrails import is_prompt_attack, redact_sensitive, validate_answer, BLOCKED, REFUSAL

logger = logging.getLogger(__name__)
METRICS = {'queries': 0, 'errors': 0, 'total_latency_ms': 0.0, 'ingested_chunks': 0,
           'blocked_queries': 0, 'refused_queries': 0, 'filtered_chunks': 0,
           'total_retrieval_ms': 0.0, 'total_generation_ms': 0.0, 'fallback_answers': 0, 'provider_unavailable': 0}
_lock = Lock()


def increment(key, value=1):
    with _lock:
        METRICS[key] += value


def metrics_snapshot():
    with _lock:
        snapshot = dict(METRICS)
    count = snapshot['queries']
    snapshot['average_query_latency_ms'] = snapshot['total_latency_ms']/count if count else 0
    snapshot['average_retrieval_ms'] = snapshot['total_retrieval_ms']/count if count else 0
    snapshot['average_generation_ms'] = snapshot['total_generation_ms']/count if count else 0
    return snapshot


def prepare_documents(files: list[tuple[str, bytes]]) -> list:
    """Parse, redact and validate all inputs before mutating an index."""
    prepared = []
    total_chars = 0
    for filename, content in files:
        filename = redact_sensitive(Path(filename.replace("\\", "/")).name)
        units = extract_file(filename, content)
        total_chars += sum(len(unit['text']) for unit in units)
        if total_chars > 4_000_000:
            raise ValueError('Upload batch exceeds extracted text limit.')
        for unit in units:
            unit['text'] = redact_sensitive(unit['text'])
        chunks = chunk_units(filename, units, CHUNK_SIZE, CHUNK_OVERLAP)
        safe_chunks = [chunk for chunk in chunks if not is_prompt_attack(chunk['text'])]
        prepared.append((filename, units, chunks, safe_chunks))
    return prepared


def ingest_documents(files: list[tuple[str, bytes]]) -> dict:
    store = get_store()
    file_results = []
    total = 0
    for filename, units, chunks, safe_chunks in prepare_documents(files):
        if not safe_chunks:
            file_results.append({'filename': filename, 'units': len(units), 'chunks_indexed': 0,
                                 'chunks_filtered': len(chunks), 'warning': 'No safe extractable text; prior index unchanged.'})
            increment('filtered_chunks', len(chunks))
            continue
        indexed = store.add_chunks(safe_chunks)
        total += indexed
        increment('filtered_chunks', len(chunks)-len(safe_chunks))
        file_results.append({'filename': filename, 'units': len(units), 'chunks_indexed': indexed,
                             'chunks_filtered': len(chunks)-len(safe_chunks)})
    increment('ingested_chunks', total)
    logger.info('ingestion_complete files=%d chunks=%d', len(files), total)
    return {'files': file_results, 'total_chunks_indexed': total}


def retrieve_evidence(question: str, top_k: int = TOP_K, *, store=None, active_keys=None) -> list[dict]:
    """Return ranked evidence after relevance and basic safety filtering."""
    if is_prompt_attack(question):
        return []
    if active_keys is not None and not active_keys:
        return []
    store = store if store is not None else get_store()
    search_question = redact_sensitive(question)
    if isinstance(store, SQLiteHashStore):
        search_question = expand_query(search_question)
    hits = store.search(search_question, top_k=top_k, **({'active_keys': active_keys} if active_keys is not None else {}))
    results = []
    used = 0
    for h in hits:
        if h.get('distance') is None or h['distance'] > MAX_DISTANCE or is_prompt_attack(h['text']):
            continue
        text = redact_sensitive(h['text'])
        remaining = CONTEXT_CHAR_LIMIT - used
        if remaining <= 0:
            break
        text = text[:remaining]
        results.append({**h, 'text': text})
        used += len(text)
    return results


def format_sources(hits, ids=None):
    sources = []
    for index, hit in enumerate(hits, start=1):
        if ids is not None and index not in ids:
            continue
        metadata = hit.get('metadata', {})
        source = {'citation': f'S{index}', 'source': redact_sensitive(metadata.get('source', 'unknown')),
                  'page': metadata.get('page'), 'row': metadata.get('row'),
                  'distance': hit.get('distance'), 'excerpt': hit['text']}
        for key in ('document_id', 'version'):
            if key in metadata:
                source[key] = metadata[key]
        if metadata.get('table') is not None:
            source['table'] = metadata['table']
        sources.append(source)
    return sources


def answer_question(question: str, top_k: int = TOP_K, *, store=None, active_keys=None) -> dict:
    started = time.perf_counter()
    increment('queries')
    try:
        if is_prompt_attack(question):
            increment('blocked_queries')
            return {'answer': BLOCKED, 'sources': [], 'status': 'blocked', 'answer_method': 'none'}
        retrieval_start = time.perf_counter()
        hits = retrieve_evidence(question, top_k=top_k, store=store, active_keys=active_keys)
        increment('total_retrieval_ms', (time.perf_counter()-retrieval_start)*1000)
        if not hits:
            increment('refused_queries')
            return {'answer': REFUSAL, 'sources': [], 'status': 'insufficient_evidence', 'answer_method': 'none'}
        generation_start = time.perf_counter()
        safe_question = redact_sensitive(question)
        generation_hits = hits[:GENERATION_TOP_K] if GENERATION_MODE == 'llm' else hits
        fallback_reason = None
        try:
            answer = generate_answer(safe_question, generation_hits)
            answer, status, ids = validate_answer(answer, len(generation_hits))
            if (GENERATION_MODE == "llm" and status == "answered"
                    and not grounded_model_output(answer, generation_hits)):
                answer, status, ids = REFUSAL, "invalid_citation", set()
        except ProviderUnavailable:
            increment('provider_unavailable')
            if GENERATION_MODE != 'llm' or not ENABLE_EXTRACTIVE_FALLBACK:
                raise
            answer, status, ids = REFUSAL, 'invalid_citation', set()
            fallback_reason = 'provider_unavailable'
        finally:
            increment('total_generation_ms', (time.perf_counter()-generation_start)*1000)
        method = 'llm' if GENERATION_MODE == 'llm' else 'extractive'
        if status == 'invalid_citation' and GENERATION_MODE == 'llm' and ENABLE_EXTRACTIVE_FALLBACK:
            fallback_reason = fallback_reason or 'invalid_citation'
            fallback, fallback_status, fallback_ids = validate_answer(extractive_answer(safe_question, hits), len(hits))
            if fallback_status == 'answered':
                answer, status, ids = fallback, fallback_status, fallback_ids
                method = 'extractive_fallback'
                increment('fallback_answers')
            elif fallback_status == 'insufficient_evidence':
                answer, status, ids = fallback, fallback_status, fallback_ids
        if status != 'answered':
            method = 'none'
        if status != 'answered':
            increment('refused_queries')
        return {'answer': answer, 'sources': format_sources(hits, ids), 'status': status, 'answer_method': method, **({'fallback_reason': fallback_reason} if fallback_reason else {})}
    except Exception as exc:
        increment('errors')
        logger.error('query_failed error_type=%s', type(exc).__name__)
        raise
    finally:
        elapsed = (time.perf_counter() - started) * 1000
        increment('total_latency_ms', elapsed)
        logger.info('query_finished latency_ms=%.2f', elapsed)
