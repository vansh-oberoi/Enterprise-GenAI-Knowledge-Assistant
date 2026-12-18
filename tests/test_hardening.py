"""Security and production-candidate regression checks (no real customer data)."""
import io
import json
import threading
import zipfile

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import api, config, generation, governance, ingestion, service
from app.access import digest_token
from app.runtime import FixedWindowQuota


@pytest.fixture
def hardened(tmp_path, monkeypatch):
    p = tmp_path / "policy.json"
    p.write_text(json.dumps({"principals": [
        {"subject": name, "workspace": ws, "role": role, "token_sha256": digest_token(name)}
        for name, ws, role in [("alpha-admin", "alpha", "admin"), ("beta-reader", "beta", "reader")]
    ]}))
    monkeypatch.setattr(config, "DEPLOYMENT_PROFILE", "hardened")
    monkeypatch.setattr(config, "CHROMA_DIR", str(tmp_path / "index"))
    monkeypatch.setattr(config, "RETRIEVAL_BACKEND", "sqlite-hash")
    monkeypatch.setattr(config, "REQUESTS_PER_MINUTE", 100)
    monkeypatch.setattr(api, "WORKSPACE_POLICY_FILE", str(p))
    monkeypatch.setattr(api, "quota", FixedWindowQuota())
    monkeypatch.setattr(service, "GENERATION_MODE", "extractive")
    monkeypatch.setattr(generation, "GENERATION_MODE", "extractive")
    monkeypatch.setattr(service, "MAX_DISTANCE", .82)
    governance._cache.clear()
    yield p
    governance._cache.clear()


def headers(name="alpha-admin"):
    return {"X-API-Token": name}


def publish(c, name, blob):
    return c.post("/ingest", headers=headers(), files={"files": (name, blob)})


def test_hardened_requires_policy_and_exclusive_writer(hardened, monkeypatch):
    with TestClient(api.app) as first:
        assert first.get("/ready").json() == {"status": "ready"}
        with pytest.raises(RuntimeError, match="already owned"):
            with TestClient(api.app):
                pass
    # Shutdown releases the OS-backed lock; a legitimate restart is allowed.
    with TestClient(api.app) as second:
        assert second.get("/ready").status_code == 200
    monkeypatch.setattr(api, "WORKSPACE_POLICY_FILE", "")
    with pytest.raises(ValueError, match="requires WORKSPACE_POLICY_FILE"):
        with TestClient(api.app):
            pass
    assert TestClient(api.app).get("/me").status_code == 503


def test_readiness_fails_closed_when_policy_corrupted(hardened):
    with TestClient(api.app) as c:
        assert c.get("/ready").status_code == 200
        hardened.write_text("{ broken")
        assert c.get("/health").status_code == 200
        assert c.get("/ready").status_code == 503
        assert c.get("/me", headers=headers()).status_code == 503


def test_body_budget_and_sanitized_validation(hardened, monkeypatch):
    monkeypatch.setattr(config, "MAX_JSON_REQUEST_BYTES", 1024)
    with TestClient(api.app) as c:
        r = c.post("/query", headers=headers(), json={"question": "X" * 2000})
        assert r.status_code == 413 and r.headers["X-Request-ID"]
        # HTTP clients may omit content-length and send chunked request streams.
        def stream():
            yield b'{"question":"'
            yield b'X' * 2000
            yield b'"}'
        r = c.post("/query", headers={**headers(), "Content-Type": "application/json"}, content=stream())
        assert r.status_code == 413
        r = c.post("/query", headers=headers(), json={"question": {"secret-marker": "sensitive-example"}})
        assert r.status_code == 422 and "sensitive-example" not in r.text
        assert r.headers["Cache-Control"] == "no-store"
        assert r.headers["X-Content-Type-Options"] == "nosniff"


def test_rate_limit_is_identity_scoped_and_retryable(hardened, monkeypatch):
    clock = [0]
    monkeypatch.setattr(api, "quota", FixedWindowQuota(clock=lambda: clock[0]))
    monkeypatch.setattr(config, "REQUESTS_PER_MINUTE", 2)
    with TestClient(api.app) as c:
        assert c.get("/me", headers=headers()).status_code == 200
        assert c.get("/me", headers=headers()).status_code == 200
        r = c.get("/me", headers=headers())
        assert r.status_code == 429 and r.headers["Retry-After"] == "60"
        assert c.get("/me", headers=headers("beta-reader")).status_code == 200
        clock[0] = 61
        assert c.get("/me", headers=headers()).status_code == 200


def test_inflight_limit_sheds_work_and_resets(hardened, monkeypatch):
    monkeypatch.setattr(config, "MAX_INFLIGHT_REQUESTS", 1)
    entered, release = threading.Event(), threading.Event()
    original = api.authenticate
    def slow(*args):
        entered.set()
        assert release.wait(5)
        return original(*args)
    monkeypatch.setattr(api, "authenticate", slow)
    result = []
    with TestClient(api.app) as c:
        t = threading.Thread(target=lambda: result.append(c.get("/me", headers=headers())))
        t.start()
        try:
            assert entered.wait(3)
            overloaded = c.get("/me", headers=headers("beta-reader"))
            assert overloaded.status_code == 503
            assert overloaded.headers["Retry-After"] == "1"
            assert c.get("/health").status_code == 200
        finally:
            release.set()
            t.join(5)
        assert result[0].status_code == 200
        assert c.get("/me", headers=headers()).status_code == 200


