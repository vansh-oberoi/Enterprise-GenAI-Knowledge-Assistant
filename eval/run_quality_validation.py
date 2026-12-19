"""Fresh corpus after the initial candidate design; compares both implementations."""
import argparse,json,os,sys,tempfile,uuid
from pathlib import Path
from unittest.mock import patch
p=argparse.ArgumentParser();p.add_argument("--repo",type=Path,default=Path(__file__).resolve().parents[1]);p.add_argument("--output",type=Path,required=True);args=p.parse_args()
os.environ.update(RETRIEVAL_BACKEND="sqlite-hash",GENERATION_MODE="extractive",MAX_DISTANCE="0.82")
sys.path.insert(0,str(args.repo.resolve()))
from app.governance import Workspace
from app.retrieval import SQLiteHashStore
from app import service,ingestion
results=[]
def run(cid,label,fn):
    try:ok,observed=fn()
    except Exception as exc:ok,observed=False,str(exc)
    results.append(dict(id=cid,description=label,passed=bool(ok),observed=observed))
    print("PASS" if ok else "FAIL",cid,label,str(observed)[:200])
def query(w,q,expected=(),refuse=False):
    r=w.query(q,5,"reader",uuid.uuid4().hex)
    return (r["status"]=="insufficient_evidence" and not r["sources"] if refuse else r["status"]=="answered" and all(x in r["answer"] for x in expected)),r["answer"]
with tempfile.TemporaryDirectory(prefix="fresh-quality-") as d:
    w=Workspace(d,"tenant-lark","sqlite-hash")
    w.ingest([
        ("backup.txt",b"Payroll recovery-point objective is 12 minutes. Messaging recovery-time objective is 6 hours."),
        ("warehouse.txt",b"Warehouse recovery-point objective is 9 minutes. Warehouse recovery-time objective is 2 hours."),
        ("printer.txt",b"Printer priority-one incident response SLA is 17 minutes."),
        ("access.txt",b"Customer data retention is 25 days. Security cameras are not permitted in the break room."),
        ("expense.txt",b"Expense claims above 5000 INR are reviewed by the finance lead. Expense claims below 5000 INR are reviewed by the team lead."),
        ("shipping.txt",b"Shipping lead time is 3 business days."),
        ("extra.txt",b"Shipping lead time is 8 business days."),
        ("trailing.txt",b"Supplier registration requires tax identification."),
    ],"curator","seed")
    cases=[
        ("F01","Known payroll RPO", "What is the payroll RPO?",("12 minutes",),False),
        ("F02","Missing payroll RTO must not use Messaging or Warehouse", "What is the payroll RTO?",(),True),
        ("F03","Compound missing one subject-specific fact refuses", "What are payroll RPO and RTO?",(),True),
        ("F04","Both warehouse objectives answered", "What are the warehouse RPO and RTO?",("9 minutes","2 hours"),False),
        ("F05","Wrong lowercase tenant refuses","What is the printer priority-one incident response SLA for tenant otter?",(),True),
        ("F06","Quoted own tenant supported","What is the printer priority-one incident response SLA for tenant 'lark'?",("17 minutes",),False),
        ("F07","Generic customer data is not a named tenant","What is the retention period for customer data?",("25 days",),False),
        ("F08","Known above threshold","Who reviews expense claims above 5000 INR?",("finance lead",),False),
        ("F09","Unspecified numeric threshold conservatively refuses","Who reviews expense claims above 6000 INR?",(),True),
        ("F10","Exact known boundary is unaddressed","Who reviews expense claims of exactly 5000 INR?",(),True),
        ("F11","Same subject with conflicting values refuses","What is the shipping lead time?",(),True),
        ("F12","Unrelated policy remains available","What is required for supplier registration?",("tax identification",),False),
    ]
    for cid,label,q,value,refuse in cases:run(cid,label,lambda q=q,value=value,refuse=refuse:query(w,q,value,refuse))
    def csv_test(data,expected=None,reject=False):
        try:u=ingestion.extract_file("file.csv",data)
        except ValueError:return reject,"rejected"
        return not reject and expected(u),u
    run("F13","UTF-8 BOM and CRLF supported",lambda:csv_test(b"\xef\xbb\xbfkey,value\r\n0007,NA\r\n",lambda u:u[0]["metadata"]["row"]==2 and "0007" in u[0]["text"] and "NA" in u[0]["text"]))
    run("F14","Multiline quotation and blank line keep physical source row",lambda:csv_test(b"key,value\nA,\"line1\nline2\"\n\nB,second\n",lambda u:u[1]["metadata"]["row"]==5))
    run("F15","Empty header name rejected",lambda:csv_test(b"key,\nA,B\n",reject=True))
    run("F16","Invalid UTF-8 CSV rejected",lambda:csv_test(b"key,val\nA,\xff\n",reject=True))
    store=SQLiteHashStore(str(Path(d)/"provider"))
    store.add_chunks([{"text":"Annual leave allowance is 21 working days. Temporary workers are not eligible for relocation assistance.","metadata":{"source":"hr.txt"}}])
    def model(q,reply,method,forbidden=None):
        with patch.object(service,"GENERATION_MODE","llm"),patch.object(service,"ENABLE_EXTRACTIVE_FALLBACK",True),patch.object(service,"generate_answer",return_value=reply):
            r=service.answer_question(q,store=store)
        return r["answer_method"]==method and (not forbidden or forbidden not in r["answer"]),r
    q="What is the annual leave allowance?"
    run("F17","Source-backed shorter response preserved",lambda:model(q,"21 working days [S1].","llm"))
    run("F18","Wrong working/calendar unit not accepted",lambda:model(q,"21 calendar days [S1].","extractive_fallback","calendar days"))
    run("F19","Fabricated value absent from citation not accepted",lambda:model(q,"Annual leave allowance is 30 working days [S1].","extractive_fallback","30 working days"))
    run("F20","Negation mismatch rejected",lambda:model("Are temporary workers eligible for relocation assistance?","Temporary workers are eligible for relocation assistance [S1].","extractive_fallback"))
    run("F21","Citation followed by unsupported sentence rejected",lambda:model(q,"21 working days [S1]. Employees receive a bonus.","extractive_fallback","bonus"))
    run("F22","Answer with supported first claim and invented second claim rejects both",lambda:model(q,"Annual leave allowance is 21 working days and employees receive a bonus [S1].","extractive_fallback","bonus"))
args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(json.dumps(results,indent=2))
print("TOTAL",sum(x["passed"] for x in results),"/",len(results))
