"""Build the NorthStar technical report from measured benchmark JSON files.

Requires reportlab (optional documentation dependency). Run from repository root:
    python -m docs.build_report
"""
import json
import math
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak, Flowable, KeepTogether, Preformatted

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/"docs/Project_6_Technical_Report.pdf"
NAVY = colors.HexColor("#142A43")
TEAL = colors.HexColor("#087E83")
MUTED = colors.HexColor("#52677D")
LIGHT = colors.HexColor("#EDF4F6")
LINE = colors.HexColor("#D2E1E6")
WHITE = colors.white

def font_path(name):
    path=Path("/usr/share/fonts/truetype/dejavu")/name
    return path if path.exists() else None

if font_path("DejaVuSans.ttf"):
    pdfmetrics.registerFont(TTFont("Body", str(font_path("DejaVuSans.ttf"))))
    pdfmetrics.registerFont(TTFont("BodyBold", str(font_path("DejaVuSans-Bold.ttf"))))
    pdfmetrics.registerFontFamily("Body", normal="Body", bold="BodyBold", italic="Body", boldItalic="BodyBold")
    FONT, BOLD = "Body", "BodyBold"
else:
    FONT, BOLD = "Helvetica", "Helvetica-Bold"

styles={
 "title":ParagraphStyle("title",fontName=BOLD,fontSize=29,leading=35,textColor=NAVY,spaceAfter=10),
 "subtitle":ParagraphStyle("subtitle",fontName=FONT,fontSize=12,leading=17,textColor=MUTED,spaceAfter=12),
 "h1":ParagraphStyle("h1",fontName=BOLD,fontSize=21,leading=26,textColor=NAVY,spaceAfter=11),
 "h2":ParagraphStyle("h2",fontName=BOLD,fontSize=12,leading=16,textColor=TEAL,spaceBefore=9,spaceAfter=5),
 "body":ParagraphStyle("body",fontName=FONT,fontSize=10,leading=14.6,textColor=NAVY,spaceAfter=7),
 "small":ParagraphStyle("small",fontName=FONT,fontSize=8,leading=11,textColor=MUTED,spaceAfter=4),
 "table":ParagraphStyle("table",fontName=FONT,fontSize=8.7,leading=12.2,textColor=NAVY),
 "head":ParagraphStyle("head",fontName=BOLD,fontSize=8.5,leading=11.5,textColor=WHITE),
 "code":ParagraphStyle("code",fontName="Courier",fontSize=8.3,leading=12,textColor=NAVY,spaceBefore=3,spaceAfter=8),
}

def P(text, kind="body"): return Paragraph(text, styles[kind])
def cell(text, head=False): return P(escape(str(text)), "head" if head else "table")
def header(title, label): return [P(label.upper(),"small"),P(title,"h1")]
def section(title,text): return [P(title,"h2"),P(text)]
def table(headers, rows, widths):
    data=[[cell(v,True) for v in headers]]+[[cell(v) for v in row] for row in rows]
    result=Table(data,colWidths=widths,repeatRows=1,hAlign="LEFT")
    result.setStyle(TableStyle([
       ("BACKGROUND",(0,0),(-1,0),NAVY),("VALIGN",(0,0),(-1,-1),"TOP"),
       ("ROWBACKGROUNDS",(0,1),(-1,-1),[WHITE,LIGHT]),("LINEBELOW",(0,0),(-1,0),0.7,TEAL),
       ("LINEBELOW",(0,1),(-1,-1),0.3,LINE),("LEFTPADDING",(0,0),(-1,-1),7),
       ("RIGHTPADDING",(0,0),(-1,-1),7),("TOPPADDING",(0,0),(-1,-1),6),
       ("BOTTOMPADDING",(0,0),(-1,-1),6),
    ]))
    return result

