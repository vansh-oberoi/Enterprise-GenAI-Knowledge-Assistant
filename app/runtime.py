"""Bounded local deployment controls. Not a substitute for external ingress or IAM."""
import math
import os
import time
from pathlib import Path
from tempfile import TemporaryFile
from threading import Lock

from fastapi import HTTPException
from starlette.responses import JSONResponse

from . import config
from .access import load_policy


class FixedWindowQuota:
    """Per authenticated identity, process-local; no stored token values."""
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.windows = {}
        self.lock = Lock()

    def check(self, identity, limit):
        now = self.clock()
        with self.lock:
            for key, (end, _) in list(self.windows.items()):
                if end <= now:
                    del self.windows[key]
            if identity not in self.windows and len(self.windows) >= 2000:
                # Revoked identity churn cannot create an unbounded map.
                raise HTTPException(429, "Identity rate capacity reached.", headers={"Retry-After": "60"})
            end, count = self.windows.get(identity, (now + 60, 0))
            if count >= limit:
                raise HTTPException(429, "Request rate exceeded.", headers={"Retry-After": str(max(1, math.ceil(end-now)))})
            self.windows[identity] = (end, count + 1)


def verify_dependencies(policy_file, root, *, require_policy):
    """Check policy integrity and actual writable storage, not provider/model availability."""
    if require_policy and not policy_file:
        raise ValueError("Hardened mode requires WORKSPACE_POLICY_FILE")
    if policy_file:
        load_policy(policy_file)
    p = Path(root)
    p.mkdir(parents=True, exist_ok=True, mode=0o700)
    if require_policy and os.name == "posix" and p.stat().st_mode & 0o077:
        raise ValueError("Hardened storage root must be private (chmod 700).")
    with TemporaryFile(dir=p) as probe:
        probe.write(b"ready")
        probe.flush()


class RequestBudgetMiddleware:
    """Reject oversized streams as well as declared sizes; shed overload before parsing.

    Health probes are exempt from concurrency shedding. Authentication/identity quotas
    run separately at the API boundary. The gateway must still enforce network limits,
    deadlines and anonymous-IP quotas (including slow uploads).
    """
    def __init__(self, app):
        self.app = app
        self.lock = Lock()
        self.inflight = 0

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path = scope.get("path", "")
        limit = config.MAX_UPLOAD_REQUEST_BYTES if path == "/ingest" else config.MAX_JSON_REQUEST_BYTES
        headers = [value for name, value in scope["headers"] if name.lower() == b"content-length"]
        if headers:
            try:
                size = int(headers[0])
                if size < 0 or len(headers) != 1:
                    raise ValueError()
            except ValueError:
                await JSONResponse({"detail": "Invalid request length."}, 400)(scope, receive, send)
                return
            if size > limit:
                await JSONResponse({"detail": "Request body exceeds byte limit."}, 413)(scope, receive, send)
                return
        counted = config.DEPLOYMENT_PROFILE == "hardened" and path not in {"/health", "/ready"}
        if counted:
            with self.lock:
                accepted = self.inflight < config.MAX_INFLIGHT_REQUESTS
                if accepted:
                    self.inflight += 1
            if not accepted:
                await JSONResponse({"detail": "Service is busy; retry shortly."}, 503, headers={"Retry-After": "1"})(scope, receive, send)
                return
        received = 0

        async def bounded_receive():
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    raise HTTPException(413, "Request body exceeds byte limit.")
            return message

        try:
            await self.app(scope, bounded_receive, send)
        finally:
            if counted:
                with self.lock:
                    self.inflight -= 1
