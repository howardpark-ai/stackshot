"""Scenario test for the second basis of a plain-text `said` (service/gates.py `board_said`, `_said_plain`, `gate_said(item=…)`, service/update.py) — fixture data, no live store, no network, no
server socket (the server module is imported and called in-process, on a temporary config; the transcripts are fixture files in a temporary directory, never the host's).

A short park needs the owner's recorded words. When his words are his own board answer on the item (his entry, recorded by the server), no transcript holds them (a lead's box cannot read one, and a front
agent's transcript has only a relay of them), so a plain `said` is also checked against his answers and comments on THAT item. Covers: a quote that is a run of his board answer is stored as a checked
Acked-by with the answer's own time, with no readable transcript and with one that does not hold the words; the whitespace of the quote does not matter; a GitHub comment of his counts with its comment id and
url only; the entry counts for the wake rules (`_owner_quote_on`) while the answer is within cap_days and not after; another member's comment, an agent's comment (via mcp), a mail tick, and a quote his
answers do not hold are all refused when the transcript is readable and stored unchecked (no words) when it is not, never as his words; an answer of another item is none; a transcript message that holds the
text is used as before (its uuid, its time); the structured form is unchanged; an update parks an item on his answer, refuses the same park on another member's comment, and stores the entry.

    tests/run-suite said_board_answer        → exit 0 / 1"""
import json, logging, os, pathlib, re, sys, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _midnight
tmp = _scratch.mkdtemp(prefix="saidboard-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"), ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"),
                 ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml = _instance.set_person(toml)
toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[home] "]', toml); assert n == 1
toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/transcripts"]', toml); assert n == 1      # never the host's transcripts
toml += '\n[[members]]\nname = "Pat"\nemails = ["pat@example.org"]\n'                                          # a second member: his comment is not the owner's word
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "transcripts/-home-x"): (T / d).mkdir(parents=True)
_midnight.wait_out("Asia/Dubai")
now0 = time.time(); DAY = 86400.0
U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(("home-owner", "home-stew"), 1)}
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a"} for n, u in U.items()}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project", "session": "home-stew",
                                                                                "status": "active", "board": [], "board_open": 0, "agents": {"home-stew": "the front"}, "back_agents": {}}}}))
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\ndisplay-name: home-stew\nagents:\n  home-stew: the front\n---\n\n# Alpha\n")
(T / "store/next-id").write_text("500"); (T / "store/anchors.json").write_text("{}")

fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
sys.path.insert(0, STACK); logging.disable(logging.INFO)
from stackshot.service import gates; from stackshot.web import server; from stackshot.service import owner_words as _owner_words; from stackshot.service import update as _update_svc
from stackshot.waits import waiting as W; from stackshot.web import publish as _web_publish; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route
from stackshot.service import telling
_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
telling.tell_woken = lambda gid, owner, note, tag="wake": None
(T / "state/waiting.json").write_text(json.dumps({"baseline": now0 - 100 * DAY, "seen": {}, "reported": []}))

