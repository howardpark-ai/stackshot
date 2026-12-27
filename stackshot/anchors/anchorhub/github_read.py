"""anchorhub.github_read — the GitHub receiver's reads: held by the hour's read cap, counted in the host's ledger, conditional on a kept ETag, carried by the `gh` CLI, or over HTTP where `[anchor_hub] github_http_reads` is on and stackshot holds a token of its own."""
import http.client, json, os, re, urllib.error, urllib.parse, urllib.request
from typing import NamedTuple
from stackshot.core import config as _cfg
from stackshot.core import ghbudget as _gb   # the host's one hourly ledger of GitHub calls, shared with the stackshot server (a locked file under <state>/github)
from stackshot.github import ghsync as _ghs

def scrub(text, token): return str(text).replace(token, "***") if token else str(text)      # an error text never carries a token
def held():
    """Seconds until the hourly read cap has room (0 = it has): the cap is the ledger's, shared with the server (ghbudget.py, [github] read_budget)."""
    return _gb.wait(_gb.READ, _gb.read_cap())
def caller_of(path):
    """The ledger tag of a read, by endpoint."""
    p = path.split("?", 1)[0]
    for tag, pat in (("hub_comments", r"/(comments|reviews)$"), ("hub_checks", r"/check-runs$|/git/commits/"), ("hub_release", r"/releases"), ("hub_notifications", r"^/?notifications"),
                     ("hub_list", r"/issues$"), ("hub_issue", r"/issues/\d+$"), ("hub_pull", r"/pulls/\d+$")):
        if re.search(pat, p): return tag
    return "receivers"
class Answer(NamedTuple):
    """What a transport brought back for one GET."""
    unchanged: bool = False        # a 304 to the ETag sent: nothing to read
    reached: bool = True           # GitHub answered (False: no network)
    etag: str | None = None        # the answer's ETag, when it carried one (a failed answer's too)
    body: str = ""
    error: str | None = None       # why the read failed, stripped and not yet scrubbed; None: it did not
class GhCli:
    """The transport that starts one `gh api` child for each GET. `run` is subprocess.run or its stand-in."""
    def __init__(self, run): self.run = run
    def get(self, path, conditional, etag, token) -> Answer:
        """`conditional`: ask for the headers, so the answer's ETag comes back; `etag` (or None) is then sent as If-None-Match. `token`: instead of the one `gh` holds; it goes to the child's environment as GH_TOKEN, never to its arguments."""
        args = ["gh", "api", "-i", path] if conditional else ["gh", "api", path]
        if etag is not None: args += ["-H", f"If-None-Match: {etag}"]
        r = self.run(args, capture_output=True, text=True, timeout=30, **({"env": {**os.environ, "GH_TOKEN": token}} if token else {}))
        head, body, new = "", r.stdout, None
        if conditional:
            head, _, body = r.stdout.partition("\n\n")
            if head.startswith("HTTP/") and " 304" in head.split("\n")[0]: return Answer(unchanged=True)
            for line in head.split("\n"):
                if line.lower().startswith("etag:"): new = line.split(":", 1)[1].strip()
        reached = r.returncode == 0 or not re.search(r"error connecting|could not resolve|timed? ?out|connection (refused|reset)", r.stderr or "", re.I)
        return Answer(reached=reached, etag=new, body=body, error=(r.stderr or head).strip() if r.returncode else None)
def own_token(token):
    """The token an HTTP read signs with, "" for a read that stays on `gh`: the switch is off, or `gh` holds the only sign-in (no token for this read, no [github] token_file). `gh` is never asked for its token."""
    if _cfg.get("anchor_hub", "github_http_reads") is not True: return ""
    if token: return token
    path = str(_cfg.get("github", "token_file") or "").strip()
    return _ghs.token(path) if path else ""      # with no path, token() would ask `gh auth token`
class _SameHostAuth(urllib.request.HTTPRedirectHandler):
    """A redirect to another host or scheme goes without the token."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None and urllib.parse.urlsplit(newurl)[:2] != urllib.parse.urlsplit(req.full_url)[:2]: new.remove_header("Authorization")
        return new
_OPENER = urllib.request.build_opener(_SameHostAuth)
class HttpGet:
    """The transport that sends one GET itself. Its error texts are worded as `gh api` words them, which is what the receiver reads them by."""
    def get(self, path, conditional, etag, token) -> Answer:
        api = _ghs.api_url()
        headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "stackshot-anchor-hub", "Authorization": f"Bearer {token}"}
        if etag is not None: headers["If-None-Match"] = etag
        try:
            try:
                with _OPENER.open(urllib.request.Request(f"{api}/{path.lstrip('/')}", headers=headers), timeout=30) as r: status, raw, hdr = r.status, r.read(), r.headers
            except urllib.error.HTTPError as e: status, raw, hdr = e.code, e.read(), e.headers
        except (OSError, http.client.HTTPException) as e: return Answer(reached=False, error=f"error connecting to {urllib.parse.urlsplit(api).netloc}: {type(e).__name__}: {e}")
        except ValueError: return Answer(reached=False, error="the request could not be built")      # the library's own message would quote the token
        if conditional and status == 304: return Answer(unchanged=True)
        body, new = raw.decode("utf-8", "replace"), hdr.get("etag") if conditional else None
        if 200 <= status < 300: return Answer(etag=new, body=body)
        try: said = json.loads(body)["message"]
        except (ValueError, KeyError, TypeError): said = ""
        return Answer(etag=new, body=body, error=f"gh: {said} (HTTP {status})" if said else f"gh: HTTP {status}")
def reader(run, etags: dict, touched: list):
    """→ gh(path, ...), one read through GhCli(run), or through HttpGet where own_token gives one. `etags` (path → ETag) is the poll's, and `touched` collects the conditional paths read with it; both are the caller's, changed in place."""
    cli, direct = GhCli(run), HttpGet()
    def gh(path, conditional=False, capped=True, tags=None, token=None):
        """`tags`: the ETags this read sends and updates (the poll's `etags` unless a caller keeps its own). `token`: read with this token instead of the one `gh` holds (it is struck from any error text)."""
        if capped and (w := held()) > 0: raise RuntimeError(f"the hourly cap on GitHub reads is spent; reads resume in {_gb.held_words(w)}")
        tags = etags if tags is None else tags
        if conditional and tags is etags: touched.append(path)
        own = own_token(token)
        a = (direct if own else cli).get(path, conditional, tags.get(path) if conditional else None, own or token)
        if a.unchanged: return None        # free: not in the ledger
        if a.reached: _gb.note(_gb.READ, caller=caller_of(path))        # a call that never reached GitHub is not counted
        if a.etag is not None: tags[path] = a.etag
        if a.error is not None: raise RuntimeError(scrub(a.error, own or token)[:120])
        return json.loads(a.body)
    return gh
