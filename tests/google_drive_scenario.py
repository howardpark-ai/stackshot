#!/usr/bin/env python3
"""The Drive side of the Google receiver, end to end on a fake Google (no network, no Google library).

The receiver is started as anchor-hub starts it (gworkspace.run) and driven only through what the hub holds afterwards: the resolver, the
webhook, the receiver's pass and renewal pass, the trigger queue, the watches and the push status. Covered:
  * resolve: a file's title and link; "seen" is the newest change by someone else (the file itself, its revisions when the owner changed it last,
    the newest child of a folder); a file no account may open is unreadable, a network error is not.
  * poll: a change on a bound file, a removal, and an added, changed or removed file anywhere below a bound folder; the owner's own change and a
    change that names no file are skipped; the page token moves on, a further page is asked for at once, and only a 404 resets the token.
  * push: a watch is registered, renewed near its end (the old channel stopped), falls back to polling when refused, and the webhook takes only
    the current channel and its token.

    tests/run-suite google_drive        → exit 0 / 1"""
import json, logging, os, pathlib, sys, time, types
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _env
tmp = _scratch.mkdtemp(prefix="gdrive-"); T = pathlib.Path(tmp)
_env.write(tmp, _instance.apply(_instance.base_toml(), keywords=True), prefixes=True, transcripts=("no-such-root", "transcripts"))
os.environ.pop("ANCHOR_HUB_ALLOW_SELF", None)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
sys.path.insert(0, STACK); logging.disable(logging.CRITICAL)

from stackshot.anchors.anchorhub import core, gworkspace as gw

ME, FOLDER_MIME = "ada@example.test", "application/vnd.google-apps.folder"
def by(email, name="Pat"): return {"emailAddress": email, "displayName": name}
PAT, OWN = by("pat@example.test"), by(ME, "Ada")
T1, T2, T3 = "2030-01-01T10:00:00Z", "2030-01-02T10:00:00Z", "2030-01-03T10:00:00Z"
def seen(t): return core.now_iso_at(core._ts(t))

class HttpError(Exception):
    def __init__(self, status): super().__init__(f"HTTP {status}"); self.resp = types.SimpleNamespace(status=status)

class Drive:
    """The fake account: `files` and `revisions` by id, `children` by folder id, `changes` the next changes.list answers, `calls` what was asked."""
    def __init__(self):
        self.files, self.revisions, self.children, self.changes, self.calls, self.fail = {}, {}, {}, [], [], {}
        self.tokens = self.channels = 0
    def handle(self, key, kw):
        self.calls.append((key, kw))
        if key in self.fail: raise self.fail[key]
        if key == "gmail.users.getProfile": return {"historyId": "h1"}
        if key == "drive.changes.getStartPageToken": self.tokens += 1; return {"startPageToken": f"start{self.tokens}"}
        if key == "drive.changes.watch": self.channels += 1; return {"resourceId": f"res{self.channels}", "expiration": str(int((time.time() + 86000) * 1000))}
        if key == "drive.channels.stop": return {}
        if key == "drive.changes.list": return self.changes.pop(0) if self.changes else {"changes": [], "newStartPageToken": kw["pageToken"]}
        if key == "drive.files.get":
            if kw["fileId"] not in self.files: raise HttpError(404)
            return self.files[kw["fileId"]]
        if key == "drive.files.list": return {"files": self.children[kw["q"].split("'")[1]]}
        if key == "drive.revisions.list": return {"revisions": self.revisions[kw["fileId"]]}
        raise AssertionError(key)
    def asked(self, key): return [kw for k, kw in self.calls if k == key]

class Api:
    def __init__(self, root, path, kw=None): self.root, self.path, self.kw = root, path, kw or {}
    def __getattr__(self, name):
        if name == "execute": return lambda: self.root.handle(".".join(self.path), self.kw)
        return lambda *a, **k: Api(self.root, self.path + (name,), k)

G = Drive()
class _HttpRequest:
    def execute(self, *a, **k): return {}
def _module(name, **attrs):
    m = types.ModuleType(name); m.__dict__.update(attrs); sys.modules[name] = m
for _n in ("google", "google.oauth2", "google.auth", "google.auth.transport", "googleapiclient"): _module(_n)
_module("google.oauth2.credentials", Credentials=types.SimpleNamespace(from_authorized_user_file=lambda f: types.SimpleNamespace(valid=True)))
_module("google.auth.transport.requests", Request=object)
_module("googleapiclient.discovery", build=lambda name, version, **k: Api(G, (name,)))
_module("googleapiclient.http", HttpRequest=_HttpRequest)

