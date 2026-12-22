"""`POST /hook/github`: GitHub's webhook for workflow jobs and runs (the events `workflow_job` and `workflow_run`, content type application/json), which keeps the CI runners page current without
polling the run and job lists (web/runners.py `delivered`).

GitHub carries no sign-in: the gate is `X-Hub-Signature-256`, the HMAC-SHA256 of the raw body under the secret in the file [runners] webhook_secret_file, read on each delivery. With no file
named, or one that cannot be used, the route answers 404 as if it were not there. A delivery received and one refused are each one log line: the event, its action and GitHub's delivery id,
never a body or a secret."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import sys

from starlette.requests import Request
from starlette.responses import PlainTextResponse, Response

from stackshot.core import config as _cfg
from stackshot.web import runners as _runners

PATH = "/hook/github"
MAX_BODY = 2 * 1024 * 1024
EVENTS = ("workflow_job", "workflow_run")
_WORD = re.compile(r"[A-Za-z0-9_-]{1,64}")          # a header's value goes into the log only in this shape


def _secret() -> bytes:
    """The webhook secret; b"" when none is configured or the file cannot be used (said in the log)."""
    path = str(_runners.conf("webhook_secret_file") or "").strip()
    if not path:
        return b""
    path = os.path.expanduser(path)
    why = _cfg.secret_file_mode_problem(path)
    if not why:
        try:
            with open(path, "rb") as f:
                got = f.read(4096).strip()
            if got:
                return got
            why = "is empty"
        except OSError as e:
            why = f"cannot be read ({e.__class__.__name__})"
    _log(f"[runners] webhook_secret_file {why}: {PATH} answers 404")
    return b""


def _log(line: str) -> None:
    print(f"github hook: {line}", file=sys.stderr, flush=True)


def _head(request: Request, name: str) -> str:
    v = request.headers.get(name) or ""
    return v if _WORD.fullmatch(v) else "-"


def _text(status: int, body: str) -> Response:
    return PlainTextResponse(body, status_code=status, headers={"Cache-Control": "no-store"})


async def hook(request: Request) -> Response:
    secret = _secret()
    if not secret:
        return _text(404, "Not Found")
    event, delivery = _head(request, "x-github-event"), _head(request, "x-github-delivery")

    def refused(status: int, why: str) -> Response:
        _log(f"refused {event} delivery {delivery}: {status} {why}")
        return _text(status, why)

    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_BODY:
            return refused(413, "too large")
    want = "sha256=" + hmac.new(secret, bytes(body), hashlib.sha256).hexdigest()
    if not hmac.compare_digest((request.headers.get("x-hub-signature-256") or "").encode("utf-8", "replace"), want.encode()):
        return refused(401, "bad signature")
    if event == "ping":
        _log(f"received ping delivery {delivery}")
        return _text(200, "pong")
    if event not in EVENTS:
        _log(f"received {event} delivery {delivery}: ignored event")
        return _text(200, "ignored")
    try:
        payload = json.loads(bytes(body))
        if not isinstance(payload, dict):
            raise ValueError
    except (ValueError, RecursionError):
        return refused(400, "not a JSON object")
    action = payload.get("action")
    action = action if isinstance(action, str) and _WORD.fullmatch(action) else "-"
    try:
        did = _runners.delivered(event, payload)
    except Exception as e:  # noqa: BLE001  — an unexpected shape: said in the log, the next build reads GitHub anyway
        return refused(400, f"unexpected payload ({e.__class__.__name__})")
    _log(f"received {event} {action} delivery {delivery}: {did}")
    return _text(200, "ok")


def register(mcp) -> None:
    mcp.custom_route("/hook/github", methods=["POST"])(hook)
