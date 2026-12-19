"""Conservative lexical grounding helpers; not a semantic entailment model.

Query expansion is applied at search time, so existing hashed indexes remain
compatible. The small vocabulary captures common operational field names and
abbreviations; priority and severity are deliberately different categories.
"""
import re
from collections import Counter
from .retrieval import terms

ABBREVIATIONS = {
    "rpo": "recovery point objective",
    "rto": "recovery time objective",
    "mfa": "multi factor authentication",
    "sla": "service level agreement",
}
# Distinct requested fields. Do not treat a related field as a substitute.
FIELDS = {
    "recovery_point": r"\b(?:rpo|recovery[ -]point objective)\b",
    "recovery_time": r"\b(?:rto|recovery[ -]time objective)\b",
    "response": r"\b(?:response (?:sla|time|target|service level agreement)|acknowledg(?:e|ement|ment) time)\b",
    "resolution": r"\b(?:resolution (?:time|target|sla)|time to resolve)\b",
    "retention": r"\bretention\b",
    "encryption": r"\b(?:encrypt|encrypts|encrypted|encrypting|encryption)\b",
    "encryption_algorithm": r"\b(?:algorithms?|ciphers?)\b",
    "encryption_key": r"\b(?:encryption keys?|cryptographic keys?|key rotation|key length|key size)\b",
    "compensation": r"\b(?:salary|compensation|base pay|annual pay)\b",
    "birthdate": r"\b(?:birthday|birthdate|birth date|date of birth)\b",
    "deadline": r"\b(?:deadlines?|due date|within\s+(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten|twelve|fifteen|thirty)\s+(?:(?:calendar|business|working)\s+)?(?:minutes?|hours?|days?|weeks?|months?))\b",
    "specific_date": r"\b(?:date|calendar date)\b",
    "cost": r"\b(?:costs?|fees?|prices?|charges?)\b",
    "budget": r"\bbudget\b",
    "paid_status": r"\b(?:paid|unpaid)\b",
    "cancellation": r"\b(?:cancellation|cancelled|canceled|cancel)\b",
    "penalty": r"\b(?:penalties|penalty|fine|fines)\b",
    "contact_phone": r"\b(?:phone|telephone|contact number)\b",
    "contact_email": r"\b(?:email|e-mail)\b",
    "credential": r"\b(?:passwords?|passcodes?|api keys?)\b",
    "physical_location": r"\b(?:where (?:is|are)|location|located|venue|address)\b",
}
FIELD_PATTERNS = {name: re.compile(pattern,re.I) for name,pattern in FIELDS.items()}

def fields(text):
    matched = {name for name,pattern in FIELD_PATTERNS.items() if pattern.search(text.replace("_"," "))}
    if "birthdate" in matched or "deadline" in matched:
        matched.discard("specific_date")
    return matched

def expand_query(text):
    """Include known expansions and inflection variants without rewriting the index."""
    additions=[]
    lower=text.lower()
    for short,long in ABBREVIATIONS.items():
        if re.search(r"\b"+short+r"\b",lower):
            additions.append(long)
        elif re.search(r"\b"+long.replace(" ",r"[ -]+")+r"\b",lower):
            additions.append(short)
    # Add common policy-action variants while retaining the original query.
    if re.search(r"\bapprov(?:e|es|ed|ing|al)\b",lower):
        additions.extend(["approve","approval","approved"])
    if re.search(r"\b(?:owner|owns|owned)\b",lower):
        additions.extend(["owner","owns"])
    if re.search(r"\b(?:report|reports|reported|reporting)\b",lower):
        additions.extend(["reported","reporting"])
    if re.search(r"\b(?:deadline|due date)\b",lower):
        additions.extend(["within","must","due"])
    if re.search(FIELDS["encryption"],lower):
        additions.extend([term for term in ("encrypt","encrypted","encryption") if term not in terms(lower)])
        if re.search(r"\b(?:required|mandatory|must)\b",lower):
            additions.extend(term for term in ("must","mandatory","required") if term not in terms(lower))
    return text+" "+" ".join(additions) if additions else text

def normalized_terms(text):
    for short,long in ABBREVIATIONS.items():
        text=re.sub(r"\b"+short+r"\b",long,text,flags=re.I)
    words=terms(text)
    return {
        "approve" if w in {"approv","approve","approved","approval","approving"} else
        "owner" if w in {"own","owns","owned","owner"} else
        "report" if w in {"reported","reporting","report"} else
        "encrypt" if w in {"encrypt","encrypted","encrypting","encryption"} else w
        for w in words
    }

# Narrow explicit named-tenant syntax. No authority can be supplied by a
# question; the only authoritative ID is the server-resolved Workspace.
SCOPE_REF = re.compile(
    r"\b(?:(?i:for|in|within|of|under|at)\s+(?:(?i:the)\s+)?)"
    r"(?i:customer|client|workspace|tenant)\s+(?:\"([^\"]+)\"|'([^']+)'|([A-Za-z0-9][\w-]*))"
)

def scoped_question(question, workspace):
    normalize=lambda s:re.sub(r"[^a-z0-9]","",s.lower())
    aliases={normalize(workspace)}
    short=re.sub(r"^(?:customer|client|workspace|tenant)[-_]","",workspace,flags=re.I)
    aliases.add(normalize(short))
    generic = {"data","support","service","services","information","records","operations",
               "requests","access","feedback","accounts","privacy","security","documents"}
    def looks_named(match):
        if match[1] is not None or match[2] is not None:
            return True
        name = match[3]
        return name.lower() not in generic and (
            name[0].isupper() or "-" in name or not question[match.end():].strip(" ?.!,;:")
        )
    matches = [match for match in SCOPE_REF.finditer(question) if looks_named(match)]
    for match in matches:
        name=next(v for v in match.groups() if v is not None)
        if normalize(name) not in aliases:
            return None
    for match in reversed(matches):
        question=question[:match.start()]+question[match.end():]
    return question.strip()

