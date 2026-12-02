"""Scenario test for the unverified-`said` line of the access log (service/gates.note_unverified_said, called where update, complete and create store a write; docs/access-log.md): a write that stores a
`said` no transcript or board answer vouched for leaves one `said_unverified` line (tool, item, caller, `said_verified: false`, the length of the words, never the words); a verified `said` and no `said`
leave none; a refused write leaves none. Fixture data, no network, the transcripts a temporary folder.

    tests/run-suite said_unverified_log        -> exit 0 / 1"""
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

from stackshot.core import access_log
from stackshot.fleet.sessions_registry import _session_label
from stackshot.service import create as _create_svc
ACC = lambda: [json.loads(l) for p in sorted((T / "state/access").glob("*.jsonl")) for l in p.read_text().splitlines()] if (T / "state/access").is_dir() else []
LINES = lambda: [r for r in ACC() if r["event"] == "said_unverified"]
UNKNOWN = "park it until Friday, he said so in a talk nobody can check"
ANS = "Done - park it until Thursday 2pm"; TA = now0 - 3600
ans = lambda: {"ts": TA, "kind": "decision", "text": ANS, "via": "board"}
def day(n): return time.strftime("%Y-%m-%d", time.gmtime(now0 + n * DAY + 4 * 3600))
def put(i, *answers):
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": "- A thing\n- It lives here\n- Done when done", "status": "open", "updated": now0 - 5 * DAY,
        "state_updated": now0 - 5 * DAY, "confirmed": now0 - 5 * DAY, "metadata": {"owner": U["home-owner"], "project": "projects/alpha", "next": "home-owner: check the thing", "answers": list(answers)}}))
def upd(i, said, **kw):
    try: return _update_svc._update(f"a{i}", said=said, sender=AWAY, **kw), ""
    except Exception as e: return None, str(e)
def stored_checked(i): return [e.get("checked") for e in (json.loads((T / f"store/a/{i}.json").read_text()).get("metadata") or {}).get("said") or []]

put(1); n0 = len(LINES()); out, why = upd(1, UNKNOWN)
rows = LINES()[n0:]
check("update: an unchecked said is stored", out is not None and stored_checked(1) == [False], (out, why, stored_checked(1)))
check("update: one said_unverified line", len(rows) == 1, rows)
r = rows[0] if rows else {}; d = r.get("detail") or {}
check("update: the line names the tool, the item, the caller and said_verified false", d.get("tool") == "update" and d.get("item") == "a1" and d.get("said_verified") is False and r.get("actor") == _session_label(AWAY), r)
from stackshot.core.instance import NAME as _INSTANCE
check("update: a single-board config's line names its board (the instance's name), not an empty field", bool(_INSTANCE) and r.get("board") == _INSTANCE, r)
check("update: the line holds the length of the words, not the words", d.get("said_len") == len(UNKNOWN) and d.get("entries") == 1 and "Friday" not in json.dumps(r), r)

put(2, ans()); n0 = len(LINES()); out, why = upd(2, "park it until Thursday 2pm", wake=day(3), wait_kind="time")
check("update: a verified said is stored checked", out is not None and stored_checked(2) == [True], (out, why, stored_checked(2)))
check("update: ...and writes no line", len(LINES()) == n0, LINES()[n0:])

put(3); n0 = len(LINES()); out, why = upd(3, None, next="home-owner: check the thing again")
check("update: no said, no line", out is not None and len(LINES()) == n0, (out, why, LINES()[n0:]))

put(4); n0 = len(LINES()); out, why = upd(4, [{"tag": "Acked-by", "quote": "never said this", "msg": uid(99), "session": SESS}])
check("update: a refused write (no such message in a readable transcript) leaves no line", out is None and len(LINES()) == n0, (out, why, LINES()[n0:]))

put(5); n0 = len(LINES())
try: out, why = _update_svc._update("a5", status="completed", outcome="done", reason="finished", outcome_text="- finished", dropped=[1], said=UNKNOWN, sender=AWAY), ""
except Exception as e: out, why = None, str(e)
rows = LINES()[n0:]
check("complete: the close stores it and one line names tool complete", out is not None and len(rows) == 1 and (rows[0].get("detail") or {}).get("tool") == "complete", (out, why, rows))

n0 = len(LINES())
try: gid, reply = _create_svc.create_item("[home] a new thing to do", "- A thing\n- It lives here\n- Done when done", "projects/alpha", AWAY, next="home-owner: look", said=UNKNOWN); why = ""
except Exception as e: gid, why = None, str(e)
rows = LINES()[n0:]
check("create: one line names tool create and the new item", gid is not None and len(rows) == 1 and (rows[0].get("detail") or {}).get("tool") == "create" and rows[0]["detail"]["item"] == gid, (gid, why, rows))

st = (T / "state/access"); import stat
check("the access folder exists", st.is_dir())
check("the access folder is 0700 and the file 0600", stat.S_IMODE(st.stat().st_mode) == 0o700 and all(stat.S_IMODE(p.stat().st_mode) == 0o600 for p in st.glob("*.jsonl")))
check("no line anywhere holds the words", UNKNOWN not in "".join(p.read_text() for p in st.glob("*.jsonl")))

print(f"{len(ran) - len(fails)}/{len(ran)} ok")
sys.exit(1 if fails else 0)
