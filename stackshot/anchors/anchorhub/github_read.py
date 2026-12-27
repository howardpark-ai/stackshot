"""anchorhub.github_read — the GitHub receiver's reads: held by the hour's read cap, counted in the host's ledger, conditional on a kept ETag, carried by the `gh` CLI."""
import json, os, re
from typing import NamedTuple
from stackshot.core import ghbudget as _gb   # the host's one hourly ledger of GitHub calls, shared with the stackshot server (a locked file under <state>/github)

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
def reader(run, etags: dict, touched: list):
    """→ gh(path, ...), one read through GhCli(run). `etags` (path → ETag) is the poll's, and `touched` collects the conditional paths read with it; both are the caller's, changed in place."""
    transport = GhCli(run)
    def gh(path, conditional=False, capped=True, tags=None, token=None):
        """`tags`: the ETags this read sends and updates (the poll's `etags` unless a caller keeps its own). `token`: read with this token instead of the one `gh` holds (it is struck from any error text)."""
        if capped and (w := held()) > 0: raise RuntimeError(f"the hourly cap on GitHub reads is spent; reads resume in {_gb.held_words(w)}")
        tags = etags if tags is None else tags
        if conditional and tags is etags: touched.append(path)
        a = transport.get(path, conditional, tags.get(path) if conditional else None, token)
        if a.unchanged: return None        # free: not in the ledger
        if a.reached: _gb.note(_gb.READ, caller=caller_of(path))        # a call that never reached GitHub is not counted
        if a.etag is not None: tags[path] = a.etag
        if a.error is not None: raise RuntimeError(scrub(a.error, token)[:120])
        return json.loads(a.body)
    return gh