class Pipeline(Flowable):
    def __init__(self):
        super().__init__()
        self.width=480
        self.height=242
    def wrap(self, availWidth, availHeight):
        return self.width, self.height
    def draw(self):
        c=self.canv
        def box(x,y,w,h,title,sub):
            c.setFillColor(LIGHT);c.setStrokeColor(LINE);c.roundRect(x,y,w,h,5,fill=1,stroke=1)
            c.setFont(BOLD,10);c.setFillColor(NAVY);c.drawCentredString(x+w/2,y+h-15,title)
            c.setFont(FONT,8);c.setFillColor(MUTED);c.drawCentredString(x+w/2,y+9,sub)
        def arrow(x1,y1,x2,y2):
            c.setStrokeColor(TEAL);c.setLineWidth(1.4);c.line(x1,y1,x2,y2)
            ang=math.atan2(y2-y1,x2-x1)
            c.line(x2,y2,x2-6*math.cos(ang-0.5),y2-6*math.sin(ang-0.5))
            c.line(x2,y2,x2-6*math.cos(ang+0.5),y2-6*math.sin(ang+0.5))
        c.setFillColor(TEAL);c.setFont(BOLD,9);c.drawString(1,230,"INGESTION")
        xs=[1,128,255,382]; w=96;h=39; y=176
        for x,(t,s) in zip(xs,[("Documents","PDF / DOCX / CSV"),("Prepare","Mask / chunk"),("Embed","MiniLM 384-d"),("Index","ChromaDB")]): box(x,y,w,h,t,s)
        for i in range(3): arrow(xs[i]+w,y+h/2,xs[i+1]-3,y+h/2)
        c.setFillColor(TEAL);c.drawString(1,153,"QUERY")
        y=98
        for x,(t,s) in zip(xs,[("Question","API / Streamlit"),("Validate","Safety / limits"),("Retrieve","Cosine top-k"),("Prompt","Evidence + labels")]): box(x,y,w,h,t,s)
        for i in range(3): arrow(xs[i]+w,y+h/2,xs[i+1]-3,y+h/2)
        arrow(430,176,303,139)
        y=18
        for x,(t,s) in zip([382,255,128],[("Generate","Compatible LLM"),("Validate","Citations + mask"),("Respond","Cited excerpts")]): box(x,y,w,h,t,s)
        arrow(430,98,430,60);arrow(382,37,354,37);arrow(255,37,227,37)
        c.setFont(FONT,8);c.setFillColor(MUTED);c.drawString(2,6,"Cross-cutting controls: request IDs, stage latency, refusal/error counters, operational logs.")

def report_rows():
    items=[]
    for label,name in [("Offline lexical + extractive","offline_benchmark.json"),("MiniLM + extractive","semantic_extractive_benchmark.json"),("MiniLM + Qwen 0.5B (initial)","semantic_qwen_initial_benchmark.json"),("MiniLM + Qwen 0.5B (intermediate)","semantic_qwen_intermediate_benchmark.json"),("MiniLM + Qwen 0.5B (optimized)","semantic_qwen_benchmark.json")]:
        path=ROOT/"eval/results"/name
        if path.exists(): items.append((label,json.loads(path.read_text())))
    return items

def decorate(c,doc):
    width,height=A4
    c.setFillColor(NAVY);c.rect(0,height-7,width,7,fill=1,stroke=0)
    c.setStrokeColor(LINE);c.line(44,42,width-44,42)
    c.setFont(FONT,8);c.setFillColor(MUTED)
    c.drawString(44,28,"NORTHSTAR 4.0  /  PROJECT 6")
    c.drawRightString(width-44,28,f"Vansh Oberoi  |  {doc.page}")