def uid(n): return f"00000000-0000-4000-8000-{n:012d}"
SESS, AWAY = uid(1), uid(2)          # a session whose transcript is on this box and one whose is not (a lead's box)
MSG = "I will look at it on Monday, parked until then"
row = {"type": "user", "uuid": uid(10), "parentUuid": None, "origin": {"kind": "human"}, "message": {"role": "user", "content": MSG}, "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now0 - 3600))}
(T / "transcripts/-home-x" / f"{SESS}.jsonl").write_text(json.dumps(row) + "\n", encoding="utf-8")

ANS = "Done - park it until Thursday 2pm"
TA = now0 - 2 * DAY
ans = lambda **kw: {"ts": TA, "kind": "decision", "text": ANS, "via": "board", **kw}
def item_of(*answers, i=1, **meta): return {"id": str(i), "subject": f"[home] item {i}", "status": "open", "metadata": {"owner": U["home-owner"], "project": "projects/alpha", "answers": list(answers), **meta}}
def gate(quote, item, sess=AWAY, dry=False):
    try: return gates.gate_said(quote, sess, "home-agent", dry=dry, item=item), ""
    except Exception as e: return None, str(e)
stored_as_his = lambda got: bool(got) and got[0]["checked"] and got[0]["tag"] == "Acked-by"

# ---- his board answer is a basis
got, why = gate("park it until Thursday 2pm", item_of(ans()))
check("a run of his board answer is a checked Acked-by with the answer's own time (no transcript to read)",
      stored_as_his(got) and got[0]["ts"] == TA and got[0]["msg"].startswith("board-answer@") and got[0]["by"] == "home-agent" and got[0]["prompt_source"] == "board" and "board" not in got[0], (got, why))
got, why = gate("park it until   Thursday\n2pm", item_of(ans()))
check("the whitespace of the quote does not matter", stored_as_his(got), (got, why))
got, why = gate("park it until Thursday 2pm", item_of(ans()), sess=SESS)
check("a readable transcript that does not hold the text is no obstacle: his answer on the item stands", stored_as_his(got) and got[0]["ts"] == TA, (got, why))
got, why = gate("park it until Thursday 2pm", item_of(ans()), dry=True)
check("the dry preread of the update path returns without any lookup", stored_as_his(got), (got, why))
got, why = gate(ANS, item_of({"ts": TA, "kind": "decision", "choice": "Park", "choice_line": "Park it until Thursday", "via": "board"}))
check("a button he pressed is read as its option and line: a text that is not in it is not his", not stored_as_his(got), (got, why))
got, why = gate("Park: Park it until Thursday", item_of({"ts": TA, "kind": "decision", "choice": "Park", "choice_line": "Park it until Thursday", "via": "board"}))
check("…and a run of the option and its line is", stored_as_his(got), (got, why))
got, why = gate("park it until Thursday 2pm", item_of({"ts": TA, "kind": "comment", "text": ANS, "via": "github", "comment_id": 7, "url": "https://github.com/x/y/issues/1#issuecomment-7"}))
check("his GitHub comment counts with its comment id and url", stored_as_his(got), (got, why))
got, why = gate("park it until Thursday 2pm", item_of({"ts": TA, "kind": "comment", "text": ANS, "via": "github"}), sess=SESS)
check("a GitHub entry without its comment id and url is refused", got is None and "no answer or comment of his own on this item holds it" in why, (got, why))

# ---- the entry counts for the wake rules like a transcript message, within cap_days
got, _ = gate("park it until Thursday 2pm", item_of(ans()))
check("the owner words behind a park read the entry (a checked said entry)", got and _owner_words._owner_words_on({}, got, W.cap_days()) == "a checked said entry", got)
old, _ = gate("park it until Thursday 2pm", item_of(ans(ts=now0 - 20 * DAY)))
check("an answer older than cap_days is stored with its own old time and counts for nothing", old and old[0]["ts"] == now0 - 20 * DAY and _owner_words._owner_words_on({}, old, W.cap_days()) == "", old)

# ---- not his: refused when the transcript is readable, never stored as his words when it is not
others = (("another member's comment", ans(by="Pat")), ("an agent's comment (via mcp)", ans(via="mcp")), ("the server settling a send step (via mail)", ans(via="mail")),
          ("an entry with no way (via) at all", {k: v for k, v in ans().items() if k != "via"}))
for what, rec in others:
    got, why = gate("park it until Thursday 2pm", item_of(rec), sess=SESS)
    check(f"{what}: refused against a readable transcript", got is None and "holds that text" in why, (got, why))
    got, why = gate("park it until Thursday 2pm", item_of(rec))
    check(f"{what}: not his words when no transcript can be read (stored unchecked, as before)", got and not got[0]["checked"], (got, why))
got, why = gate("park it until Friday", item_of(ans()), sess=SESS)
check("a quote his answers do not hold is refused, and the refusal names both bases", got is None and "transcript" in why and "answer or comment of his own on this item" in why, why)
# ---- the item shows a button answer as "<button> — <note>": the note alone and that whole line are both his words
KO = "\ubaa9\uc694\uc77c \uc624\ud6c4 2\uc2dc\uae4c\uc9c0 \ud30c\ud0b9\ud574\uc918"      # a Korean note (as escapes: the public scan flags literal Hangul)
btn = {"ts": TA, "kind": "decision", "choice": "Done", "choice_line": "Finished it", "text": KO, "via": "board"}
got, why = gate(KO, item_of(btn))
check("a button answer with a note: the note alone is his", stored_as_his(got) and got[0]["ts"] == TA, (got, why))
got, why = gate("Done \u2014 " + KO, item_of(btn))
check("…and so is the line the item shows, '<button> \u2014 <note>'", stored_as_his(got) and got[0]["ts"] == TA, (got, why))
got, why = gate("Done  \u2014\n" + KO, item_of(btn))
check("…whitespace aside", stored_as_his(got), (got, why))
got, why = gate("Done: Finished it", item_of(btn))
check("…and '<button>: <line>' of the button", stored_as_his(got), (got, why))
got, why = gate("B \u00b7 Done \u2014 " + KO, item_of({**btn, "letter": "B"}))
check("a lettered button is shown as 'B \u00b7 <label>'", stored_as_his(got), (got, why))
got, why = gate("Done - " + KO, item_of(btn))
check("…and its ASCII twin '<button> - <note>'", stored_as_his(got) and got[0]["ts"] == TA, (got, why))
for q in ("Done", "Done \u2014", "Done -", "Done \u2014 ", "\u2014 " + KO):
    got, why = gate(q, item_of(btn), sess=SESS)
    check(f"the button's name alone ({q!r}) is refused when the answer has a note", got is None, (got, why))
got, why = gate("Done", item_of({"ts": TA, "kind": "decision", "choice": "Done", "choice_line": "Finished it", "via": "board"}))
check("a button answer with no note still holds its own name (as before)", stored_as_his(got), (got, why))
got, why = gate("Skip \u2014 " + KO, item_of(btn), sess=SESS)
check("a wrong button in front of his note is refused, and the refusal says how the item shows an answer", got is None and "<button> \u2014 <note>" in why and "not counted twice" in why, (got, why))
got, why = gate("Done \u2014 " + KO + " and more", item_of(btn), sess=SESS)
check("words added after his note are not his", got is None, (got, why))

got, why = gate("park it until Friday", item_of(ans()))
check("…and with no transcript is stored unchecked, never as his words", got and not got[0]["checked"], (got, why))
got, why = gate("park it", {"id": "9", "metadata": {"answers": []}}, sess=SESS)
check("an item with no answer of his (another item's answer is none) refuses the same text", got is None, (got, why))
got, why = gate("park it until Thursday 2pm", None)
check("a create has no item: the transcript alone, as before", got and not got[0]["checked"], (got, why))

# ---- the transcript path is as it was
got, why = gate("parked until then", item_of(ans()), sess=SESS)
check("a transcript message that holds the text is used: its uuid and its time", stored_as_his(got) and got[0]["msg"] == uid(10) and got[0]["session"] == SESS and abs(got[0]["ts"] - (now0 - 3600)) < 5, (got, why))
got, why = gate("parked until then", None, sess=SESS)
check("…the same with no item", stored_as_his(got) and got[0]["msg"] == uid(10), (got, why))
got, why = gate([{"tag": "Acked-by", "quote": "park it until Thursday 2pm", "msg": uid(99)}], item_of(ans()), sess=SESS)
check("the structured form keeps the transcript only: a quote of his answer with a made-up msg is refused", got is None and "no message" in why, (got, why))

# ---- an update: the park on his board answer
def day(n): return time.strftime("%Y-%m-%d", time.gmtime(now0 + n * DAY + 4 * 3600))
def put(i, *answers):
    p = T / f"store/a/{i}.json"
    p.write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": "- A thing\n- It lives here\n- Done when done", "status": "open", "updated": now0 - 5 * DAY, "state_updated": now0 - 5 * DAY, "confirmed": now0 - 5 * DAY,
                             "metadata": {"owner": U["home-owner"], "project": "projects/alpha", "next": "home-owner: check the thing", "answers": list(answers)}}))
