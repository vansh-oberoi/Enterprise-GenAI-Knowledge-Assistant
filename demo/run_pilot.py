"""Execute a two-client governance acceptance scenario against a running API.

Only synthetic policy values and result metadata are saved; no tokens are written.
Requires a fresh governed pilot index, generated demo identities and extractive mode.
"""
import argparse
import json
from pathlib import Path
from time import perf_counter
import requests


def run(url, tokens):
    rows=[]
    def call(user, method, path, **kwargs):
        headers={"X-API-Token":tokens[user]} if user else {}
        response=requests.request(method,url.rstrip("/") + path,headers=headers,timeout=120,**kwargs)
        return response.status_code,response.json()
    def check(name, status, predicate, evidence=None):
        rows.append({"case":name,"http_status":status,"passed":bool(predicate),"evidence":evidence})
    def publish(user, amount):
        return call(user,"POST","/ingest",files={"files":("incident_sla.txt",f"Incident response SLA is {amount} minutes.".encode(),"text/plain")})
    def query(user):
        return call(user,"POST","/query",json={"question":"What is the incident response SLA?"})
    s,_=call(None,"GET","/me");check("unauthenticated request rejected",s,s==401)
    s,_=publish("alpha-reader",10);check("reader cannot publish",s,s==403)
    s,a=publish("alpha-curator",15);check("alpha policy published",s,s==200 and a.get("files",[{}])[0].get("version")==1)
    doc=a["files"][0]["document_id"]
    s,b=publish("beta-admin",90);check("beta same-name policy published",s,s==200 and b.get("files",[{}])[0].get("version")==1)
    s,ra=query("alpha-reader");check("alpha isolated answer",s,s==200 and "15 minutes" in ra["answer"] and "90 minutes" not in json.dumps(ra),ra.get("answer"))
    s,rb=query("beta-reader");check("beta isolated answer",s,s==200 and "90 minutes" in rb["answer"] and "15 minutes" not in json.dumps(rb),rb.get("answer"))
    feedback={"query_id":ra["query_id"],"helpful":True,"reason":"helpful"}
    s,_=call("beta-reader","POST","/feedback",json=feedback);check("cross-client feedback rejected",s,s==404)
    s,_=call("alpha-reader","POST","/feedback",json=feedback);check("answer owner feedback stored",s,s==200)
    s,_=call("alpha-reader","GET","/audit");check("reader cannot inspect audit",s,s==403)
    s,c=publish("alpha-curator",15);check("identical upload is idempotent",s,s==200 and c["files"][0]["status"]=="unchanged")
    s,c=publish("alpha-curator",45);check("new revision activated",s,s==200 and c["files"][0]["version"]==2)
    s,r=query("alpha-reader");check("superseded evidence excluded",s,s==200 and "45 minutes" in r["answer"] and "15 minutes" not in json.dumps(r),r.get("answer"))
    s,h=call("alpha-reader","GET",f"/documents/{doc}/versions");check("version history exposed",s,s==200 and [v["state"] for v in h["versions"]]==["active","superseded"],h.get("versions"))
    s,_=call("alpha-reader","DELETE",f"/documents/{doc}");check("reader cannot retire document",s,s==403)
    s,r=call("alpha-curator","DELETE",f"/documents/{doc}");check("curator retires document",s,s==200 and r["state"]=="retired",r)
    s,r=query("alpha-reader");check("retired evidence is unavailable",s,s==200 and r["status"]=="insufficient_evidence",r.get("answer"))
    s,r=query("beta-reader");check("beta unaffected by alpha retirement",s,s==200 and "90 minutes" in r["answer"],r.get("answer"))
    s,m=call("alpha-admin","GET","/metrics");check("workspace audit-derived quality metrics",s,s==200 and m["feedback_count"]==1 and m["active_documents"]==0,m)
    s,events=call("alpha-admin","GET","/audit");check("audit scope and content minimization",s,s==200 and all(e["subject"].startswith("alpha-") for e in events["events"]) and "What is the incident" not in json.dumps(events),{"events":len(events.get("events",[]))})
    return rows


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--api-url",default="http://127.0.0.1:8000")
    p.add_argument("--tokens",default=".local/pilot/workspace-tokens.json")
    p.add_argument("--output",default="eval/results/workspace_pilot.json")
    args=p.parse_args()
    started=perf_counter()
    result=run(args.api_url,json.loads(Path(args.tokens).read_text()))
    report={"mode":"sqlite-hash / extractive, two fictional client workspaces", "cases_total":len(result),
            "passed":sum(c["passed"] for c in result),"elapsed_seconds":round(perf_counter()-started,3),"cases":result}
    Path(args.output).parent.mkdir(parents=True,exist_ok=True)
    Path(args.output).write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps({k:v for k,v in report.items() if k!="cases"},indent=2))
    if report["passed"] != report["cases_total"]:
        raise SystemExit(1)