pathlib.Path(gw.GDIR).mkdir(parents=True, exist_ok=True); pathlib.Path(gw.GDIR, f"{ME}.json").write_text("{}")
pathlib.Path(core.ADIR).mkdir(parents=True, exist_ok=True)
threads = []
gw.threading = types.SimpleNamespace(Thread=lambda target, daemon=True: types.SimpleNamespace(start=lambda: threads.append(target)))
gw.guarded_loop = lambda hub, name, step, **k: step()       # the loop and the renewal thread each run one pass per call
h = core.Hub(); h.bindings = {f"drive:{i}": {"sess"} for i in ("doc", "top", "gone")}
events = []; h.event = lambda anchor, summary, kind="slack": events.append((anchor, kind, summary))
gw.run(h)
one_pass, renew = threads
resolve, hook = h.resolvers["drive"], h.hooks["/hook/drive"]

def queued():
    q, out = h.triggers["google"], []
    while not q.empty(): out.append(q.get())
    return out
def poll(*answers):
    G.changes[:] = answers; del events[:]; del G.calls[:]
    h.trigger("drive", ME); one_pass()

# ---- push: registration
one_pass()
w = h.watches.get("drive:" + ME)
body = G.asked("drive.changes.watch")[0]["body"]
check("watch: the first pass registers one channel and reads as push", G.channels == 1 and w["channel"] == body["id"] and w["secret"] == body["token"] and w["resource"] == "res1" and h.push["drive"][ME]["mode"] == "push", (w, h.push))
check("watch: it is registered from the start token of the bind, at the Drive hook, with no channel to stop", G.asked("drive.changes.watch")[0]["pageToken"] == "start2" and body["address"].endswith("/hook/drive") and not G.asked("drive.channels.stop"), body)

# ---- resolve
def meta(name, **kw): return {"name": name, "webViewLink": f"https://drive.example.test/{name}", "modifiedTime": T3, **kw}
G.files.update({"doc": meta("Plan", lastModifyingUser=PAT), "mine": meta("Mine", lastModifyingUser=OWN), "top": meta("Folder", mimeType=FOLDER_MIME), "own": meta("Own folder", mimeType=FOLDER_MIME)})
G.revisions["mine"] = [{"modifiedTime": T1, "lastModifyingUser": PAT}, {"modifiedTime": T2, "lastModifyingUser": PAT}, {"modifiedTime": T3, "lastModifyingUser": OWN}]
G.children["top"] = [{"modifiedTime": T3, "lastModifyingUser": OWN}, {"modifiedTime": T1, "lastModifyingUser": PAT}]
G.children["own"] = [{"modifiedTime": T2, "lastModifyingUser": OWN}]
r = resolve("drive:doc")
check("resolve: a file last changed by someone else", r == {"title": '"Plan"', "url": "https://drive.example.test/Plan", "seen": seen(T3)}, r)
check("resolve: after the owner's own change, the newest revision by someone else", resolve("drive:mine")["seen"] == seen(T2), resolve("drive:mine"))
check("resolve: a folder's newest child by someone else", resolve("drive:top")["seen"] == seen(T1), resolve("drive:top"))
check("resolve: a folder only the owner wrote in falls back to its newest child", resolve("drive:own")["seen"] == seen(T2), resolve("drive:own"))
G.fail["drive.files.list"] = OSError("broken pipe")
check("resolve: a seen time that cannot be read is None, the title stays", resolve("drive:top") == {"title": '"Folder"', "url": "https://drive.example.test/Folder", "seen": None}, resolve("drive:top"))
G.fail.clear()
r = resolve("drive:nothing")
check("resolve: no account may open it", r["url"] == "" and r["unreadable"].startswith("none of the hub's Google accounts can open it (" + ME + ")"), r)
G.fail["drive.files.get"] = OSError("broken pipe")
check("resolve: a network error is not 'unreadable'", resolve("drive:doc") == {"url": ""}, resolve("drive:doc"))
G.fail.clear()

# ---- poll
def change(fid, who=PAT, removed=False, created=T1, at=T2, name=None, link=None):
    return {"fileId": fid, "removed": removed, "time": at, "file": {"name": name or fid, "createdTime": created, "lastModifyingUser": who, **({"webViewLink": link} if link else {})}}
