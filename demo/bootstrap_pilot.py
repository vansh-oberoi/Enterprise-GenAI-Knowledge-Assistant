"""Generate disposable, high-entropy local pilot identities without committing credentials."""
import argparse
import json
import os
import secrets
from pathlib import Path

from app.access import digest_token

IDENTITIES = {
    "alpha-admin": ("client-alpha", "admin"),
    "alpha-curator": ("client-alpha", "curator"),
    "alpha-reader": ("client-alpha", "reader"),
    "beta-admin": ("client-beta", "admin"),
    "beta-reader": ("client-beta", "reader"),
}


def write_private(path, data):
    # O_EXCL prevents accidental replacement of an existing identity policy.
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(data, f, indent=2)
        f.write("\n")


def create(directory):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    policy = directory/"workspace-policy.json"
    tokens_file = directory/"workspace-tokens.json"
    if policy.exists() or tokens_file.exists():
        raise FileExistsError("Pilot credentials already exist. Choose a new directory.")
    tokens = {subject: secrets.token_urlsafe(32) for subject in IDENTITIES}
    write_private(tokens_file, tokens)
    write_private(policy, {"principals": [
        {"subject": subject, "workspace": workspace, "role": role, "token_sha256": digest_token(tokens[subject])}
        for subject, (workspace, role) in IDENTITIES.items()
    ]})
    return policy, tokens_file


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", default=".local/pilot")
    args = parser.parse_args()
    p, t = create(args.directory)
    print(f"Policy (server): {p}\nTokens (private, use in UI): {t}\nNever commit or share these files.")
