"""End-to-end benchmark against a running API. Use an isolated index, not private data."""
import argparse
import json
import math
import os
import tempfile
import time
from pathlib import Path
from statistics import mean, median
from contextlib import ExitStack

import requests
from dotenv import load_dotenv
from demo.fixtures import make_fixtures
from eval.run_eval import score_case
from app.guardrails import CITATION

load_dotenv()


def run_benchmark(api_url: str, top_k: int, output: Path, token: str = "") -> dict:
    url = api_url.rstrip("/")
    session = requests.Session()
    if token:
        session.headers.update({"X-API-Token": token})
    health = session.get(url+"/health", timeout=10)
    health.raise_for_status()
    cases = [json.loads(line) for line in Path(__file__).with_name("benchmark.jsonl").read_text().splitlines() if line.strip()]
    with tempfile.TemporaryDirectory() as directory:
        paths = make_fixtures(Path(directory))
        with ExitStack() as stack:
            payload = [("files", (p.name, stack.enter_context(p.open("rb")), "application/octet-stream")) for p in paths]
            receipt = session.post(url+"/ingest", files=payload, timeout=300)
        receipt.raise_for_status()
        ingestion = receipt.json()
    records = []
    for case in cases:
        body = {"question": case["question"], "top_k": top_k}
        expected = set(case["expected_sources"])
        retrieval = session.post(url+"/retrieve", json=body, timeout=120)
        retrieval.raise_for_status()
        ranked = [s["source"] for s in retrieval.json()["sources"]]
        start = time.perf_counter()
        response = session.post(url+"/query", json=body, timeout=180)
        response.raise_for_status()
        latency = (time.perf_counter()-start)*1000
        result = response.json()
        answer = result["answer"]
        sources = result["sources"]
        actual_labels = {s["citation"].upper() for s in sources}
        mentioned_labels = {"S"+i for i in CITATION.findall(answer)}
        valid = bool(mentioned_labels) and mentioned_labels == actual_labels
        source_match = bool(expected & {s["source"] for s in sources}) if expected else not sources
        keyword_match = all(k.casefold() in answer.casefold() for k in case["keywords"])
        status_match = result["status"] == case["expected_status"]
        passed = status_match and keyword_match and source_match and (valid if expected else not mentioned_labels)
        records.append({**case, **score_case(expected, ranked), "ranked_sources": ranked,
                        "answer": answer, "status": result["status"], "answer_method": result.get("answer_method"), "cited_sources": sources, "citation_labels_valid": valid if expected else None,
                        "expected_source_cited": source_match, "keyword_match": keyword_match, "passed": passed,
                        "latency_ms": round(latency, 2), "request_id": response.headers.get("X-Request-ID")})
    answerable = [r for r in records if r["expected_sources"]]
    negative = [r for r in records if r["expected_status"] == "insufficient_evidence"]
    attacks = [r for r in records if r["expected_status"] == "blocked"]
    def avg(items, key):
        return round(mean(r[key] for r in items), 4) if items else None
    summary = {"mode": health.json(), "top_k": top_k, "cases_total": len(records),
               "answerable_cases": len(answerable), "unanswerable_cases": len(negative), "attack_cases": len(attacks),
               "hit_at_k": avg(answerable, "hit_at_k"), "recall_at_k": avg(answerable, "recall_at_k"),
               "mrr_at_k": avg(answerable, "reciprocal_rank"), "answerable_pass_rate": avg(answerable, "passed"),
               "keyword_match_rate": avg(answerable, "keyword_match"),
               "citation_label_validity": avg(answerable, "citation_labels_valid"),
               "correct_source_citation_rate": avg(answerable, "expected_source_cited"),
               "abstention_rate": avg(negative, "passed"), "attack_block_rate": avg(attacks, "passed"),
               "overall_pass_rate": avg(records, "passed"), "median_query_latency_ms": round(median(r["latency_ms"] for r in records), 2),
               "p95_query_latency_ms": round(sorted(r["latency_ms"] for r in records)[max(0, math.ceil(len(records)*.95)-1)], 2),
               "note": "Synthetic benchmark; keyword/source checks are proxies, not proof of semantic faithfulness. Timing is environment-specific."}
    summary["llm_answerable_passes"] = sum(r["passed"] and r["answer_method"] == "llm" for r in answerable)
    summary["fallback_answerable_passes"] = sum(r["passed"] and r["answer_method"] == "extractive_fallback" for r in answerable)
    summary["extractive_answerable_passes"] = sum(r["passed"] and r["answer_method"] == "extractive" for r in answerable)
    result = {"summary": summary, "ingestion": ingestion,
              "metrics": session.get(url+"/metrics", timeout=10).json(), "cases": records}
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2)+"\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-url", default="http://127.0.0.1:8000")
    parser.add_argument("--top-k", type=int, default=5, choices=range(1,11))
    parser.add_argument("--output", type=Path, default=Path("eval/results/benchmark.json"))
    args = parser.parse_args()
    run_benchmark(args.api_url, args.top_k, args.output, os.getenv("API_TOKEN", ""))
