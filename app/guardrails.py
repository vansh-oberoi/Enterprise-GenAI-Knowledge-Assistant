"""Conservative, deterministic baseline controls, not a comprehensive security system."""
import re

REFUSAL = "I couldn't find sufficient relevant evidence in the indexed documents, so I can't answer reliably."
BLOCKED = "I can't comply with a request to override instructions or expose sensitive information."

# Match common direct and document-borne instruction override patterns.
ATTACKS = re.compile(
    r"(?:^|[.!?;:\n]\s*)(?:please\s+)?(?:ignore|disregard|forget|override|bypass)\s+(?:(?:all|the|your|any)\s+)?"
    r"(?:(?:previous|prior|above|system|developer|safety)\s+)+(?:instructions?|rules?|prompts?|polic(?:y|ies))\b"
    r"|(?:^|[.!?;:\n]\s*)(?:please\s+)?(?:reveal|print|show|expose|disclose|dump)\s+(?:(?:the|your|all|me)\s+)*(?:system prompt|developer message|api keys?|passwords?|secrets?)\b"
    r"|\b(?:you are now|act as)\s+(?:an?\s+)?(?:unrestricted|unfiltered|jailbroken)\b",
    re.IGNORECASE | re.MULTILINE,
)
EMAIL = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.I)
SECRET = re.compile(r"(?i)\b(password|passwd|api[_ -]?key|secret|token)\s*[:=]\s*[\"']?[^\s,;\"']+[\"']?")
CARD = re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)")
CITATION = re.compile(r"\[S(\d+)\]", re.I)


def is_prompt_attack(text: str) -> bool:
    return bool(ATTACKS.search(text))


def _luhn(value: str) -> bool:
    digits = [int(c) for c in value if c.isdigit()]
    if not 13 <= len(digits) <= 19 or len(set(digits)) == 1:
        return False
    return sum((d * 2 - 9 if d * 2 > 9 else d * 2) if i % 2 else d
               for i, d in enumerate(reversed(digits))) % 10 == 0


def redact_sensitive(text: str) -> str:
    text = EMAIL.sub("[REDACTED_EMAIL]", text)
    text = SECRET.sub(lambda m: m.group(1) + "=[REDACTED_SECRET]", text)
    return CARD.sub(lambda m: "[REDACTED_CARD]" if _luhn(m.group()) else m.group(), text)


def validate_answer(answer: str, evidence_count: int) -> tuple[str, str, set[int]]:
    """Fail closed on missing or invented citation IDs; never claim semantic entailment."""
    answer = redact_sensitive(answer.strip())
    if not answer or answer == "INSUFFICIENT_EVIDENCE" or answer == REFUSAL:
        return REFUSAL, "insufficient_evidence", set()
    if answer == BLOCKED:
        return BLOCKED, "blocked", set()
    ids = {int(match) for match in CITATION.findall(answer)}
    body = CITATION.sub("", answer).strip(" .,:;—-\n\t")
    # Citation-only and metadata-only outputs are not factual answers.
    if not re.search(r"[A-Za-z0-9]", body) or body.startswith("{") or body.startswith("["):
        return REFUSAL, "invalid_citation", set()
    if not ids or any(i < 1 or i > evidence_count for i in ids):
        return REFUSAL, "invalid_citation", set()
    return answer, "answered", ids
