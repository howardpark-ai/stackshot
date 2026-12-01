"""Scenario test for sala's vouch of a front agent's relay (service/said_vouch.py, core/vouches.py, gates.gate_said) — fixture data, no live store, no network, no server socket
(the server modules are imported and called in-process, on a temporary config; the transcript is a fixture file in a temporary directory, never the host's).

A front agent that relays the owner's typed words passes `said` as plain text. sala, which reads the pane's transcript, vouches over its own key's pass (`POST /client/said-vouch`) that the quote is in a
human-typed message of that agent's own transcript; the said gate then stores the entry checked, with relay=<agent>.
Covers: a vouch by sala's pass is accepted and its quote stored checked (relay, a time, a message id that is spent once stored, and it counts for a long wait); a plain connector token vouches for nothing (403, nothing kept);
a pass of another key is refused; a sender the key does not cover is refused; an agent no page lists as front, or a back agent, is refused; a quote the vouched text does not hold is not covered; an expired vouch is
not covered; another session's write is not covered by a front agent's vouch; a vouch is of one agent; the transcript path is unchanged (a readable transcript still checks a plain quote, and refuses one it does not hold).

    tests/run-suite said_vouch        → exit 0 / 1"""
import json, logging, os, pathlib, re, sys, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _form_pass
tmp = _scratch.mkdtemp(prefix="saidvouch-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml())
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"), ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"),
                 ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml = _instance.set_person(toml)
toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/transcripts"]', toml); assert n == 1      # never the host's transcripts
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "transcripts/-home-x", "secrets"): (T / d).mkdir(parents=True)
sys.path.insert(0, STACK); sys.path.insert(0, os.path.join(STACK, "tools")); logging.disable(logging.INFO)
from stackshot.anchors import anchors as _anc
from stackshot.core import vouches
from stackshot.service import gates, said_vouch, owner_words as _owner_words
from stackshot.web import server
from stackshot.web.routes import client_api

fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

