"""drive.py (web/routes): the Drive opener page, `GET /drive?id=<file id>&u=<account>#p=<percent-encoded local folder or file path>`, which a link in an item, a canvas or a chat points at.

On Windows the page offers the local folder (`<scheme>:open?id=..&p=..`, only with [ui] drive_scheme set; a program on the reader's PC answers it) and the file in Drive; on another device it goes to Drive at once.
The path is in the fragment, which a browser never sends: the server neither reads, logs nor stores it, and the page's script shows it and puts it, still encoded as it came, into the local address. Nothing opens the local scheme without a
tap. The values put into an address are judged in core/drive_open.py. Signing in is the board pages' own; the page reads no store and writes nothing."""
from __future__ import annotations

import base64
import hashlib
import html

from starlette.requests import Request
from starlette.responses import HTMLResponse, Response

from stackshot.core import drive_open as _drive
from stackshot.core import theme as _theme
from stackshot.web import i18n as _i18n
from stackshot.web.auth.signin import _ui_guard
from stackshot.web.ui import under

SCRIPT = r"""(function(){
var r=document.documentElement;
try{var s=localStorage.getItem('stackshot-theme');if(s==='dark'||s==='light')r.setAttribute('data-theme',s)}catch(e){}
var drive=document.getElementById('drive'),local=document.getElementById('local'),shown=document.getElementById('path'),none=document.getElementById('none');
var ua=navigator.userAgentData,win=/^win/i.test((ua&&ua.platform)||navigator.platform||'');
function read(){var m=/(?:^#|&)p=([^&]*)/.exec(location.hash),raw=m?m[1]:'',p='';try{p=decodeURIComponent(raw)}catch(e){}if(!p||p.length>4096||/[\u0000-\u001f\u007f]/.test(p))return['',''];return[raw.replace(/#/g,'%23'),p]}
function draw(){
var got=read(),raw=got[0],p=got[1],any=!!drive;
if(win&&local){var id=local.getAttribute('data-id'),q=[];if(id)q.push('id='+encodeURIComponent(id));if(raw)q.push('p='+raw);
local.hidden=!q.length;if(q.length){local.href=local.getAttribute('data-scheme')+':open?'+q.join('&');any=true}else local.removeAttribute('href');
shown.textContent=p;shown.hidden=!p}
none.hidden=any}
if(!win&&drive){location.replace(drive.href);return}
draw();window.addEventListener('hashchange',draw)})();"""
HASH = "'sha256-" + base64.b64encode(hashlib.sha256(SCRIPT.encode("utf-8")).digest()).decode("ascii") + "'"

_HEADERS = {
    "Cache-Control": "no-store",
    "Content-Security-Policy": f"default-src 'none'; script-src {HASH}; style-src 'unsafe-inline'; img-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",      # the address holds the account
}
_STYLE = ("body{margin:0 auto;max-width:28rem;padding:1.25rem;background:var(--bg);color:var(--fg);font:16px/1.5 system-ui,-apple-system,sans-serif}"
          "h1{font-size:1.2rem}"
          "a.go{display:block;box-sizing:border-box;min-height:44px;margin:.75rem 0;padding:.65rem 1rem;border:1px solid var(--line);border-radius:8px;background:var(--card);color:var(--fg);text-align:center;text-decoration:none}"
          "a.go#local{border-color:var(--acc);background:var(--acc);color:var(--on-acc)}"
          "code{display:block;color:var(--mut);overflow-wrap:anywhere}p{color:var(--mut)}[hidden]{display:none!important}")


def page(fid: str, user: str) -> str:
    """The page for a file id and an account (either may be "" or refused), in the request's language. The script decides what the reader's device shows."""
    e, t = html.escape, _i18n.t
    fid, url, scheme = _drive.file_id(fid), _drive.drive_url(fid, user), _drive.scheme()
    title = e(t("drive.title"))
    local = f'<a class="go" id="local" data-scheme="{e(scheme)}" data-id="{e(fid)}" hidden>{e(t("drive.local"))}</a>' if scheme else ""
    web = f'<a class="go" id="drive" href="{e(url)}">{e(t("drive.web"))}</a>' if url else ""
    return (f'<!doctype html><html lang="{e(_i18n.current())}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta name="robots" content="noindex,nofollow">'
            f'<title>{title}</title><link rel="icon" href="{e(under("/favicon.svg"))}" type="image/svg+xml"><style>{_theme.CSS}{_STYLE}</style></head><body><h1>{title}</h1>'
            f'{local}{web}<code id="path" hidden></code><p id="none" hidden>{e(t("drive.none"))}</p><script>{SCRIPT}</script></body></html>')


async def drive(request: Request) -> Response:
    denied = _ui_guard(request)
    if denied is not None:
        return denied
    return HTMLResponse(page(request.query_params.get("id") or "", request.query_params.get("u") or ""), headers=_HEADERS)


def register(mcp) -> None:
    mcp.custom_route(_drive.PATH, methods=["GET"])(drive)
