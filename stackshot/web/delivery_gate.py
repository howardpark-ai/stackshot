"""delivery_gate.py: the one place a delivery key (service/vm_github.py `delivery_key`) is held to its routes. It wraps the whole HTTP app, before any router: a request that presents such a key as a
bearer is refused unless it is a POST of one of its routes (web/member_reach.py `DELIVERY_ROUTES`), so a route, a tool or a page added later is refused with nothing written for it.
A reviewer's key (service/review_verdicts.py `reviewer_key`) is held the same way to `REVIEWER_ROUTES`, a job account's key (service/vm_github.py `job_key`) to `JOB_ROUTES`, and a deployer's (service/release_state.py `deployer_key`) to `DEPLOYER_ROUTES`."""
from __future__ import annotations

import hashlib
import hmac
import json
import sys
from pathlib import Path
from typing import Any

from starlette.responses import JSONResponse

from stackshot.service import release_state as _release, review_verdicts as _review, vm_github as _vm_github
from stackshot.web import member_reach as _reach, ui as _ui
from stackshot.web.routes import client_api as _client_api


def _delivery_caller(scope: dict[str, Any]) -> str:
    """The delivery, reviewer, job or deployer key the request presents, by its client name, "" when it presents none. Every Authorization header is read. A record counts whatever else it says (jobs-only, a member)."""
    hashes = [hashlib.sha256(tok.encode()).hexdigest() for name, value in scope.get("headers") or () if name.lower() == b"authorization" and (tok := _client_api._presented(value.decode("latin-1")))]
    if not hashes:
        return ""
    try:
        records = json.loads(Path(_client_api._CLIENTS).read_text(encoding="utf-8")).items()
    except (OSError, ValueError, AttributeError):      # no readable record: no token is anybody's (client_api._client_machine)
        return ""
    for name, v in records:
        if (_vm_github.delivery_key(str(name)) or _vm_github.job_key(str(name)) or _review.reviewer_key(str(name)) or _release.deployer_key(str(name))) and isinstance(v, dict) and any(hmac.compare_digest(str(v.get("sha256") or ""), h) for h in hashes):
            return str(name)
    return ""


class DeliveryGate:
    def __init__(self, app: Any, prefix: str) -> None:
        self.app = app
        self.open = frozenset(f"{p}/client/{what}" for p in ("", prefix) for what in _reach.DELIVERY_ROUTES)
        self.reviewer = frozenset(f"{p}/client/{what}" for p in ("", prefix) for what in _reach.REVIEWER_ROUTES)
        self.job = frozenset(f"{p}/client/{what}" for p in ("", prefix) for what in _reach.JOB_ROUTES)
        self.deployer = frozenset(f"{p}/client/{what}" for p in ("", prefix) for what in _reach.DEPLOYER_ROUTES)

    def __getattr__(self, name: str) -> Any:      # what the gate does not have itself (`state`, `router`, `routes` ...) is the app's, as the other wrappers do
        return getattr(self.__dict__["app"], name)

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        kind = scope.get("type")
        if kind in ("http", "websocket") and (who := _delivery_caller(scope)):
            several = sum(name.lower() == b"authorization" for name, _ in scope.get("headers") or ()) > 1      # the handler reads one of them, maybe not the key the gate judged
            if _review.reviewer_key(who):
                open_to, closed, said, kind_of = self.reviewer, _reach.REVIEWER_CLOSED, "review verdicts: caller=", "reviewer"
            elif _vm_github.job_key(who):
                open_to, closed, said, kind_of = self.job, _reach.JOB_CLOSED, "vm-github: account=", "job"
            elif _release.deployer_key(who):
                open_to, closed, said, kind_of = self.deployer, _reach.DEPLOYER_CLOSED, "release state: caller=", "deployer"
            else:
                open_to, closed, said, kind_of = self.open, _reach.DELIVERY_CLOSED, "vm-github: machine=", "delivery"
            if several or not (kind == "http" and scope.get("method") == "POST" and scope.get("path") in open_to):
                print(f"{said}{who} refused: a {kind_of} key calls its own routes alone", file=sys.stderr, flush=True)      # never the path: it is the caller's words
                if kind == "websocket":
                    await send({"type": "websocket.close", "code": 1008})
                    return
                await JSONResponse({"error": closed}, status_code=403, headers={"Cache-Control": "no-store"})(scope, receive, send)
                return
        await self.app(scope, receive, send)


def install(mcp: Any) -> None:
    """Make `mcp.http_app(...)` return the app inside the gate."""
    plain = mcp.http_app

    def http_app(*a: Any, **kw: Any) -> Any:
        return DeliveryGate(plain(*a, **kw), _ui.PREFIX)
    mcp.http_app = http_app