try:
    # two front agents and one back agent, as the project pages list them
    _anc.session_roles = lambda *a, **k: {"front-a": {"role": "front", "project": "projects/alpha"}, "front-b": {"role": "front", "project": "projects/alpha"}, "back-c": {"role": "back", "project": "projects/alpha"}}
    SALA, SALA_M = _form_pass.issue("sala", "sala key")
    OTHER, OTHER_M = _form_pass.issue("other-tool", "another key")
    PLAIN = "machine-token-of-a-box"                        # a plain connector or machine token: not a pass
    WORDS = "OK, park it until the 20th, I will look at it then. And leave the second item as it is."
    QUOTE = "park it until the 20th"
    call = lambda machine, **kw: client_api._client_post(machine, "said-vouch", {"sender": "sala", "agent": "front-a", "text": WORDS, **kw})
    said_for = lambda who, quote=QUOTE: gates.gate_said(quote, who, who)
    def checked(got): return bool(got) and bool(got[0].get("checked"))

    # ---- who may vouch
    st, out = call(PLAIN)
    check("a plain machine token vouches for nothing: 403 and nothing kept", st == 403 and "only sala's own key" in out.get("error", "") and vouches.covering("front-a", QUOTE) is None, (st, out))
    check("…and the text a refused caller reads says where the vouch comes from", "plain connector" in out.get("error", ""), out)
    st, out = call(OTHER_M, sender="other-tool")
    check("a pass of another key vouches for nothing: 403", st == 403 and vouches.covering("front-a", QUOTE) is None, (st, out))
    st, out = call(SALA_M, sender="some-session")
    check("a sender the sala key does not cover is 403", st == 403 and vouches.covering("front-a", QUOTE) is None, (st, out))
    st, out = call(SALA_M, agent="back-c")
    check("a back agent has no relay to vouch for: 400", st == 400 and "front agent" in out.get("error", "") and vouches.covering("back-c", QUOTE) is None, (st, out))
    st, out = call(SALA_M, agent="nobody-listed")
    check("a name no page lists as front is 400", st == 400, (st, out))
    for bad in ({"text": ""}, {"text": "x" * 4001}, {"ts": time.time() + 3600}, {"ts": "yesterday"}, {"agent": ""}):
        st, out = call(SALA_M, **bad)
        check(f"a body that is not well formed ({list(bad)[0]}) is 400", st == 400, (st, out))

    # ---- before any vouch a front agent's plain quote is checked against its transcript, which is not on this box: stored unchecked
    got = said_for("front-a")
    check("with no vouch the plain quote is not stored as checked", got and not checked(got) and "relay" not in got[0], got)

    # ---- a vouch by sala's pass
    t0 = time.time() - 120
    st, out = call(SALA_M, ts=t0)
    check("a vouch by sala's pass is accepted", st == 200 and out.get("ok") and out.get("agent") == "front-a" and out.get("life_seconds") == 900, (st, out))
    got = said_for("front-a")
    check("the quote the vouched text holds is stored checked, as an Acked-by with relay=<agent>, the message's time and a spent-once message id",
          checked(got) and got[0]["tag"] == "Acked-by" and got[0]["relay"] == "front-a" and abs(got[0]["ts"] - t0) < 1e-6 and got[0]["msg"] == "vouch:" + out["id"] and got[0]["by"] == "front-a", got)
    check("a quote cut across a line break and extra spaces is the same quote (whitespace aside)", checked(said_for("front-a", "park it   until\nthe 20th")))
    check("the entry counts as the owner's words behind a long wait", _owner_words._owner_words_on({"metadata": {}}, got, 30.0) == "a checked said entry")
    check("…but not once the message is older than the cap", _owner_words._owner_words_on({"metadata": {}}, [{**got[0], "ts": time.time() - 40 * 86400}], 30.0) == "")
    check("the reply line says sala vouched, not that a transcript was read", "sala vouched" in _owner_words._said_note(got) and "transcript was" not in _owner_words._said_note(got), _owner_words._said_note(got))
    dry = gates.gate_said(QUOTE, "front-a", "", dry=True)
    check("a dry look (the pre-read before the item lock) gives the same entry and spends nothing", checked(dry) and checked(said_for("front-a")), dry)

    # ---- what a vouch does not cover
    got = said_for("front-a", "park it until the 21st")
    check("a quote the vouched text does not hold is not covered", not checked(got) and "relay" not in (got or [{}])[0], got)
    got = said_for("front-b")
    check("another front agent's write is not covered by front-a's vouch", not checked(got), got)
    got = said_for("back-c")
    check("a back agent's write is not covered", not checked(got), got)
    got = said_for("a-session-no-page-lists")
    check("a session no page lists is not covered", not checked(got), got)
    got = gates.gate_said([{"tag": "Acked-by", "quote": QUOTE, "msg": "00000000-0000-4000-8000-000000000001"}], "front-a", "front-a")
    check("the structured form still goes to the transcript, whatever a vouch holds", not checked(got), got)

    # ---- an expired vouch
    row = vouches._ROWS[-1]; row["at"] -= vouches.LIFE + 1
    check("a vouch past its life covers nothing", vouches.covering("front-a", QUOTE) is None and not checked(said_for("front-a")), vouches._ROWS)
    check("…and the expired one is dropped from memory", not any(r["at"] < time.time() - vouches.LIFE for r in vouches._ROWS))
    st, out = call(SALA_M)
    check("a fresh vouch covers again", st == 200 and checked(said_for("front-a")), (st, out))
    for i in range(vouches.MAX + 20): vouches.put("front-a", f"filler {i}", time.time())
    check("at most MAX live vouches are held", len(vouches._ROWS) <= vouches.MAX, len(vouches._ROWS))

    # ---- the transcript path is unchanged
    SESS = "00000000-0000-4000-8000-000000000001"
    row_ = {"type": "user", "uuid": "00000000-0000-4000-8000-000000000011", "parentUuid": None, "origin": {"kind": "human"}, "message": {"role": "user", "content": "please park the second item until the 25th"}, "timestamp": "2026-11-01T01:01:00Z"}
    (T / "transcripts/-home-x" / f"{SESS}.jsonl").write_text(json.dumps(row_) + "\n", encoding="utf-8")
    vouches.reset()
    got = gates.gate_said("park the second item until the 25th", SESS, "x")
    check("a plain quote in a readable transcript is checked against it, as before (no relay, a real message id)", checked(got) and "relay" not in got[0] and got[0]["msg"] == row_["uuid"], got)
    try:
        gates.gate_said("park it until the 26th", SESS, "x"); why = ""
    except Exception as e: why = str(e)
    check("a quote a readable transcript does not hold is refused, as before", "Refused" in why and "holds that text" in why, why)
    vouches.put("front-a", "park it until the 26th", time.time())
    try:
        gates.gate_said("park it until the 26th", SESS, "x"); why = ""
    except Exception as e: why = str(e)
    check("a vouch of an agent does not change the check of a session that is not that agent", "Refused" in why, why)
finally:
    vouches.reset()
    pass          # _scratch removes the temp folder when the process ends

print(("ok" if not fails else "FAILED") + f": said_vouch scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)