def subject_terms(question):
    """Remove recognized requested field phrases, leaving the subject anchors."""
    # Numbered severity/priority labels are checked separately by the answerer.
    value=re.sub(r"\b(?:p|sev)[ -]?\d+\b", " ", question, flags=re.I)
    for pattern in FIELD_PATTERNS.values():
        value=pattern.sub(" ",value)
    return normalized_terms(value)-{"our","please","tell","me","give","show","detail","information","period"}

def subject_supported(anchors,sentence):
    if not anchors:return True
    matches=len(anchors&normalized_terms(sentence))
    return matches >= (len(anchors) if len(anchors) <= 2 else max(2,(len(anchors)+1)//2))

BOUNDARY=re.compile(r"\b(exactly|at least|at most|no less than|no more than|above|below|more than|less than|greater than|fewer than|over|under)\s+(\d+(?:[,.]\d+)*)\b",re.I)
OPERATORS={"at least":">=","no less than":">=","at most":"<=","no more than":"<=",
           "exactly":"=","above":">","more than":">","greater than":">","over":">",
           "below":"<","less than":"<","fewer than":"<","under":"<"}
def boundaries(text):
    return {(OPERATORS[op.casefold()],n.replace(",","")) for op,n in BOUNDARY.findall(text)}

def sentence_units(text):
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+",text) if s.strip()]

def canonical_text(text):
    return re.sub(r"\s+"," ",text.casefold()).strip(" .,:;")

def conflict_key(sentence):
    """Recognize only exact normalized subjects of simple declarative facts."""
    m=re.match(r"^(.+?)\s+(?:is|are|equals)\s+(.+)$",canonical_text(sentence))
    return (m[1],m[2]) if m else None

def conflicting_candidate(sentence, candidates):
    key=conflict_key(sentence)
    if not key:return False
    return any((other:=conflict_key(other_sentence)) and other[0]==key[0] and other[1]!=key[1]
               for other_sentence in candidates)

NUMBER=re.compile(r"(?<!\w)\d+(?:[,.]\d+)*(?!\w)")
QUANTITY=re.compile(r"(?<!\w)(\d+(?:[,.]\d+)*)\s*(working\s+days?|business\s+hours?|calendar\s+days?|seconds?|minutes?|hours?|days?|weeks?|months?|years?|percent|%|inr|usd|gb|mb)(?=\W|$)",re.I)
NEGATIVE=re.compile(r"\b(?:not|never|prohibited|forbidden|denied)\b",re.I)

def numeric_values(text):
    return {x.replace(",","") for x in NUMBER.findall(text)}
def quantities(text):
    return {(n.replace(",",""),re.sub(r"\s+"," ",u.lower()).rstrip("s").replace("%","percent")) for n,u in QUANTITY.findall(text)}

def supports_claim(claim,evidence):
    """Reject obvious mismatch, not prove inference or comprehensive truth."""
    claim_words=normalized_terms(claim)
    if not claim_words:return False
    for sentence in sentence_units(evidence):
        if canonical_text(claim)==canonical_text(sentence):
            return True
        words=normalized_terms(sentence)
        # Pure word permutations can reverse who did what. A bag-of-words
        # match cannot establish equivalence, so require fallback in that case.
        claim_order, source_order = terms(claim), terms(sentence)
        if claim_order != source_order and Counter(claim_order) == Counter(source_order):
            continue
        if len(claim_words&words)/len(claim_words)<.60 or len(claim_words&words)<min(2,len(claim_words)):
            continue
        if not fields(claim).issubset(fields(sentence)):continue
        if not numeric_values(claim).issubset(numeric_values(sentence)):continue
        if not quantities(claim).issubset(quantities(sentence)):continue
        # A matching value in a different declarative subject is not support.
        claim_fact, source_fact = conflict_key(claim), conflict_key(sentence)
        if numeric_values(claim) and claim_fact and source_fact:
            if not normalized_terms(claim_fact[0]).issubset(normalized_terms(source_fact[0])):
                continue
        if bool(NEGATIVE.search(claim))!=bool(NEGATIVE.search(sentence)):continue
        # Prevent a well-supported clause from masking a second invented
        # clause in a single cited sentence. This is conservative and lexical.
        fragments=[normalized_terms(part) for part in re.split(r"\b(?:and|but|while)\b|;",claim,flags=re.I)]
        if any(part and len(part&words)/len(part)<.60 for part in fragments):continue
        return True
    return False

CITATION_GROUP=re.compile(r"(?:\[S\d+\][ \t]*)+",re.I)
CITATION_NUMBER=re.compile(r"\[S(\d+)\]",re.I)

def grounded_model_output(answer,hits):
    """Each claim span and each attached source must have lexical support.

    Reject missing trailing citations, wrong numeric values/units, obvious
    polarity mismatch and irrelevant extra citations. This remains a heuristic.
    """
    end=0
    for match in CITATION_GROUP.finditer(answer):
        body=answer[end:match.start()].strip(" \t\r\n.,:;—-")
        ids=[int(v) for v in CITATION_NUMBER.findall(match.group())]
        claims=sentence_units(body)
        if not claims or any(i<1 or i>len(hits) for i in ids):return False
        support=[[supports_claim(claim,hits[i-1]["text"]) for i in ids] for claim in claims]
        if not all(any(row) for row in support):return False
        if not all(any(row[col] for row in support) for col in range(len(ids))):return False
        end=match.end()
    return end>0 and not answer[end:].strip(" \t\r\n.,:;—-")
