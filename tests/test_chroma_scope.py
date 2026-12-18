"""Real Chroma persistence/predicate test using a deterministic test encoder (not MiniLM)."""
import numpy as np
import pytest

from app.retrieval import KnowledgeStore


class TestEncoder:
    __test__=False

    def encode(self, texts, **kwargs):
        return np.array([[1.0, 0.0, 0.0] if "incident" in t.lower() else [0.0, 1.0, 0.0] for t in texts],dtype=float)


def test_real_chroma_scoped_revision_filter(tmp_path):
    pytest.importorskip("chromadb")
    alpha=KnowledgeStore(str(tmp_path/"alpha"),model=TestEncoder())
    beta=KnowledgeStore(str(tmp_path/"beta"),model=TestEncoder())
    def chunk(text,key):
        return {"text":text, "metadata":{"source":"policy.txt","index_key":key,"chunk_start":0}}
    alpha.add_chunks([chunk("incident SLA 15 minutes","old")])
    alpha.add_chunks([chunk("incident SLA 45 minutes","new")])
    beta.add_chunks([chunk("incident SLA 90 minutes","other")])
    assert alpha.search("incident",1,active_keys=["new"])[0]["text"]=="incident SLA 45 minutes"
    assert beta.search("incident",1,active_keys=["other"])[0]["text"]=="incident SLA 90 minutes"
    assert alpha.search("incident",3,active_keys=["other"])==[]
    alpha.delete_key("old")
    assert len(alpha.search("incident",3))==1
    assert alpha.search("incident",3,active_keys=[])==[]
    reopened=KnowledgeStore(str(tmp_path/"alpha"),model=TestEncoder())
    assert reopened.search("incident",1,active_keys=["new"])[0]["text"]=="incident SLA 45 minutes"
