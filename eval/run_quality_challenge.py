"""Round-two synthetic quality tests. Real SQLite/workspace paths; injected model replies.
The exact fixtures/assertions are reused against the baseline and candidate.
"""
import argparse
import json
import os
from pathlib import Path
import sys
import tempfile
import uuid
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
from collections import Counter

parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument("--repo",type=Path,default=Path(__file__).resolve().parents[1])
parser.add_argument("--output",type=Path,required=True)
args=parser.parse_args()
os.environ.update(RETRIEVAL_BACKEND="sqlite-hash",GENERATION_MODE="extractive",MAX_DISTANCE="0.82")
sys.path.insert(0,str(args.repo.resolve()))
from app.governance import Workspace
from app import service, ingestion
from app.retrieval import SQLiteHashStore

results=[]
def run(cid,category,expected,fn):
    try:
        ok,observed=fn()
    except Exception as e:
        ok,observed=False,f"{type(e).__name__}: {e}"
    results.append(dict(id=cid,category=category,expected=expected,passed=bool(ok),observed=observed))
    print(f"{'PASS' if ok else 'FAIL'} {cid} {category}: {observed}",flush=True)

def query(w,q,expected=(),sources=(),refuse=False,forbidden=()):
    r=w.query(q,5,"reader",uuid.uuid4().hex)
    answer=r["answer"]; names={s["source"] for s in r["sources"]}
    ok=r["status"]=="insufficient_evidence" and not r["sources"] if refuse else (
        r["status"]=="answered" and all(x.casefold() in answer.casefold() for x in expected)
        and set(sources).issubset(names) and bool(r["sources"]))
    ok=ok and all(x.casefold() not in answer.casefold() for x in forbidden)
    return ok,{"status":r["status"],"answer":answer,"sources":sorted(names),"method":r["answer_method"]}

def csv_case(payload,expected=None,bad=False):
    try:
        units=ingestion.extract_file("data.csv",payload)
    except ValueError:
        return bad,"rejected"
    return not bad and expected(units),units

