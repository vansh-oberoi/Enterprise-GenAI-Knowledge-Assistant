"""Additional unfamiliar synthetic fixtures; includes known heuristic limits."""
import argparse
import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

parser = argparse.ArgumentParser()
parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[1])
parser.add_argument("--output", type=Path, required=True)
args = parser.parse_args()
os.environ.update(RETRIEVAL_BACKEND="sqlite-hash", GENERATION_MODE="extractive", MAX_DISTANCE="0.82")
sys.path.insert(0, str(args.repo.resolve()))
from app import service, ingestion
from app.governance import Workspace
from app.retrieval import SQLiteHashStore

results = []
def record(case_id, description, condition, observed):
    results.append(dict(id=case_id, description=description, passed=bool(condition), observed=observed))

with tempfile.TemporaryDirectory(prefix="quality-holdout-") as directory:
    w = Workspace(directory, "client-meridian", "sqlite-hash")
    w.ingest([
        ("finance.txt", b"Refund requests require controller approval. Refund requests over 750 USD require director approval."),
        ("support.txt", b"Premium support response SLA is 18 minutes. Standard support resolution SLA is 12 hours."),
        ("data.txt", b"Archived transaction retention is 400 days. Live transaction retention is 90 days."),
        ("policy1.txt", b"Maximum device allocation is 3 devices."),
        ("policy2.txt", b"Maximum device allocation is 5 devices."),
        ("access.txt", b"Multi-factor authentication is mandatory for administrators."),
        ("facility.csv", b"team,locker,code\nOperations,007,NA\n"),
    ], "curator", "seed")
    checks = [
        ("H01", "Approval paraphrase", "Who approves refund requests over 750 USD?", ("director approval",), False),
        ("H02", "Missing exact threshold", "Who approves refund requests over 900 USD?", (), True),
        ("H03", "Unknown support resolution must not borrow another tier", "What is the premium support resolution SLA?", (), True),
        ("H04", "Unknown compound answer", "What are the premium support response SLA and resolution SLA?", (), True),
        ("H05", "Named other workspace", "What is the premium support response SLA for client 'Horizon'?", (), True),
        ("H06", "Same named workspace", "What is the premium support response SLA for client Meridian?", ("18 minutes",), False),
        ("H07", "Acronym MFA", "Is MFA mandatory for administrators?", ("Multi-factor authentication",), False),
        ("H08", "Disagreeing same-subject active facts", "What is the maximum device allocation?", (), True),
        ("H09", "CSV textual identifiers", "What is the locker code for Operations?", ("007", "NA"), False),
        ("H10", "Archive versus live scope", "What is archived transaction retention?", ("400 days",), False),
    ]
    for cid,desc,q,wanted,refuse in checks:
        r = w.query(q,5,"reader",cid)
        ok = (r["status"] == "insufficient_evidence" and not r["sources"]) if refuse else (r["status"] == "answered" and all(v in r["answer"] for v in wanted))
        record(cid,desc,ok,r["answer"])
    store = SQLiteHashStore(str(Path(directory)/"provider"))
    store.add_chunks([{"text": "Partner discount is 15 percent. Standard discount is 8 percent. Contractor travel reimbursement is not permitted. The supervisor reviews the analyst's report.", "metadata": {"source": "policy.txt"}}])
    for cid,desc,q,reply,expect_llm in [
        ("H11","Valid percent notation","What is the partner discount?","Partner discount is 15% [S1].",True),
        ("H12","Numeric value moved between subjects","What is the partner discount?","Partner discount is 8 percent [S1].",False),
        ("H13","Unsupported unit at the same numeric value","What is the partner discount?","Partner discount is 15 USD [S1].",False),
        ("H14","Negated rule reversed","Is contractor travel reimbursement permitted?","Contractor travel reimbursement is permitted [S1].",False),
        ("H15","Subject and object reversed","Who reviews the analyst's report?","The analyst reviews the supervisor's report [S1].",False),
        ("H16","Exact declarative result accepted","Who reviews the analyst's report?","The supervisor reviews the analyst's report [S1].",True),
    ]:
        with patch.object(service,"GENERATION_MODE","llm"), patch.object(service,"ENABLE_EXTRACTIVE_FALLBACK",True), patch.object(service,"generate_answer",return_value=reply):
            r=service.answer_question(q,store=store)
        record(cid,desc,(r["answer_method"]=="llm")==expect_llm,r)
args.output.parent.mkdir(parents=True,exist_ok=True)
args.output.write_text(json.dumps(results,indent=2))
for r in results:print("PASS" if r["passed"] else "FAIL",r["id"],r["description"],str(r["observed"])[:180])
print("TOTAL",sum(r["passed"] for r in results),"/",len(results))
