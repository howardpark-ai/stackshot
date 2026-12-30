"""delivery_gate.py: the one place a delivery key and a facts key (service/vm_github.py `delivery_key`, `facts_key`) are held to their routes. It wraps the whole HTTP app, before any router: a request that presents such a key as a
bearer is refused unless it is a POST of one of that kind's routes (web/member_reach.py `DELIVERY_ROUTES`, `FACTS_ROUTES`), so a route, a tool or a page added later is refused with nothing written for it."""
from __future__ import annotations

import hashlib
import hmac
import json
import sys
from pathlib import Path
from typing import Any

from starlette.responses import JSONResponse

from stackshot.service import vm_github as _vm_github
from stackshot.web import member_reach as _reach, ui as _ui
from stackshot.web.routes import client_api as _client_api


def _delivery_caller(scope: dict[str, Any]) -> str:
    """The delivery or facts key the request presents, by its client name, "" when it presents none. Every Authorization header is read. A record counts whatever else it says (jobs-only, a member)."""
    hashes = [hashlib.sha256(tok.encode()).hexdigest() for name, value in scope.get("headers") or () if name.lower() == b"authorization" and (tok := _client_api._presented(value.decode("latin-1")))]
    if not hashes:
        return ""
    try:
        records = json.loads(Path(_client_api._CLIENTS).read_text(encoding="utf-8")).items()
    except (OSError, ValueError, AttributeError):      # no readable record: no token is anybody's (client_api._client_machine)
        return ""
    for name, v in records:
        if (_vm_github.delivery_key(str(name)) or _vm_github.facts_key(str(name))) and isinstance(v, dict) and any(hmac.compare_digest(str(v.get("sha256") or ""), h) for h in hashes):
            return str(name)
    return ""


class DeliveryGate:
    def __init__(self, app: Any, prefix: str) -> None:
        self.app = app
        self.delivery, self.facts = (frozenset(f"{p}/client/{what}" for p in ("", prefix) for what in routes) for routes in (_reach.DELIVERY_ROUTES, _reach.FACTS_ROUTES))

    def __getattr__(self, name: str) -> Any:      # what the gate does not have itself (`state`, `router`, `routes` ...) is the app's, as the other wrappers do
        return getattr(self.__dict__["app"], name)

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        kind = scope.get("type")
        if kind in ("http", "websocket") and (who := _delivery_caller(scope)):
            facts = _vm_github.facts_key(who)
            several = sum(name.lower() == b"authorization" for name, _ in scope.get("headers") or ()) > 1      # the handler reads one of them, maybe not the key the gate judged
            if several or not (kind == "http" and scope.get("method") == "POST" and scope.get("path") in (self.facts if facts else self.delivery)):
                print(f"vm-github: machine={who} refused: a {'facts' if facts else 'delivery'} key calls its own routes alone", file=sys.stderr, flush=True)      # never the path: it is the caller's words
                if kind == "websocket":
                    await send({"type": "websocket.close", "code": 1008})
                    return
                await JSONResponse({"error": _reach.FACTS_CLOSED if facts else _reach.DELIVERY_CLOSED}, status_code=403, headers={"Cache-Control": "no-store"})(scope, receive, send)
                return
        await self.app(scope, receive, send)


def install(mcp: Any) -> None:
    """Make `mcp.http_app(...)` return the app inside the gate."""
    plain = mcp.http_app

    def http_app(*a: Any, **kw: Any) -> Any:
        return DeliveryGate(plain(*a, **kw), _ui.PREFIX)
    mcp.http_app = http_app
