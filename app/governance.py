"""Workspace-isolated document lifecycle, audit events, and feedback for a single-worker pilot.

The catalog is authoritative for visibility; a staged/replaced/retired vector revision
cannot be selected by the query path even if its physical deletion needs retrying.
"""
import hashlib
import json
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock, Lock
from uuid import uuid4

from . import config, service
from .grounding import scoped_question
from .retrieval import KnowledgeStore, SQLiteHashStore

MAX_ACTIVE_DOCUMENTS = 200
MAX_ACTIVE_CHUNKS = 20_000
SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
 document_id TEXT PRIMARY KEY, filename TEXT UNIQUE NOT NULL, state TEXT NOT NULL,
 version INTEGER NOT NULL, active_key TEXT, digest TEXT, chunks INTEGER NOT NULL,
 updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS revisions (
 index_key TEXT PRIMARY KEY, document_id TEXT NOT NULL, version INTEGER NOT NULL,
 digest TEXT NOT NULL, chunks INTEGER NOT NULL, state TEXT NOT NULL,
 created_at TEXT NOT NULL, purged INTEGER NOT NULL DEFAULT 0,
 UNIQUE(document_id, version)
);
CREATE TABLE IF NOT EXISTS audit (
 id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, request_id TEXT NOT NULL,
 subject TEXT NOT NULL, action TEXT NOT NULL, status TEXT NOT NULL, details TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS audit_action_idx ON audit(action, request_id, subject);
CREATE TABLE IF NOT EXISTS feedback (
 query_id TEXT NOT NULL, subject TEXT NOT NULL, helpful INTEGER NOT NULL,
 reason TEXT NOT NULL, updated_at TEXT NOT NULL, PRIMARY KEY(query_id, subject)
);
"""


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class Workspace:
    def __init__(self, root: str, workspace: str, backend: str):
        # Separate filesystem stores, not solely a user-supplied metadata filter.
        # The key comes from authenticated server policy; hash prevents path traversal.
        space_key = hashlib.sha256(workspace.encode()).hexdigest()
        self.path = Path(root) / "workspaces" / space_key / backend
        self.path.mkdir(parents=True, exist_ok=True)
        self.catalog = self.path / "catalog.sqlite3"
        self.backend = backend
        self.workspace = workspace
        self.lock = RLock()
        self._store = None
        with self.db() as db:
            db.executescript(SCHEMA)

    @contextmanager
    def db(self):
        conn = sqlite3.connect(self.catalog, timeout=30)
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    @property
    def store(self):
        with self.lock:
            if self._store is None:
                path = str(self.path / "vectors")
                self._store = SQLiteHashStore(path) if self.backend == "sqlite-hash" else KnowledgeStore(path)
            return self._store

    @staticmethod
    def _audit(db, subject, request_id, action, status, details):
        # Allow callers to pass structured metadata only; never question/answer text,
        # uploaded contents, token values, or full model/provider responses.
        db.execute("INSERT INTO audit(at,request_id,subject,action,status,details) VALUES(?,?,?,?,?,?)",
                   (now(), request_id, subject, action, status, json.dumps(details, separators=(",", ":"))))

    def record(self, subject, request_id, action, status, details=None):
        with self.db() as db:
            self._audit(db, subject, request_id, action, status, details or {})

    def _purge(self, db, key):
        """Only inactive revisions may be physically removed; failures remain retryable."""
        row = db.execute("SELECT state FROM revisions WHERE index_key=?", (key,)).fetchone()
        if not row or row["state"] == "active":
            return False
        try:
            self.store.delete_key(key)
        except Exception:
            return False
        db.execute("UPDATE revisions SET purged=1 WHERE index_key=?", (key,))
        return True

    def active_keys(self):
        with self.db() as db:
            return [r[0] for r in db.execute("SELECT active_key FROM documents WHERE state='active' ORDER BY document_id")]

    def ingest(self, files, subject, request_id):
        prepared = service.prepare_documents(files)
        names = [item[0] for item in prepared]
        if len(set(names)) != len(names):
            raise ValueError("Duplicate filenames in one upload batch.")
        receipts = []
        total = 0
        with self.lock:
            # Cap the pilot's active corpus and bound retrieval predicates.
            with self.db() as db:
                active = {r[0]: r[1] for r in db.execute("SELECT filename,chunks FROM documents WHERE state='active'")}
                projected = {**active, **{n: len(safe) for n, _, _, safe in prepared if safe}}
                if len(projected) > MAX_ACTIVE_DOCUMENTS:
                    raise ValueError(f"Workspace limit is {MAX_ACTIVE_DOCUMENTS} active documents.")
                if sum(projected.values()) > MAX_ACTIVE_CHUNKS:
                    raise ValueError(f"Workspace limit is {MAX_ACTIVE_CHUNKS} active chunks.")
            for (filename, units, chunks, safe), (_, content) in zip(prepared, files):
                doc_id = hashlib.sha256(filename.encode()).hexdigest()[:32]
                digest = hashlib.sha256(content).hexdigest()
                receipt = {"filename": filename, "document_id": doc_id, "units": len(units),
                           "chunks_indexed": 0, "chunks_filtered": len(chunks)-len(safe)}
                with self.db() as db:
                    old = db.execute("SELECT * FROM documents WHERE document_id=?", (doc_id,)).fetchone()
                    if not safe:
                        receipt.update(status="rejected", warning="No safe extractable text; active revision unchanged.")
                        self._audit(db, subject, request_id, "publish", "rejected", {"document_id": doc_id})
                        receipts.append(receipt)
                        continue
                    if old and old["state"] == "active" and old["digest"] == digest:
                        receipt.update(status="unchanged", version=old["version"])
                        self._audit(db, subject, request_id, "publish", "unchanged", {"document_id": doc_id, "version": old["version"]})
                        receipts.append(receipt)
                        continue
                    version = db.execute("SELECT COALESCE(MAX(version),0)+1 FROM revisions WHERE document_id=?", (doc_id,)).fetchone()[0]
                    key = uuid4().hex
                    db.execute("INSERT INTO revisions(index_key,document_id,version,digest,chunks,state,created_at) VALUES(?,?,?,?,?,'staged',?)",
                               (key, doc_id, version, digest, len(safe), now()))
                    self._audit(db, subject, request_id, "publish", "staged", {"document_id": doc_id, "version": version})
                try:
                    indexed = self.store.add_chunks([
                        {"text": c["text"], "metadata": {**c["metadata"], "document_id": doc_id, "version": version, "index_key": key}}
                        for c in safe
                    ])
                    if indexed != len(safe):
                        raise RuntimeError("Incomplete index publication")
                except Exception:
                    with self.db() as db:
                        db.execute("UPDATE revisions SET state='failed' WHERE index_key=?", (key,))
                        purged = self._purge(db, key)
                        self._audit(db, subject, request_id, "publish", "failed", {"document_id": doc_id, "version": version, "purged": purged})
                    raise
                # Switch visibility in one catalog transaction after the full new index is staged.
                with self.db() as db:
                    old_key = old["active_key"] if old and old["state"] == "active" else None
                    if old_key:
                        db.execute("UPDATE revisions SET state='superseded' WHERE index_key=?", (old_key,))
                    db.execute("UPDATE revisions SET state='active' WHERE index_key=?", (key,))
                    db.execute("""INSERT INTO documents VALUES(?,?,'active',?,?,?,?,?)
                                  ON CONFLICT(document_id) DO UPDATE SET state='active', version=excluded.version,
                                  active_key=excluded.active_key,digest=excluded.digest,chunks=excluded.chunks,
                                  updated_at=excluded.updated_at""",
                               (doc_id, filename, version, key, digest, indexed, now()))
                    self._audit(db, subject, request_id, "publish", "active", {"document_id": doc_id, "version": version, "chunks": indexed})
                cleanup_pending = False
                if old_key:
                    with self.db() as db:
                        cleanup_pending = not self._purge(db, old_key)
                total += indexed
                receipt.update(status="active", version=version, chunks_indexed=indexed, cleanup_pending=cleanup_pending)
                receipts.append(receipt)
        return {"files": receipts, "total_chunks_indexed": total}

    def documents(self):
        with self.lock, self.db() as db:
            return [dict(r) for r in db.execute("SELECT document_id,filename,state,version,chunks,updated_at FROM documents ORDER BY filename")]

    def versions(self, document_id):
        with self.lock, self.db() as db:
            return [dict(r) for r in db.execute(
                "SELECT version,state,chunks,created_at,purged FROM revisions WHERE document_id=? ORDER BY version DESC",
                (document_id,))]

    def retire(self, document_id, subject, request_id):
        with self.lock:
            with self.db() as db:
                old = db.execute("SELECT * FROM documents WHERE document_id=? AND state='active'", (document_id,)).fetchone()
                if not old:
                    return None
                key = old["active_key"]
                db.execute("UPDATE documents SET state='retired',active_key=NULL,chunks=0,updated_at=? WHERE document_id=?", (now(), document_id))
                db.execute("UPDATE revisions SET state='retired' WHERE index_key=?", (key,))
                self._audit(db, subject, request_id, "retire", "retired", {"document_id": document_id, "version": old["version"]})
            with self.db() as db:
                purged = self._purge(db, key)
            return {"document_id": document_id, "state": "retired", "cleanup_pending": not purged}

    def purge_inactive(self, subject, request_id):
        with self.lock, self.db() as db:
            rows = db.execute("SELECT index_key FROM revisions WHERE state!='active' AND purged=0").fetchall()
            purged = sum(self._purge(db, r["index_key"]) for r in rows)
            details = {"purged": purged, "pending": len(rows)-purged}
            self._audit(db, subject, request_id, "purge", "complete" if not details["pending"] else "pending", details)
            return details

    def retrieve(self, question, top_k, subject, request_id):
        with self.lock:
            keys = self.active_keys()
            scoped = scoped_question(question, self.workspace)
            hits = service.retrieve_evidence(scoped, top_k, store=self.store, active_keys=keys) if keys and scoped else []
            self.record(subject, request_id, "retrieve", "complete", {"sources": len(hits)})
            return service.format_sources(hits)

    def query(self, question, top_k, subject, request_id):
        started = time.perf_counter()
        # Single-worker pilot: serialize publication/retirement and query, preventing
        # stale revision selection across catalog and vector storage.
        with self.lock:
            try:
                keys = self.active_keys()
                scoped = scoped_question(question, self.workspace)
                # A named foreign workspace must never reroute retrieval or
                # accidentally apply this workspace's policy to that customer.
                if scoped is None:
                    from .guardrails import REFUSAL
                    result = {"answer": REFUSAL, "sources": [], "status": "insufficient_evidence", "answer_method": "none"}
                else:
                    result = service.answer_question(scoped, top_k, store=self.store if keys else None, active_keys=keys)
            except Exception:
                self.record(subject, request_id, "query", "error", {"latency_ms": round((time.perf_counter()-started)*1000, 2)})
                raise
            result["query_id"] = request_id
            self.record(subject, request_id, "query", result["status"], {
                "latency_ms": round((time.perf_counter()-started)*1000, 2),
                "answer_method": result["answer_method"], "sources": len(result["sources"]),
                "fallback_reason": result.get("fallback_reason")
            })
            return result

    def leave_feedback(self, query_id, subject, helpful, reason, request_id):
        with self.db() as db:
            original = db.execute("SELECT 1 FROM audit WHERE action='query' AND request_id=? AND subject=? AND status!='error'",
                                  (query_id, subject)).fetchone()
            if not original:
                return False
            db.execute("""INSERT INTO feedback VALUES(?,?,?,?,?)
                          ON CONFLICT(query_id,subject) DO UPDATE SET helpful=excluded.helpful,
                          reason=excluded.reason,updated_at=excluded.updated_at""",
                       (query_id, subject, int(helpful), reason, now()))
            self._audit(db, subject, request_id, "feedback", "recorded", {"query_id": query_id, "helpful": helpful, "reason": reason})
            return True

    def metrics(self):
        with self.db() as db:
            # Aggregate in SQLite rather than materializing every historical
            # audit event into Python memory. SQLite still scans/sorts the
            # relevant history; managed retention/telemetry remain future work.
            q = db.execute("""
                SELECT COUNT(*) AS queries,
                       COALESCE(SUM(status='answered'),0) AS answered,
                       COALESCE(SUM(status='error'),0) AS errors,
                       COALESCE(SUM(status IN ('insufficient_evidence','invalid_citation')),0) AS refused,
                       COALESCE(SUM(status='blocked'),0) AS blocked,
                       COALESCE(SUM(json_extract(details,'$.answer_method')='extractive_fallback'),0) AS fallback,
                       COALESCE(SUM(json_extract(details,'$.fallback_reason')='provider_unavailable'),0) AS unavailable,
                       COALESCE(AVG(COALESCE(json_extract(details,'$.latency_ms'),0)),0) AS avg_latency
                FROM audit WHERE action='query'
            """).fetchone()
            docs = db.execute("SELECT COUNT(*),COALESCE(SUM(chunks),0) FROM documents WHERE state='active'").fetchone()
            feedback = db.execute("SELECT COUNT(*),COALESCE(SUM(helpful),0) FROM feedback").fetchone()
            pending = db.execute("SELECT COUNT(*) FROM revisions WHERE state!='active' AND purged=0").fetchone()[0]
            reasons = {r[0]: r[1] for r in db.execute("SELECT reason,COUNT(*) FROM feedback GROUP BY reason")}
            p95 = 0
            if q["queries"]:
                p95 = db.execute("""
                    SELECT COALESCE(json_extract(details,'$.latency_ms'),0) AS latency
                    FROM audit WHERE action='query' ORDER BY latency LIMIT 1 OFFSET ?
                """, ((95*q["queries"]+99)//100-1,)).fetchone()[0]
            return {"queries": q["queries"], "answered_queries": q["answered"],
                    "errors": q["errors"], "refused_queries": q["refused"],
                    "blocked_queries": q["blocked"], "fallback_answers": q["fallback"],
                    "provider_unavailable": q["unavailable"],
                    "average_query_latency_ms": round(q["avg_latency"], 2),
                    "p95_query_latency_ms": p95,
                    "active_documents": docs[0], "active_chunks": docs[1], "cleanup_pending": pending,
                    "feedback_count": feedback[0], "helpful_count": feedback[1], "feedback_reasons": reasons}

    def audit(self, limit):
        with self.db() as db:
            return [{**dict(r), "details": json.loads(r["details"])} for r in db.execute(
                "SELECT at,request_id,subject,action,status,details FROM audit ORDER BY id DESC LIMIT ?", (limit,))]


_cache = {}
_cache_lock = Lock()


def get_workspace(workspace):
    key = (config.CHROMA_DIR, workspace, config.RETRIEVAL_BACKEND)
    with _cache_lock:
        if key not in _cache:
            _cache[key] = Workspace(*key)
        return _cache[key]
