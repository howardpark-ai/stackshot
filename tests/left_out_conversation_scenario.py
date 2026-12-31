"""Scenario test for a conversation that is never read (model/said.py `hidden`) - made-up ids put into the set, fixture transcripts, no live store, no network, no server.

Covers: said.find_transcript (none for a reader of words, the path for a reader of states), said.locate (on this box and on the agents' box) and the check of a
quote answer as for a transcript the box does not have, whatever the id's case; the said gate searches no older conversation in its place; the pane-stopped read
and the puller give the kind of the stop without its words; the running subagents are listed without words. Other conversations are read as before.

    tests/run-suite left_out_conversation        → exit 0 / 1"""
import hashlib, json, os, pathlib, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _env
tmp = _scratch.mkdtemp(prefix="leftout-"); T = pathlib.Path(tmp)
_env.write(tmp, _instance.apply(_instance.base_toml()), transcripts=("transcripts",), rulebook=False, rules=False, timezone=None)
for d in ("store", "state", "secrets", "brain", "transcripts/-w"): (T / d).mkdir(parents=True)
os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
sys.path.insert(0, STACK)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

from stackshot.audit import subagent_tie
from stackshot.fleet import puller
from stackshot.model import said
from stackshot.service import gates
from stackshot.service import pane_recovery as pr

GONE, NEAR = "abcdef00-0000-4000-8000-0000000000aa", "abcdef00-0000-4000-8000-0000000000bb"       # made up
MSG = "00000000-0000-4000-8000-000000000001"
said.HIDDEN.add(hashlib.sha256(GONE.encode()).hexdigest())
ROOT = str(T / "transcripts")


def attempt(call):
    """What `call` returns, else the exception it raised: one check fails and the next ones still run."""
    try:
        return call()
    except Exception as e:  # noqa: BLE001
        return e


def transcript(sid, error="rate_limit"):
    f = T / "transcripts" / "-w" / f"{sid}.jsonl"
    rows = [{"type": "user", "uuid": MSG, "origin": {"kind": "human"}, "timestamp": "2026-06-09T00:00:00Z", "message": {"content": "please ship the made up thing"}},
            {"type": "assistant", "isApiErrorMessage": True, "error": error, "timestamp": "2026-06-09T00:01:00Z", "message": {"content": [{"type": "text", "text": f"API Error: 400 words of {sid}"}]}}]
    f.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return str(f)


gone, near = transcript(GONE), transcript(NEAR)

check("1 find_transcript: none, in either case of the id", said.find_transcript(GONE, ROOT) is None and said.find_transcript(GONE.upper(), [ROOT]) is None, said.find_transcript(GONE, ROOT))
got = attempt(lambda: said.find_transcript(GONE, ROOT, states_only=True))
check("1 find_transcript: the path for a reader of states", str(got) == gone, got)
check("1 find_transcript: another conversation as before", str(said.find_transcript(NEAR, ROOT)) == near)
got = said.verify(GONE, MSG, "ship the made up thing", ROOT)
check("1 the quote check: not readable here, nothing refused", got["code"] == "unreadable" and got["checked"] is False and got["path"] == "", got)
got = said.verify(NEAR, MSG, "ship the made up thing", ROOT)
check("1 the quote check: another conversation is checked", got["code"] == "ok" and got["checked"] is True, got)

was = said._ab.enabled, said._ab.glob
asked = []
said._ab.enabled, said._ab.glob = (lambda: True), (lambda pattern: asked.append(pattern) or [])
try:
    check("2 locate on the agents' box: none, and the box is not asked", said.locate(GONE.upper(), ROOT) is None and asked == [], asked)
    said.locate(NEAR, ROOT)
    check("2 locate on the agents' box: another conversation is looked for", len(asked) == 1, asked)
finally:
    said._ab.enabled, said._ab.glob = was

# the said gate: the newest conversation is the one never read, and an older one holds other words
gates._said_candidates = lambda sess: ("perm", [GONE, NEAR])
gates._clients.require_links_copy = lambda **kw: None
spec = {"msg": MSG, "quote": "words he said in the newest one", "kind": said.WORDS}
got = attempt(lambda: gates._said_verify("pane", spec, ROOT, (), ()))
check("3 the said gate, a list entry: stored unchecked, the older one is not asked", isinstance(got, tuple) and got[0] == GONE and got[1]["code"] == "unreadable", got)
got = attempt(lambda: gates._said_plain("words he said in the newest one", "pane", ROOT, (), (), ""))
check("3 the said gate, plain text: stored unchecked, not refused", isinstance(got, list) and got[0]["msg"] == "" and got[0]["quote"].startswith("words he said"), got)

pr._anc.canonical = lambda who, nm=None: who
KIND = "a usage limit"
for n, (chain, want) in enumerate((([NEAR, GONE], KIND), ([GONE], KIND), ([GONE, NEAR], f"words of {NEAR}"), ([NEAR], f"words of {NEAR}"))):
    pr._sr.transcripts = lambda sid, chain=chain: chain
    got = pr._pane_stuck(f"pane-{n}")
    check(f"4 the pane-stopped read, conversations {[c[-2:] for c in chain]}", got == want if want == KIND else want in got, got)
puller._transcript_roots = lambda: [ROOT]
check("4 the puller: stopped, by its kind and without words", puller.stopped(GONE) == KIND, puller.stopped(GONE))
check("4 the puller: another conversation as before", f"words of {NEAR}" in puller.stopped(NEAR), puller.stopped(NEAR))
for error, want in (("billing_error", "a credit limit"), ("unknown", "an API error")):
    check(f"4 the kind of a {error} stop", said.transcript_error(transcript(GONE, error)) == want, said.transcript_error(gone))
transcript(GONE)

for sid, words in ((GONE, ""), (NEAR, "do the made up thing")):
    subs = T / "transcripts" / "-w" / sid / "subagents"
    subs.mkdir(parents=True)
    (subs / "agent-a1.jsonl").write_text(json.dumps({"type": "user", "message": {"content": "do the made up thing"}}) + "\n")
    (subs / "agent-a1.meta.json").write_text('{"description": "do the made up thing"}')
    got = attempt(lambda sid=sid: subagent_tie.running(sid, ROOT, time.time()))
    seen = [(x["id"], x["description"], x["brief"], x["text"].strip() == "", x["at"] > 0) for x in got] if isinstance(got, list) else got
    check(f"5 running(): the subagent of {sid[-2:]} is listed, with words only when they may be read", seen == [("a1", words, words, not words, True)], got)

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed" + ("" if not fails else f"; FAILED: {len(fails)}"))
sys.exit(1 if fails else 0)
