"""Server-side pilot identity policy. No caller-controlled workspace selection."""
import hashlib
import hmac
import json
import re
from dataclasses import dataclass
from pathlib import Path

ROLE_PERMISSIONS = {
    "reader": frozenset({"query", "read", "feedback"}),
    "curator": frozenset({"query", "read", "feedback", "ingest", "retire", "metrics"}),
    "admin": frozenset({"query", "read", "feedback", "ingest", "retire", "metrics", "audit", "purge"}),
}
SAFE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}\Z")


@dataclass(frozen=True)
class Principal:
    subject: str
    workspace: str
    role: str
    governed: bool = True

    @property
    def permissions(self):
        return ROLE_PERMISSIONS[self.role]


def digest_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def load_policy(policy_file: str) -> list[tuple[str, Principal]]:
    """Read and validate a bounded policy before any identity may be accepted."""
    with Path(policy_file).open(encoding="utf-8") as file:
        raw = file.read(512 * 1024 + 1)
    if len(raw) > 512 * 1024:
        raise ValueError("Identity policy exceeds size limit")
    data = json.loads(raw)
    if not isinstance(data, dict) or not isinstance(data.get("principals"), list):
        raise ValueError("Invalid principal policy")
    records = data["principals"]
    if not 1 <= len(records) <= 1000:
        raise ValueError("Invalid principal count")
    seen_tokens = set()
    seen_subjects = set()
    principals = []
    for r in records:
        if not isinstance(r, dict):
            raise ValueError("Invalid principal record")
        subject, workspace, role, digest = (r.get(k) for k in ("subject", "workspace", "role", "token_sha256"))
        if not all(isinstance(x, str) for x in (subject, workspace, role, digest)):
            raise ValueError("Invalid principal attributes")
        if not SAFE_ID.fullmatch(subject) or not SAFE_ID.fullmatch(workspace) or role not in ROLE_PERMISSIONS:
            raise ValueError("Invalid principal identity")
        if not re.fullmatch(r"[a-f0-9]{64}", digest) or digest in seen_tokens or subject in seen_subjects:
            raise ValueError("Duplicate or invalid principal")
        seen_tokens.add(digest)
        seen_subjects.add(subject)
        principals.append((digest, Principal(subject, workspace, role)))
    return principals


def authenticate(policy_file: str, token: str) -> Principal | None:
    """Validate the entire policy on each request; malformed policy fails closed."""
    supplied = digest_token(token)
    matched = None
    for digest, principal in load_policy(policy_file):
        if token and hmac.compare_digest(supplied, digest):
            matched = principal
    return matched