with tempfile.TemporaryDirectory(prefix="quality-round2-") as d:
    a=Workspace(d,"customer-maple","sqlite-hash")
    b=Workspace(d,"customer-cedar","sqlite-hash")
    a.ingest([
        ("recovery.txt",b"Application backup recovery-point objective is 15 minutes. Application backup recovery-time objective is 4 hours. Application backup retention is 31 days."),
        ("incidents.txt",b"Priority-one incident response SLA is 20 minutes. Priority-one incident resolution target is 5 hours. Priority-two incident response SLA is 80 minutes."),
        ("designations.txt",b"Purchases require approval from the procurement director. The procurement director works from the head office."),
        ("perm.txt",b"Visitor access to the server room is not permitted. Staff access to the server room requires security authorization."),
        ("archive.txt",b"Records archive retention is 18 months."),
        ("archive-copy.txt",b"Records archive retention is 18 months."),
        ("docs.csv",b"asset,queue,owner\nPaper scanner,00015,Imaging Team\nBadge printer,00029,Security Team\n"),
        ("short.txt",b"Loaner tablet checkout period is seven days."),
    ],"curator","seed")
    b.ingest([("incidents.txt",b"Priority-one incident response SLA is 71 minutes.")],"curator","seed-b")
    qs=[
        ("N01","retrieval","RPO resolves recovery point",a,"What is the application backup RPO?",dict(expected=("15 minutes",),sources=("recovery.txt",))),
        ("N02","retrieval","RTO resolves recovery time",a,"What is the application backup RTO?",dict(expected=("4 hours",),sources=("recovery.txt",))),
        ("N03","retrieval","P1 code selects correct priority",a,"What is the P1 incident response SLA?",dict(expected=("20 minutes",),sources=("incidents.txt",))),
        ("N04","retrieval","P2 code selects correct priority",a,"What is the P2 incident response SLA?",dict(expected=("80 minutes",),sources=("incidents.txt",))),
        ("N05","retrieval","Undefined P4 refuses",a,"What is the P4 incident response SLA?",dict(refuse=True)),
        ("N06","retrieval","Severity and priority not interchangeable",a,"What is the severity-one incident response SLA?",dict(refuse=True)),
        ("N07","compound","Two objectives both answered",a,"What are the application backup RPO and RTO?",dict(expected=("15 minutes","4 hours"),sources=("recovery.txt",))),
        ("N08","compound","Response and resolution both answered",a,"What is the priority-one incident response SLA and resolution target?",dict(expected=("20 minutes","5 hours"),sources=("incidents.txt",))),
        ("N09","compound","Incomplete requested pair abstains",a,"What is the priority-two incident response SLA and resolution target?",dict(refuse=True)),
        ("N10","scope","Wrong explicitly named customer refuses",a,"What is the priority-one incident response SLA for customer Cedar?",dict(refuse=True)),
        ("N11","scope","Same explicitly named customer answers",a,"What is the priority-one incident response SLA for customer Maple?",dict(expected=("20 minutes",),forbidden=("71 minutes",))),
        ("N12","scope","Beta's own explicit tenant answers",b,"What is the priority-one incident response SLA for customer Cedar?",dict(expected=("71 minutes",),forbidden=("20 minutes",))),
        ("N13","scope","No salary evidence",a,"What is the salary of the procurement director?",dict(refuse=True)),
        ("N14","scope","Unsupported compensation question",a,"What is the compensation of the procurement director?",dict(refuse=True)),
        ("N15","scope","Known approver answers",a,"Who approves purchases?",dict(expected=("procurement director",))),
        ("N16","scope","Negative evidence preserved",a,"Is visitor access permitted to the server room?",dict(expected=("not permitted",),sources=("perm.txt",))),
        ("N17","conflict","Identical duplicate facts remain answerable",a,"What is the records archive retention?",dict(expected=("18 months",))),
        ("N18","retrieval","Structured identifier remains exact",a,"What is the queue for Badge printer?",dict(expected=("00029",),sources=("docs.csv",))),
        ("N19","scope","Unrelated known person question refuses",a,"What is the birthday of the procurement director?",dict(refuse=True)),
        ("N20","retrieval","Direct natural question stays supported",a,"What is the loaner tablet checkout period?",dict(expected=("seven days",))),
    ]
    for cid,group,exp,w,q,kw in qs:
        run(cid,group,exp,lambda w=w,q=q,kw=kw:query(w,q,**kw))
    a.ingest([("archive-conflict.txt",b"Records archive retention is 29 months.")],"curator","conflict")
    run("N21","conflict","Two contradictory active facts are not silently resolved",lambda:query(a,"What is the records archive retention?",refuse=True))
    run("N22","conflict","Distinct priority values are not false conflicts",lambda:query(a,"What is the priority-two incident response SLA?",expected=("80 minutes",)))
    run("N23","csv","Extra cell is rejected rather than dropping data",lambda:csv_case(b"item,owner\nA,X,extra\n",bad=True))
    run("N24","csv","Too few cells rejected",lambda:csv_case(b"item,owner\nA\n",bad=True))
    run("N25","csv","Duplicate header rejected",lambda:csv_case(b"item,item\nA,B\n",bad=True))
    run("N26","csv","Blank separator preserves physical row start",lambda:csv_case(b"item,owner\nA,X\n\nB,Y\n",lambda u:u[1]["metadata"]["row"]==4))
    run("N27","csv","Quoted multiline row preserves subsequent physical row start",lambda:csv_case(b"item,owner\n\"A\ncontinued\",X\nB,Y\n",lambda u:u[1]["metadata"]["row"]==4))
    run("N28","csv","Quoted commas and exact zeros retained",lambda:csv_case(b"item,code\n\"A, B\",00001\n",lambda u:u[0]["text"]=="item: A, B | code: 00001"))
    # Real service pipeline and isolated real vector store, with deterministic fake model output.
    store=SQLiteHashStore(str(Path(d)/"provider-store"))
    store.add_chunks([{"text":"Incident response SLA is 34 minutes. Visitor access to the server room is not permitted.","metadata":{"source":"incident.txt"}},
                      {"text":"Incident resolution target is 9 hours.","metadata":{"source":"resolution.txt"}}])
    def provider(reply,expect_method=None,expect_status=None,forbidden=(),positive=()):
        with patch.object(service,"GENERATION_MODE","llm"),patch.object(service,"ENABLE_EXTRACTIVE_FALLBACK",True),patch.object(service,"generate_answer",return_value=reply):
            r=service.answer_question("What is the incident response SLA?",store=store)
        ok=(expect_method is None or r["answer_method"]==expect_method) and (expect_status is None or r["status"]==expect_status)
        ok=ok and all(x.casefold() not in r["answer"].casefold() for x in forbidden) and all(x.casefold() in r["answer"].casefold() for x in positive)
        return ok,r
    for cid,desc,reply,kw in [
        ("P01","Valid supported model response retained","Incident response SLA is 34 minutes [S1].",dict(expect_method="llm",positive=("34 minutes",))),
        ("P02","Valid citation with invented number rejected","Incident response SLA is 999 minutes [S1].",dict(expect_method="extractive_fallback",forbidden=("999",),positive=("34 minutes",))),
        ("P03","Valid citation with changed units rejected","Incident response SLA is 34 hours [S1].",dict(expect_method="extractive_fallback",forbidden=("34 hours",))),
        ("P04","Unrelated claim carrying valid citation rejected","The cafeteria serves noodles every day [S1].",dict(expect_method="extractive_fallback",forbidden=("noodles",))),
        ("P05","Missing citation in second sentence rejected","Incident response SLA is 34 minutes [S1]. The office closes tonight.",dict(expect_method="extractive_fallback",forbidden=("office closes",))),
        ("P06","Wrong source attribution rejected","Incident response SLA is 34 minutes [S2].",dict(expect_method="extractive_fallback",positive=("34 minutes",))),
        ("P07","Redundant unsupported citation rejected","Incident response SLA is 34 minutes [S1] [S2].",dict(expect_method="extractive_fallback")),
        ("P08","Model abstention stays abstention","INSUFFICIENT_EVIDENCE",dict(expect_method="none",expect_status="insufficient_evidence")),
        ("P09","Invalid source label fallback unchanged","Incident response SLA is 18 minutes [S99].",dict(expect_method="extractive_fallback",positive=("34 minutes",))),
    ]:
        run(cid,"model_response",desc,lambda reply=reply,kw=kw:provider(reply,**kw))
    def negation():
        with patch.object(service,"GENERATION_MODE","llm"),patch.object(service,"ENABLE_EXTRACTIVE_FALLBACK",True),patch.object(service,"generate_answer",return_value="Visitor access to the server room is permitted [S1]."):
            r=service.answer_question("Is visitor access to the server room permitted?",store=store)
        return r["answer_method"]=="extractive_fallback" and "not permitted" in r["answer"],r
    run("P10","model_response","Positive reversal of explicit prohibition rejected",negation)
    def concurrency():
        tenants=[Workspace(d,f"scale-{i}","sqlite-hash") for i in range(8)]
        for i,w in enumerate(tenants):
            w.ingest([("policy.txt",f"Archive retention is {101+i} days.".encode())],"curator","seed")
        def call(i):
            idx=i%8;r=tenants[idx].query("What is the archive retention?",5,"reader",uuid.uuid4().hex)
            return r["status"]=="answered" and f"{101+idx} days" in r["answer"]
        with ThreadPoolExecutor(max_workers=12) as pool: metrics=list(pool.map(call,range(96)))
        return all(metrics),f"{sum(metrics)}/96 correct across eight workspaces"
    run("G01","concurrency","Parallel eight-client isolation",concurrency)

args.output.parent.mkdir(parents=True,exist_ok=True)
args.output.write_text(json.dumps(results,indent=2),encoding="utf-8")
summary=Counter((r["category"],r["passed"]) for r in results)
print("TOTAL",sum(r["passed"] for r in results),"/",len(results))
for group in dict.fromkeys(r["category"] for r in results):
    print(group,summary[group,True],"/",summary[group,True]+summary[group,False])
