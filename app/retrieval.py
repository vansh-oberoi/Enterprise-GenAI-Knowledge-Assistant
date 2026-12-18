"""Persistent semantic retrieval plus an explicitly labelled offline lexical baseline."""
import hashlib
import heapq
from contextlib import closing
import json
import math
import re
import sqlite3
from collections import Counter
from pathlib import Path
from threading import Lock

from .config import CHROMA_DIR, EMBEDDING_MODEL, RETRIEVAL_BACKEND

COLLECTION_NAME = 'enterprise_knowledge'
STOPWORDS = set("a an the to of in on by for with is are was were be been do does did what which who how when where why and or as at from can could should would it its they their this that these those about".split())


def terms(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    return [w[:-1] if len(w) > 4 and w.endswith("s") else w for w in words if w not in STOPWORDS]


def chunk_id(item: dict) -> str:
    """Stable identity includes full provenance, including page, table or CSV row."""
    payload = json.dumps(item["metadata"], sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode()).hexdigest()


def _hash_vector(text: str) -> dict[int, float]:
    counts = Counter(int.from_bytes(hashlib.blake2b(word.encode(), digest_size=4).digest(), "big") % 8192
                     for word in terms(text))
    norm = math.sqrt(sum(v*v for v in counts.values()))
    return {k: v/norm for k, v in counts.items()} if norm else {}


class SQLiteHashStore:
    """Small-corpus offline baseline; hashed bag-of-words, not neural semantic embeddings."""
    def __init__(self, path: str):
        directory = Path(path)
        directory.mkdir(parents=True, exist_ok=True)
        self.db_path = directory / "offline_vectors.sqlite3"
        with closing(self._connect()) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS chunks (id TEXT PRIMARY KEY, source TEXT, text TEXT, metadata TEXT, vector TEXT)")
            db.execute("CREATE INDEX IF NOT EXISTS chunks_source_idx ON chunks(source)")

    def _connect(self):
        return sqlite3.connect(self.db_path, timeout=30)

    def add_chunks(self, chunks: list[dict], batch_size: int = 64) -> int:
        if not chunks:
            return 0
        rows = [(chunk_id(c), c["metadata"].get("index_key", c["metadata"]["source"]), c["text"], json.dumps(c["metadata"]),
                 json.dumps(_hash_vector(c["text"]))) for c in chunks]
        # Atomic replacement per source also removes stale chunks.
        with closing(self._connect()) as db, db:
            for source in {r[1] for r in rows}:
                db.execute("DELETE FROM chunks WHERE source=?", (source,))
            db.executemany("INSERT INTO chunks VALUES (?, ?, ?, ?, ?)", rows)
        return len(rows)

    def delete_key(self, index_key: str) -> None:
        with closing(self._connect()) as db, db:
            db.execute("DELETE FROM chunks WHERE source=?", (index_key,))

    def search(self, question: str, top_k: int = 5, active_keys=None) -> list[dict]:
        if active_keys is not None and not active_keys:
            return []
        query = _hash_vector(question)
        if not query:
            return []
        with closing(self._connect()) as db, db:
            if active_keys is None:
                rows = db.execute("SELECT id, text, metadata, vector FROM chunks ORDER BY id")
            else:
                keys = list(active_keys)
                placeholders = ",".join("?" for _ in keys)
                rows = db.execute(f"SELECT id, text, metadata, vector FROM chunks WHERE source IN ({placeholders}) ORDER BY id", keys)

            def scored():
                for identifier, text, metadata, vector in rows:
                    values = json.loads(vector)
                    similarity = sum(v * values.get(str(k), 0) for k, v in query.items())
                    yield {'text': text, 'metadata': json.loads(metadata), 'distance': max(0.0, 1-similarity)}
            # Stream rows and retain only top-k candidates instead of materializing
            # and sorting all chunks. This remains a small-corpus linear scan.
            return heapq.nsmallest(top_k, scored(), key=lambda h: h["distance"])



class KnowledgeStore:
    def __init__(self, path: str = CHROMA_DIR, model=None):
        import chromadb
        self.client = chromadb.PersistentClient(path=path)
        self.collection = self.client.get_or_create_collection(
            name=COLLECTION_NAME, metadata={'hnsw:space': 'cosine'}
        )
        if model is None:
            from sentence_transformers import SentenceTransformer
            model = SentenceTransformer(EMBEDDING_MODEL)
        self.model = model
        self.lock = Lock()

    def add_chunks(self, chunks: list[dict], batch_size: int = 64) -> int:
        if not chunks:
            return 0
        with self.lock:
            sources = {c['metadata']['source'] for c in chunks if 'index_key' not in c['metadata']}
            keys = {c['metadata']['index_key'] for c in chunks if 'index_key' in c['metadata']}
            # Compute vectors first; a failed encoder does not remove existing data.
            embeddings = self.model.encode([c['text'] for c in chunks],
                                           batch_size=batch_size, normalize_embeddings=True).tolist()
            for source in sources:
                self.collection.delete(where={'source': source})
            for key in keys:
                self.collection.delete(where={'index_key': key})
            for offset in range(0, len(chunks), batch_size):
                batch = chunks[offset:offset + batch_size]
                self.collection.upsert(
                    ids=[chunk_id(c) for c in batch],
                    documents=[c['text'] for c in batch],
                    embeddings=embeddings[offset:offset+batch_size],
                    metadatas=[{str(k): v for k, v in c['metadata'].items()
                                if v is not None and isinstance(v, (str, int, float, bool))}
                               for c in batch],
                )
        return len(chunks)

    def delete_key(self, index_key: str) -> None:
        with self.lock:
            self.collection.delete(where={"index_key": index_key})

    def search(self, question: str, top_k: int = 5, active_keys=None) -> list[dict]:
        if active_keys is not None and not active_keys:
            return []
        with self.lock:
            count = self.collection.count()
            if not question.strip() or count == 0:
                return []
            vector = self.model.encode([question], normalize_embeddings=True).tolist()[0]
            result = self.collection.query(
                query_embeddings=[vector], n_results=min(max(1, top_k), count),
                include=['documents', 'metadatas', 'distances'],
                **({'where': {'index_key': {'$in': list(active_keys)}}} if active_keys is not None else {})
            )
        return [{'text': doc, 'metadata': meta or {}, 'distance': distance}
                for doc, meta, distance in zip(result['documents'][0], result['metadatas'][0], result['distances'][0])]


_store = None
_lock = Lock()


def get_store():
    global _store
    with _lock:
        if _store is None:
            _store = SQLiteHashStore(CHROMA_DIR) if RETRIEVAL_BACKEND == 'sqlite-hash' else KnowledgeStore()
    return _store