poll({"changes": [change("doc", link="https://drive.example.test/x")], "newStartPageToken": "p2"})
check("poll: a change of a bound file", events == [("drive:doc", "drive", {"title": '"Plan"', "who": "Pat", "text": "changed it", "url": "https://drive.example.test/x", "ts": T2})], events)
poll({"changes": [change("gone", removed=True, who={})], "newStartPageToken": "p3"})
check("poll: a removal, with no name for who and the open link built from the id", events == [("drive:gone", "drive", {"title": '"gone"', "who": "someone", "text": "removed it", "url": "https://drive.google.com/open?id=gone", "ts": T2})], events)
check("poll: it reads on from the token the last answer gave", G.asked("drive.changes.list")[0]["pageToken"] == "p2", G.asked("drive.changes.list"))
G.files.update({"new": {"parents": ["sub"]}, "old": {"parents": ["sub"]}, "cut": {"parents": ["sub"]}, "sub": {"parents": ["top"]}, "top": meta("Folder", parents=[])})
poll({"changes": [change("new", created=T2), change("old"), change("cut", removed=True)], "newStartPageToken": "p4"})
check("poll: added, changed and removed files anywhere below a bound folder", [(a, s["text"], s["title"]) for a, _k, s in events] == [("drive:top", 'added "new"', '"Folder"'), ("drive:top", 'changed "old"', '"Folder"'), ("drive:top", 'removed "cut"', '"Folder"')], events)
check("poll: an ancestor is looked up once", [k["fileId"] for k in G.asked("drive.files.get") if k["fileId"] == "sub"] == ["sub"], G.asked("drive.files.get"))
poll({"changes": [change("doc", who=OWN), {"driveId": "shared", "time": T2}], "newStartPageToken": "p5"})
check("poll: the owner's own change and a change that names no file say nothing", events == [], events)
poll({"changes": [], "nextPageToken": "p6"})
check("poll: a further page is asked for at once", queued() == [("drive", ME)])
G.fail["drive.changes.list"] = HttpError(503); poll(); G.fail.clear(); poll()
check("poll: a failure other than 404 keeps the token", G.asked("drive.changes.list")[0]["pageToken"] == "p6", G.asked("drive.changes.list"))
G.fail["drive.changes.list"] = HttpError(404); poll(); G.fail.clear(); n = G.tokens; poll()
check("poll: a token Google no longer knows is replaced by one from now", G.asked("drive.changes.list")[0]["pageToken"] == f"start{n}", (n, G.asked("drive.changes.list")))

# ---- push: the webhook
w = h.watches.get("drive:" + ME)
def head(state="change", cid=None, token=None): return {"X-Goog-Channel-ID": cid or w["channel"], "X-Goog-Channel-Token": token or w["secret"], "X-Goog-Resource-State": state}
queued()
check("hook: the current channel asks for a poll", hook(head(), b"") == (200, "ok") and queued() == [("drive", ME)])
check("hook: the sync message asks for none", hook(head("sync"), b"") == (200, "ok") and queued() == [])
check("hook: an unknown channel or a wrong token is refused", hook(head(cid="other"), b"") == (401, "unknown channel") == hook(head(token="wrong"), b"") and hook({}, b"") == (401, "unknown channel") and queued() == [])

# ---- push: renewal and refusal
del G.calls[:]; renew()
check("renew: a channel far from its end is left", not G.asked("drive.changes.watch"), G.calls)
h.watches.put("drive:" + ME, {**w, "expires": int(time.time()) + 60})
renew()
check("renew: a channel near its end is replaced and the old one stopped", h.watches.get("drive:" + ME)["resource"] == "res2" and G.asked("drive.channels.stop") == [{"body": {"id": w["channel"], "resourceId": "res1"}}], (G.calls, h.watches.get("drive:" + ME)))
h.watches.put("drive:" + ME, {**h.watches.get("drive:" + ME), "expires": int(time.time()) + 60})
G.fail["drive.changes.watch"] = HttpError(403); renew(); G.fail.clear()
check("watch: a refused registration reads as polling, with the reason", h.push["drive"][ME] == {"mode": "poll", "error": "HTTP 403"}, h.push["drive"])

print(f"{len(ran)} checks, {len(fails)} failed")
sys.exit(1 if fails else 0)