rd = lambda i: json.loads((T / f"store/a/{i}.json").read_text())
def upd(i, said):
    try: return _update_svc._update(f"a{i}", wake=day(3), wait_kind="time", said=said, sender="home-owner"), ""
    except Exception as e: return None, str(e)
put(31, ans(ts=now0 - 3600)); out, why = upd(31, "park it until Thursday 2pm")
m = rd(31).get("metadata") or {}
check("update: a park on a plain said that is his board answer is stored", out is not None and (m.get("said") or [{}])[0].get("checked") is True and (m.get("said") or [{}])[0].get("prompt_source") == "board" and bool(W.wake_value(m)), (out, why, m))
put(32, ans(ts=now0 - 3600, by="Pat")); out, why = upd(32, "park it until Thursday 2pm")
check("update: the same park on another member's comment is not stored as his words", not ((rd(32).get("metadata") or {}).get("said") or [{}])[0].get("checked"), (out, why, rd(32).get("metadata")))
put(33, ans(ts=now0 - 3600)); out, why = upd(33, "park it until Friday")
check("update: a quote his answers do not hold is not stored as his words", not ((rd(33).get("metadata") or {}).get("said") or [{}])[0].get("checked"), (out, why, rd(33).get("metadata")))

# ---- the hint that his answer on the item needs no said entry: worded for a write on an item, absent on a create (item None), through gate_said itself
HINT = "his answer on the item needs no said entry: send the call without it"
got, why = gate("park it until Friday", item_of(ans()), sess=SESS)
check("hint, plain quote refused on an existing item: the refusal ends with the no-said-entry line", got is None and why.endswith(". For a wait or a park, " + HINT), why[-200:])
got, why = gate("park it until Friday", None, sess=SESS)
check("hint, plain quote refused on a create (no item): the refusal is the form alone, no such line", got is None and "holds that text" in why and "needs no said entry" not in why, why[-200:])
for what, spec in (("missing msg", [{"tag": "Acked-by", "quote": "go on"}]), ("malformed msg", [{"tag": "Acked-by", "quote": "go on", "msg": "nope"}])):
    got, why = gate(spec, item_of(ans()), sess=SESS)
    check(f"hint, structured entry with a {what} on an existing item: the refusal carries the no-said-entry line", got is None and why.endswith(". For a wait or a park, " + HINT), why[-200:])
    got, why = gate(spec, None, sess=SESS)
    check(f"hint, structured entry with a {what} on a create (no item): the refusal carries the form alone", got is None and "said[0]" in why and "needs no said entry" not in why, why[-200:])

print(f"{len(ran) - len(fails)}/{len(ran)} ok")
sys.exit(1 if fails else 0)
