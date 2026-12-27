"""anchorhub.github_read — the GitHub receiver's reads: `gh api`, held by the hour's read cap, counted in the host's ledger, conditional on a kept ETag."""
import json, os, re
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
def counted(r, path):
    """A `gh` call GitHub answered goes into the ledger; a call that never reached it (no network) does not."""
    if r.returncode == 0 or not re.search(r"error connecting|could not resolve|timed? ?out|connection (refused|reset)", r.stderr or "", re.I): _gb.note(_gb.READ, caller=caller_of(path))
def reader(run, etags: dict, touched: list):
    """→ gh(path, ...), one read. `run` is subprocess.run or its stand-in. `etags` (path → ETag) is the poll's, and `touched` collects the conditional paths read with it; both are the caller's, changed in place."""
    def gh(path, conditional=False, capped=True, tags=None, token=None):
        """`tags`: the ETags this read sends and updates (the poll's `etags` unless a caller keeps its own). `token`: read with this token instead of the one `gh` holds (it goes to the child's environment as GH_TOKEN,
        never to its arguments, and is struck from any error text)."""
        if capped and (w := held()) > 0: raise RuntimeError(f"the hourly cap on GitHub reads is spent; reads resume in {_gb.held_words(w)}")
        tags = etags if tags is None else tags
        args = ["gh", "api", "-i", path] if conditional else ["gh", "api", path]
        if conditional and tags is etags: touched.append(path)
        if conditional and path in tags: args += ["-H", f"If-None-Match: {tags[path]}"]
        r = run(args, capture_output=True, text=True, timeout=30, **({"env": {**os.environ, "GH_TOKEN": token}} if token else {}))
        if conditional:
            head, _, body = r.stdout.partition("\n\n")
            if head.startswith("HTTP/") and " 304" in head.split("\n")[0]: return None        # unchanged, free: not in the ledger
            counted(r, path)
            for line in head.split("\n"):
                if line.lower().startswith("etag:"): tags[path] = line.split(":", 1)[1].strip()
            if r.returncode: raise RuntimeError(scrub((r.stderr or head).strip(), token)[:120])
            return json.loads(body)
        counted(r, path)
        if r.returncode: raise RuntimeError(scrub(r.stderr.strip(), token)[:120])
        return json.loads(r.stdout)
    return gh