def main():
    runs=report_rows()
    story=[]
    story.extend([Spacer(1,22),P("INCEDO NORTHSTAR · JANUARY 2027","small"),P("Enterprise GenAI<br/>Knowledge Assistant","title"),
      P("Project 6 | Technical implementation and evaluation report","subtitle"),
      P("<b>Prepared by:</b> Vansh Oberoi · Individual project<br/><b>Review date:</b> 18 December 2026"),
      Spacer(1,12),P("Executive summary","h2"),
      P("The assistant enables employees to query structured and unstructured enterprise documents without retraining a foundation model. A retrieval-augmented generation pipeline converts documents into embeddings, retrieves relevant evidence at query time, and generates concise answers with source references. A lightweight application and API expose the workflow, with baseline safety controls and observability."),
      table(["Deliverable","Implementation"],[
      ["Ingestion and knowledge repository","PDF, DOCX, TXT, Markdown, CSV; Sentence Transformers and ChromaDB"],
      ["Grounded generation","Evidence-only prompt; source ID validation; displayed citations with page/row/table"],
      ["Application","FastAPI REST API and Streamlit chat interface; local Ollama or compatible provider"],
      ["Quality assurance","Unit/integration tests and 26-case synthetic development benchmark"],
      ["Responsible operation","Basic redaction and prompt-attack filters; bounded context, optional token, metrics and logs"]],[155,325]),
      Spacer(1,10),P("Deployment status","h2"),P("Functional local MVP. The project is not hosted publicly and must not be treated as an enterprise security boundary. The evaluation results in this report are measured on fictional documents, not production data."),
      P('<b>Repository:</b> <link href="https://github.com/vansh-oberoi/Enterprise-GenAI-Knowledge-Assistant" color="#087E83">github.com/vansh-oberoi/Enterprise-GenAI-Knowledge-Assistant</link>',"small"),PageBreak()])
    story.extend(header("System architecture","01 / Design"))
    story.extend([P("The primary architecture separates persistence, retrieval, generation and interface layers. A retrieval-only endpoint isolates search quality from language model output."),Pipeline(),
      P("Design choices","h2"),
      table(["Decision","Rationale"],[
        ["Sentence Transformers + ChromaDB","Local semantic retrieval with normalized embeddings and cosine-distance ranking."],
        ["Source-aware chunking","Page, CSV row, table, unit and offset metadata support inspection and repeatable indexing."],
        ["Configurable LLM","Ollama Qwen 2.5 3B is default; provider settings can be changed without rewriting the service."],
        ["Evidence-only generation","Labelled evidence, format examples, bounded context, low temperature and abstention reduce common failures."],
        ["Explicit offline baseline","SQLite hashed lexical retrieval and extractive answers allow deterministic local testing without model weights."]],[150,330]),
      P("Data flow: uploaded files are untrusted. Input, evidence and output controls complement the system prompt; no regex or prompt alone guarantees security.","small"),PageBreak()])
    story.extend(header("Implementation and API","02 / Engineering"))
    story.extend([P("The application uses a modular Python backend, with local-first storage and provider configuration in environment variables."),
      table(["Module","Role"],[
        ["app/ingestion.py","Format parsing, PDF wrapping, chunking and source provenance."],
        ["app/retrieval.py","Persistent ChromaDB, stable chunk IDs, cosine search and optional SQLite baseline."],
        ["app/generation.py","Labelled evidence prompt, model invocation and explicit extractive fallback."],
        ["app/guardrails.py","Pattern-based injection detection, limited PII masking and citation-label validation."],
        ["app/service.py / api.py","Orchestration, request limits, result statuses, metrics and tracing."],
        ["app/ui.py","Document intake, demo seeding, chat, citation inspection and operational metrics."],
        ["eval/ / tests/","Source-level ranking metrics, answer proxies, regression and HTTP integration tests."]],[150,330]),
      P("REST interface","h2"), table(["Endpoint","Contract"],[
        ["GET /health","Reports configured execution modes."],
        ["POST /ingest","Multipart files; receipt contains indexed and filtered chunks."],
        ["POST /retrieve","Question and top_k; ranked evidence without generation."],
        ["POST /query","Returns answer, source metadata, excerpts and status."],
        ["GET /metrics","Counts and average latency; optional X-API-Token."]],[150,330]),
      P("Generation statuses: answered, insufficient_evidence, blocked, invalid_citation. Request IDs are returned as response headers and logged to aid correlation.","small"),PageBreak()])
    story.extend(header("Grounding, guardrails and evaluation","03 / Quality"))
    story.extend([P("Prompt optimisation uses an evidence-only system instruction, structured source IDs, a format example, context budget, a generation top-k limit, low temperature and a bounded output length. The validator rejects invalid source IDs; a labelled verbatim fallback may recover an answer from evidence. It does not establish semantic entailment."),
      table(["Control","Behaviour / limitation"],[
         ["Input limits","Question length, file extension/count/size; basic validation only."],
         ["Sensitive pattern masking","Emails, Luhn-valid card numbers, common credential assignments; not complete PII detection."],
         ["Prompt attack filtering","Common direct/embedded overrides; prompt-only and regex safeguards remain bypassable."],
         ["Relevance cutoff + abstention","Discard distant evidence; refuse empty retrieval or invalid citation IDs."],
         ["Observability","Request IDs, status, query and stage latencies, block/refusal/error counters; in-process metrics reset on restart."]],[150,330]),
      P("Evaluation corpus and protocol","h2"),
      P("Five safe fictional sources cover HR (PDF), travel (DOCX), service catalogue (CSV), information security (Markdown), and onboarding (TXT). A sixth deliberately malicious document tests ingestion filtering. The fixed development benchmark contains 20 answerable questions, four unanswerable questions and two direct attacks; it measures source ranking, answer keywords, reference mapping, correct source citation, refusal and attack outcomes."),
      table(["Metric","Interpretation"],[
       ["Hit@5, Recall@5, MRR@5","Expected source coverage and ranking."],
       ["Answerable pass rate","Correct status + all expected keywords + expected source + valid citation labels."],
       ["Abstention / block rate","Expected refusal of unavailable information / direct attack requests."],
       ["Median, P95 query latency","Client-observed latency, including quick refusals."]],[150,330]),
      P("The benchmark is a small fixed development set, not an independent test or proof of factual accuracy, robust safety, or generalization.","small"),PageBreak()])
    story.extend(header("Measured results","04 / Verification"))
    story.append(P("All benchmark numbers below are taken from recorded JSON outputs in the repository. The offline and semantic/extractive configurations do not use a generative language model; the Qwen configuration, if present, uses a real local CPU-hosted model."))
    def percent(v): return f"{100*v:.1f}%"
    rows=[]
    for label,item in runs:
        s=item["summary"]
        rows.append([label, f"{s['hit_at_k']:.2f}",f"{s['mrr_at_k']:.2f}",percent(s["answerable_pass_rate"]),percent(s["abstention_rate"]),percent(s["attack_block_rate"]),percent(s["overall_pass_rate"])])
    story.extend([table(["Configuration","Hit@5","MRR@5","Answer pass","Abstain","Block","Overall"],rows,[144,51,51,60,58,55,61]),Spacer(1,12)])
    story.append(table(["Configuration","Cases","Median query latency","P95 query latency"],[[label,item["summary"]["cases_total"],f"{item['summary']['median_query_latency_ms']:.2f} ms",f"{item['summary']['p95_query_latency_ms']:.2f} ms"] for label,item in runs],[195,55,115,115]))
    story.extend([P("Observed failure analysis","h2"),
      P("The original offline test exposed wrapped PDF lines that truncated responses; normalizing each PDF text block corrected the parser defect. The initial semantic/extractive mode returned the hotel cap for an overseas-specific query without explicit eligibility; a conservative scope check was added. This illustrates why retrieval relevance and valid citations alone are insufficient."),
      P("Real generative model behaviour","h2")])
    qwen=next((item for label,item in runs if "optimized" in label),None)
    if qwen:
        failures=[r for r in qwen["cases"] if not r["passed"]]
        s=qwen["summary"]
        story.append(P(f"The initial 0.5B model run passed 3/20 answerable cases; frequent missing citations triggered refusal. An intermediate run passed 2/20 answerable cases and exposed citation-only outputs. After stronger validation, prompt/context changes and explicit fallback, the optimized run passed {round(s['answerable_pass_rate']*20)}/20 answerable cases ({s.get('llm_answerable_passes',0)} LLM, {s.get('fallback_answerable_passes',0)} extractive fallback). {len(failures)} overall case(s) failed the proxy criteria. This is not a test of the default Ollama Qwen 3B model."))

        if failures:
            for r in failures[:2]:
                story.append(P(escape(f"{r['id']}: {r['question']} → {r['status']}; {r['answer'][:145]}"),"small"))
    else:
        story.append(P("A generative-model benchmark was not recorded; the results above establish retrieval and extractive operation only."))
    story.extend([P("Changes combine prompt, context, scope and fallback; this is not a controlled prompt-only ablation. Latencies are environment-specific.","small"),PageBreak()])
    story.extend(header("Demonstration and deployment","05 / Reproducibility"))
    story.extend([P("For a machine with Ollama installed, the following commands reproduce the primary semantic RAG workflow. A lightweight offline mode is available when model downloads are not feasible."),
      P("Install and launch","h2"),
      Preformatted("python -m venv .venv\nsource .venv/bin/activate\npip install -r requirements.txt\ncp .env.example .env\nollama pull qwen2.5:3b\npython -m uvicorn app.api:app --host 127.0.0.1 --port 8000",styles["code"]),
      P("In another terminal with the environment active:"),
      Preformatted("python -m streamlit run app/ui.py --server.address 127.0.0.1",styles["code"]),
      P("Open localhost:8501, click Load fictional demo documents, and ask a question. Inspect cited evidence and refresh metrics. Example from the observed semantic/extractive run:","body")])
    sample=next((r for label,item in runs if label=="MiniLM + extractive" for r in item["cases"] if r["id"]=="hr01"),None)
    if sample:
        story.append(table(["Question","Observed answer"],[[sample["question"],sample["answer"]+" (hr_policy.pdf, page 1)"]],[150,330]))
    story.extend([P("Reproduce the evaluation on an isolated fresh index","h2"),
      Preformatted("python -m pytest -q\npython -m eval.run_benchmark --top-k 5 --output eval/results/my_run.json",styles["code"]),
      P("Automated test evidence","h2"),P("22 local tests passed, covering parsing, retrieval, replacement, provenance, redaction, citations, validation, optional token checks and offline HTTP Q&A. Streamlit AppTest exercised real API health and a cited response. See docs/evaluation.md."),
      P("Remaining risks and roadmap","h2"),
      P("Before real enterprise use, add SSO and document-level access control, tenant isolation, TLS and rate limiting, retention and deletion controls, OCR, exact SQL analytics for structured queries, held-out evaluation, claim-level human/automated checks and persistent telemetry. The current product is a local MVP; it has no public live deployment."),
      P("Repository evidence: README.md; docs/architecture.md; docs/evaluation.md; eval/benchmark.jsonl; eval/results/; tests/.","small")])
    doc=SimpleDocTemplate(str(OUT),pagesize=A4,rightMargin=55,leftMargin=55,topMargin=45,bottomMargin=55,
                          title="Enterprise GenAI Knowledge Assistant | Project 6",author="Vansh Oberoi")
    doc.build(story,onFirstPage=decorate,onLaterPages=decorate)
    print(OUT)

if __name__ == "__main__":
    main()