def test_malformed_and_oversized_content_cannot_replace_active_revision(hardened, monkeypatch):
    with TestClient(api.app) as c:
        good = publish(c, "policy.txt", b"Incident response SLA is 15 minutes.")
        assert good.status_code == 200
        before = c.get("/documents", headers=headers()).json()
        for filename, blob in [("bad.pdf", b"Not a PDF"), ("bad.docx", b"Not a ZIP"), ("bad.csv", b'a,b\n"unterminated')]:
            r = publish(c, filename, blob)
            assert r.status_code == 400 and "Traceback" not in r.text
        monkeypatch.setattr(ingestion, "MAX_TEXT_CHARS", 60)
        assert publish(c, "policy.txt", b"X" * 100).status_code == 400
        assert before == c.get("/documents", headers=headers()).json()
        r = c.post("/query", headers=headers(), json={"question": "What is the incident response SLA?"})
        assert r.status_code == 200 and "15 minutes" in r.json()["answer"]


def test_zip_expansion_and_csv_row_limits(monkeypatch):
    monkeypatch.setattr(ingestion, "MAX_DOCX_EXPANDED_BYTES", 100)
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("word/document.xml", b"X" * 1000)
    with pytest.raises(ValueError, match="expanded package"):
        ingestion.extract_file("test.docx", data.getvalue())
    monkeypatch.setattr(ingestion, "MAX_UNITS", 2)
    with pytest.raises(ValueError, match="row limit"):
        ingestion.extract_file("test.csv", b"a,b\n1,2\n3,4\n5,6\n")


def test_sql_metrics_are_correct_for_empty_and_nonempty_history(hardened):
    with TestClient(api.app) as c:
        ws = governance.get_workspace("alpha")
        empty = ws.metrics()
        assert empty["queries"] == empty["average_query_latency_ms"] == empty["p95_query_latency_ms"] == 0
        for i in range(1, 21):
            ws.record("alpha-admin", str(i), "query", "answered", {"latency_ms": i, "answer_method": "extractive_fallback" if i == 1 else "llm", "fallback_reason": "provider_unavailable" if i == 1 else None})
        metrics = c.get("/metrics", headers=headers()).json()
        assert metrics["queries"] == 20 and metrics["answered_queries"] == 20
        assert metrics["average_query_latency_ms"] == 10.5 and metrics["p95_query_latency_ms"] == 19
        assert metrics["fallback_answers"] == metrics["provider_unavailable"] == 1


def test_corpus_limit_preflight_preserves_existing_catalog(hardened, monkeypatch):
    monkeypatch.setattr(governance, "MAX_ACTIVE_CHUNKS", 1)
    with TestClient(api.app) as c:
        assert publish(c, "original.txt", b"Incident response SLA is 15 minutes.").status_code == 200
        assert publish(c, "second.txt", b"Database retention is 21 days.").status_code == 400
        docs = c.get("/documents", headers=headers()).json()["documents"]
        assert [d["filename"] for d in docs] == ["original.txt"]
        assert publish(c, "original.txt", b"Incident response SLA is 18 minutes.").status_code == 200


def test_stopped_service_backup_restores_scoped_content_and_audit(hardened, tmp_path, monkeypatch):
    import shutil
    with TestClient(api.app) as c:
        assert publish(c, "policy.txt", b"Incident response SLA is 15 minutes.").status_code == 200
        r = c.post("/query", headers=headers(), json={"question": "What is the incident response SLA?"})
        assert r.json()["status"] == "answered"
    # Cold copy only: writer has stopped. The file lock itself is not backup data.
    backup = tmp_path / "backup"
    shutil.copytree(config.CHROMA_DIR, backup, ignore=shutil.ignore_patterns(".assistant-writer.lock"))
    monkeypatch.setattr(config, "CHROMA_DIR", str(backup))
    governance._cache.clear()
    with TestClient(api.app) as restored:
        result = restored.post("/query", headers=headers(), json={"question": "What is the incident response SLA?"}).json()
        assert "15 minutes" in result["answer"] and result["sources"][0]["version"] == 1
        empty = restored.post("/query", headers=headers("beta-reader"), json={"question": "What is the incident response SLA?"}).json()
        assert empty["status"] == "insufficient_evidence"
        assert restored.get("/metrics", headers=headers()).json()["queries"] == 2


def test_hardened_disallows_public_storage_directory(hardened):
    import os
    from pathlib import Path
    if os.name != "posix":
        pytest.skip("POSIX permission check")
    root = Path(config.CHROMA_DIR)
    root.mkdir(mode=0o755)
    root.chmod(0o755)
    with pytest.raises(ValueError, match="private"):
        with TestClient(api.app):
            pass
