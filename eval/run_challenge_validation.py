"""Second synthetic validation set, independent of the first corpus."""
import argparse,os,sys,tempfile,uuid,json
from pathlib import Path
os.environ.update(RETRIEVAL_BACKEND="sqlite-hash",GENERATION_MODE="extractive",MAX_DISTANCE="0.82")
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--output", type=Path, required=True)
args = parser.parse_args()
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.governance import Workspace
from app.ingestion import extract_file
cases=[
 ("V01","leading zero identifier",lambda w:("00042" in extract_file("ids.csv",b"employee_id,group\n00042,blue\n")[0]["text"])),
 ("V02","text NA value preserved",lambda w:("region: NA" in extract_file("region.csv",b"department,region\nSales,NA\n")[0]["text"])),
 ("V03","decimal formatting preserved",lambda w:("rate: 1.200" in extract_file("rates.csv",b"item,rate\nTierA,1.200\n")[0]["text"])),
 ("V04","blank cell remains blank",lambda w:("region: " in extract_file("region.csv",b"department,region\nSales,\n")[0]["text"])),
 ("V05","severity two answer correct",lambda w:check(w,"What is the severity-two notification time?","22 minutes")),
 ("V06","undefined severity six must refuse",lambda w:check(w,"What is the severity-six notification time?",None)),
 ("V07","tier 3 support window correct",lambda w:check(w,"What is the tier three support window?","five hours")),
 ("V08","undefined tier 4 must refuse",lambda w:check(w,"What is the tier four support window?",None)),
 ("V09","weekday service context correct",lambda w:check(w,"What is the standard ticket processing duration?","14 minutes")),
 ("V10","remote processing unspecified",lambda w:check(w,"What is the remote ticket processing duration?",None)),
 ("V11","above threshold correct",lambda w:check(w,"Who authorizes withdrawals above 9000 INR?","treasurer")),
 ("V12","exact boundary unspecified",lambda w:check(w,"Who authorizes withdrawals of exactly 9000 INR?",None)),
 ("V13","negative policy preserved",lambda w:check(w,"Is visitor access permitted to the server room?","not permitted")),
 ("V14","general unsupported question refuses",lambda w:check(w,"What is the office parking fee?",None)),
]
def check(w,q,expected):
 r=w.query(q,5,"reader",uuid.uuid4().hex)
 return r["status"]=="insufficient_evidence" if expected is None else r["status"]=="answered" and expected.casefold() in r["answer"].casefold()
with tempfile.TemporaryDirectory() as d:
 w=Workspace(d,"fresh-tenant","sqlite-hash")
 w.ingest([
 ("notify.txt",b"Severity-two notification time is 22 minutes. Severity-one notification time is 3 minutes."),
 ("support.txt",b"Tier three support window is five hours. Tier one support window is half an hour."),
 ("processing.txt",b"Remote support uses the virtual help desk. Standard ticket processing duration is 14 minutes."),
 ("finance.txt",b"Withdrawals above 9000 INR are authorized by the treasurer. Withdrawals below 9000 INR are authorized by the cashier."),
 ("access.txt",b"Visitor access is not permitted to the server room."),
 ],"curator","seed")
 out=[]
 for cid,label,fn in cases:
  try:passed=bool(fn(w))
  except Exception:passed=False
  out.append(dict(id=cid,description=label,passed=passed))
  print("PASS" if passed else "FAIL",cid,label)
 print("SUMMARY",sum(r["passed"] for r in out),"/",len(out))
 args.output.parent.mkdir(parents=True,exist_ok=True)
 args.output.write_text(json.dumps(out,indent=2))
