"""Scenario test: an update's done, dropped and reword reach the step they name by its number, and so by its line of next and its writer, never by its words (fixture data, the tools called
in-process, no live store, no network).

A step's number is its slot in the stored list; its writer is the writer of the line of next it stands for (nextlines' next_by). Two open steps may read the same (twins: the same line written by
two sessions, or twice by one). A write that finds a step's line again by its words (the first line that reads the same) takes the other twin's line: the step named keeps a line that is not its
own, and the step not named loses its own, so it changes writer, place or state. This suite pins that each step a call does not name keeps its number, writer, words, state and place among the open
steps, and that each step it names changes only as asked, for a call that marks (done=, dropped=), rewords (a step of the sender's own, in place; a step of his, as drop plus add), and for the three
next texts the server builds for a call that sends none: a long step= split into lines, a work= status that makes a step, a reword of his step. Section 1 is the cases a review found; section 2 is
every such call on items whose open steps hold twins and triples written by three sessions. A next the caller sends is matched to the stored steps by its words (the one place that is so): only to
the sender's own open steps, never to a step this call marks or to another session's step (section 3).

    tests/run-suite step_identity      → exit 0 / 1"""
import hashlib, itertools, json, logging, os, pathlib, re, subprocess, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="stepidtest-"); T = pathlib.Path(tmp)
BOARD = "https://board.example.org"


def write_toml():
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = ""', f'session_links = "{tmp}/sala"', 1); assert f'session_links = "{tmp}/sala"' in toml   # the fixture registry below, never the host's sala store
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml = _instance.set_person(toml)
    for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'),
                     (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'), (r'(?m)^ui_open = true', 'ui_open = false'),
                     (r'(?m)^api_url = "[^"]*"', 'api_url = "http://127.0.0.1:9"')):
        toml, n = re.subn(pat, rep, toml); assert n == 1, pat
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")


write_toml()
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "secrets", "sala/a"): (T / d).mkdir(parents=True)
SPARROW = "00000000-0000-4000-8000-000000000101"      # the one session the fixture registry holds: home-sparrow (the three above are in the heartbeat only)
(T / "sala/a/session-registry.json").write_text(json.dumps({"schema": 1, "machine": "a", "written": "2026-10-22T07:00:00Z", "sessions": {SPARROW: {
    "id": SPARROW, "name": "home-sparrow", "aliases": [], "project": None, "project_key": None, "role": None, "lane": "max", "model": "opus", "effort": "medium", "pane": "home-sparrow",
    "cwd": ".", "state": "live", "created": "2026-10-21T21:00:00Z", "retired_at": None, "transcripts": []}}}), encoding="utf-8")
OWNER = "00000000-0000-4000-8000-000000000001"      # home-here, the items' keeper
AGENT = "00000000-0000-4000-8000-000000000002"      # home-agent
THIRD = "00000000-0000-4000-8000-000000000003"      # home-third
WHO = {OWNER: "H", AGENT: "A", THIRD: "T"}
NAME = {"H": "home-here", "A": "home-agent", "T": "home-third"}
SID = {v: k for k, v in WHO.items()}
now = time.time()
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({OWNER: {"name": "home-here", "machine": "a", "seen": now}, AGENT: {"name": "home-agent", "machine": "a", "seen": now},
                                                     THIRD: {"name": "home-third", "machine": "a", "seen": now}}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                "session": "home-agent", "status": "active", "board": [], "board_open": 0}}}))
(T / "store/next-id").write_text("4000"); (T / "store/anchors.json").write_text("{}")
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")
sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:1200]}" if got is not None else ""))
def rd(i): return json.loads((T / f"store/a/{i}.json").read_text())
def mt(i): return rd(i)["metadata"]

from stackshot.web import server  # noqa: F401  (wires the service's hooks)
from stackshot.model import steps as S
from stackshot.web import publish as _web_publish
from stackshot.web import page_debts as _web_page_debts
from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route, update as _wt_update
from stackshot.service import telling
_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
_web_page_debts._owing_note = lambda debtor: ""        # the page rule is not under test here
telling.tell_woken = lambda gid, owner, note, tag="wake": None
kk = lambda t: hashlib.sha1(t.strip().encode("utf-8")).hexdigest()[:10]
op = lambda t: {"text": t, "status": "open"}
dn = lambda t: {"text": t, "status": "done", "by": "home-agent", "at": now - 100}


def item(i, steps, rows, mover="home-agent"):
    """An open item whose next is `rows` ([(text, writer letter)]), whose stored checklist is `steps` and whose needs names `mover`."""
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item a{i}", "description": "- A thing, finished when it works", "status": "open",
                                                     "updated": now - 3600, "state_updated": now - 3600, "confirmed": now - 3600,
                                                     "metadata": {"owner": OWNER, "project": "projects/alpha", "needs": [mover], "steps": steps,
                                                                  "next": "\n".join(t for t, _w in rows), "next_by": [[SID[w], kk(t)] for t, w in rows]}}))


def call(i, who, **kw):
    """The update `who` (a writer letter) sends; → the refusal's text, "" when it went through."""
    try:
        _wt_update.stackshot_update(f"a{i}", sender=NAME[who], **kw)
    except Exception as e:
        return str(e) or repr(e)
    return ""


def state(i):
    """{number: (writer letter of an open step, text, status)} and the numbers of the open steps in the order of their lines, as view reads the item."""
    v = S.view(mt(i))
    return {n + 1: (WHO.get(s.get("writer"), s.get("writer")) if s["status"] == S.OPEN else None, s["text"], s["status"]) for n, s in enumerate(v)}, [n + 1 for n in S.open_order(v)]


def stored_whole(i):
    """Every line of next is a stored step (view adds none beside the stored list)."""
    return len(S.view(mt(i))) == len(mt(i).get("steps") or [])


# ---- 1. the cases a review found
AB, AF = "home-agent: step b", "home-agent: file the form"
LONG = ". ".join(["Choose one of the three models listed on the item", "Compare the sellers of that model and note the best price", "Pay for it by card", "Order the starter kit from that seller",
                  "Open the setup link that comes with the kit", "Finish the setup before the end of the month", "Tell the session how it went"]) + "."


def twins_of_two(i):
    """A writes `step b` and `file the form`; B (home-here) then writes `file the form` twice: one copy is taken for A's line, the other is B's own. Steps 1 b (A), 2 file (A), 3 file (H)."""
    item(i, [], [])
    said = call(i, "A", next=f"{AB}\n{AF}") or call(i, "H", next=f"{AF}\n{AF}")
    return said


said = twins_of_two(1)
check("1 the state: steps 1 b (A), 2 file the form (A), 3 file the form (H), in that order", not said and state(1) == ({1: ("A", AB, "open"), 2: ("A", AF, "open"), 3: ("H", AF, "open")}, [1, 2, 3]), (said, state(1)))
said = call(1, "A", done=[1, 3], step=LONG)
st1, order1 = state(1)
check("case 1: A marks 1 and 3 done beside a long step=, no next: the call goes through", not said, said)
check("case 1: …step 2 stays A's, open, with its words; 1 and 3 are done", st1.get(2) == ("A", AF, "open") and st1[1][2] == "done" and st1[3] == (None, AF, "done"), st1)
check("case 1: …every line of next is a stored step", stored_whole(1), (mt(1).get("next"), mt(1).get("steps")))
twins_of_two(2)
RW_B = "home-agent: check the box"
said = call(2, "A", reword={1: RW_B}, done=[3], step=LONG)
st2, order2 = state(2)
check("case 2: a reword of 1 and done=[3] beside a long step=: step 1 has the new words (A's), step 2 stays A's, step 3 is done",
      not said and st2.get(1) == ("A", RW_B, "open") and st2.get(2) == ("A", AF, "open") and st2.get(3) == (None, AF, "done") and order2[:2] == [1, 2], (said, st2, order2))
twins_of_two(3)
said = call(3, "A", done=[3])
st3, order3 = state(3)
check("case 3: done=[3] alone (B's copy): step 2 stays A's and open, step 3 is done", not said and st3 == {1: ("A", AB, "open"), 2: ("A", AF, "open"), 3: (None, AF, "done")} and order3 == [1, 2], (said, st3, order3))
OS, NEW1, NEW2, AM = "Oliver: sign the form", "Oliver: sign the first form", "Oliver: sign the second form", "home-agent: mail the form"
item(4, [op(AB), op(OS), op(AM), op(OS)], [(AB, "H"), (OS, "A"), (AM, "A"), (OS, "H")])     # H's lines are 1 and 4; his twin 2 stands on A's line
said = call(4, "H", reword={2: NEW1, 4: NEW2})
st4, order4 = state(4)
new4 = {st4[n][1]: n for n in st4 if n > 4}
check("case 4: a reword of both of his twin lines in one call: both old steps are dropped and both new words are steps, each where its old line stood",
      not said and st4[2][2] == "dropped" and st4[4][2] == "dropped" and set(new4) == {NEW1, NEW2} and [st4[n][1] for n in order4] == [AB, NEW1, AM, NEW2], (said, st4, order4, mt(4).get("next")))
AX, AM2 = "home-agent: run the check", "home-agent: read the log"
item(5, [op(AX), op(AM2), op(AX)], [(AX, "A"), (AM2, "A"), (AX, "A")])
said = call(5, "A", done=[3])
st5, order5 = state(5)
check("case 5: a mark alone of the second of two twins keeps the first where it stood (1 then 2)", not said and st5[3][2] == "done" and order5 == [1, 2] and mt(5)["next"].split("\n") == [AX, AM2], (said, st5, order5, mt(5).get("next")))
item(6, [op(AX), op(AM2), op(AX)], [(AX, "A"), (AM2, "A"), (AX, "A")])
RW_X = "home-agent: rerun the build"
said = call(6, "A", reword={3: RW_X})
st6, order6 = state(6)
check("case 5: a reword alone of the second of two twins changes that line, where it stands (1, 2, 3)",
      not said and st6 == {1: ("A", AX, "open"), 2: ("A", AM2, "open"), 3: ("A", RW_X, "open")} and order6 == [1, 2, 3] and mt(6)["next"].split("\n") == [AX, AM2, RW_X], (said, st6, order6, mt(6).get("next")))
item(7, [op(AX), op(AM2), op(AX)], [(AX, "H"), (AM2, "A"), (AX, "A")])
said = call(7, "A", done=[3])
st7, order7 = state(7)
check("case 5: a mark of A's copy of a line H wrote first: H's copy stays H's and first", not said and st7[1] == ("H", AX, "open") and st7[3][2] == "done" and order7 == [1, 2], (said, st7, order7))


# ---- 2. every mark, reword and server-built next on twins and triples written by three sessions
HF, OF_, TG = "home-here: check the totals", "Oliver: sign the form", "home-third: send the copy"
LAYOUTS = {        # (stored steps in slot order, the rows of next [(text, writer)]); the k-th open twin in slot order is the k-th twin row, as view lines them up
    "triple across three writers": ([op(AF), op(AF), op(OF_), op(AB), op(AF)], [(AF, "A"), (AF, "H"), (OF_, "A"), (AB, "A"), (AF, "T")]),
    "his twins and the agent's twins": ([op(OF_), op(AF), op(OF_), op(AF), op(HF)], [(OF_, "A"), (AF, "A"), (OF_, "H"), (AF, "A"), (HF, "H")]),
    "slots not in line order, a done step between": ([op(AB), dn("home-agent: an old step"), op(AF), op(OF_), op(AF), op(OF_), op(AF)],
                                                     [(AF, "H"), (OF_, "T"), (AB, "A"), (AF, "A"), (OF_, "A"), (AF, "A")]),
}
KEEP = "home-here: keep the item going"     # the first line of every layout, never named: no call leaves his step as the first line of an agent's item
LAYOUTS = {k: (st + [op(KEEP)], [(KEEP, "H")] + rows) for k, (st, rows) in LAYOUTS.items()}
HIS_RW = lambda n: f"Oliver: mail copy {n} back"
OWN_RW = lambda n, text: f"{text.split(':')[0]}: the step {n} in other words"
WORK = {"text": "send it", "state": "in progress"}     # home-third has no step of its own name on these items: its status makes one, "home-third: send it"
SERVER = {"no next built": {}, "long step": {"step": LONG}, "work makes a step": {"work": WORK}}
MOVER = {"A": "home-agent", "H": "home-agent", "T": "home-third"}      # a status is written by the item's mover (needs), so home-third moves the items it marks on


def expect(before, order, sender, done, dropped, rw, added=False):
    """What the call must leave: {number: (writer, text, status)} of the steps there before, and the open steps in line order (("old", n) or ("new", the words of his reworded step)). The new words
    of his steps stand where their old lines stood when one of them is a line of the sender's own other than its first and the server adds no line beside them (`added`: a long step's actions, a
    status's step). Otherwise (his step first among a session's lines is the gate's to allow) they go after the sender's last line that stays, in the call's order, where the sender's first line stood
    when none stays, or at the end when the sender has no line."""
    exp, seq = {}, []
    his = lambda n: before[n][1].startswith("Oliver:")
    for n, (w, t, s) in before.items():
        if n in done:
            exp[n] = (None, t, "done")
        elif n in dropped or (n in rw and his(n)):
            exp[n] = (None, t, "dropped")
        elif n in rw:
            exp[n] = (w, rw[n], "open")
        else:
            exp[n] = (w, t, s)
    own_seq = [n for n in order if before[n][0] == sender]
    in_place = not added and any(n in rw and his(n) for n in own_seq[1:]) and not (own_seq[0] in rw and his(own_seq[0]))
    if any(his(n) for n in rw) and not in_place:
        base = [n for n in order if n not in done and n not in dropped and not (n in rw and his(n))]
        stay = [n for n in base if before[n][0] == sender]
        at = base.index(stay[-1]) + 1 if stay else sum(1 for n in base if order.index(n) < order.index(own_seq[0])) if own_seq else len(base)
        seq = [("old", n) for n in base]
        seq[at:at] = [("new", rw[n]) for n in rw if his(n)]
        return exp, seq
    for n in order:
        if n in done or n in dropped:
            continue
        seq.append(("new", rw[n]) if n in rw and his(n) else ("old", n))
    return exp, seq


def judged(name, i, sender, rows_steps, done=(), dropped=(), rw=None, **kw):
    steps, rows = rows_steps
    item(i, steps, rows, MOVER[sender])
    before, order = state(i)
    rw = rw or {}
    args = dict(kw)
    if done: args["done"] = list(done)
    if dropped: args["dropped"] = list(dropped)
    if rw: args["reword"] = {str(n): t for n, t in rw.items()}
    said = call(i, sender, **args)
    if said:
        return check(name, False, ("refused", said[:400], before, order))
    after, order_after = state(i)
    exp, seq = expect(before, order, sender, set(done), set(dropped), rw, added=bool(kw))
    bad = [(n, exp[n], after.get(n)) for n in exp if after.get(n) != exp[n]]
    new = {n: after[n] for n in after if n not in before}
    bad_new = [(n, v) for n, v in new.items() if v[2] != "open" or v[0] not in (sender, "stackshot")]      # the server writes the summary line of a long step= (owner_steps.ensure)
    his_new = {t: n for n, t in ((n, v[1]) for n, v in new.items())}
    want_new = [t for (k, t) in seq if k == "new"]
    ids = [("old", n) if n in before else ("new", after[n][1]) for n in order_after]
    known = [x for x in ids if x in seq]
    check(name, not bad and not bad_new and all(t in his_new for t in want_new) and known == seq and stored_whole(i),
          {"named": (done, dropped, rw), "changed": bad, "new not the sender's open": bad_new, "order": (known, seq), "next": mt(i).get("next"), "after": after})


n_item = 100
def nxt():
    global n_item
    n_item += 1
    return n_item


for (lname, layout), sender, (sname, extra) in itertools.product(LAYOUTS.items(), ("A", "H", "T"), SERVER.items()):
    if "work" in extra and sender != "T":
        continue        # a status is the mover's (home-here's is refused), and one the agent writes for home-third hands the item over (it needs a check=): home-third, the mover, makes its own
    steps0, rows0 = layout
    item(99, steps0, rows0, MOVER[sender])
    base, base_order = state(99)
    opens = [n for n in base_order if base[n][1] != KEEP]
    his = [n for n in opens if base[n][1].startswith("Oliver:")]
    own = [n for n in opens if base[n][0] == sender and not base[n][1].startswith("Oliver:")]
    for n in opens:      # one step named
        judged(f"{lname}, {NAME[sender]}, {sname}: done=[{n}]", nxt(), sender, layout, done=[n], **extra)
        judged(f"{lname}, {NAME[sender]}, {sname}: dropped=[{n}]", nxt(), sender, layout, dropped=[n], **extra)
    for n in his + own:
        words = HIS_RW(n) if n in his else OWN_RW(n, base[n][1])
        judged(f"{lname}, {NAME[sender]}, {sname}: reword={{{n}}}", nxt(), sender, layout, rw={n: words}, **extra)
    twins = [(a, b) for a, b in itertools.combinations(opens, 2) if S.key(base[a][1]) == S.key(base[b][1])]
    for a, b in twins:      # two steps that read the same, one named one way and one another, or both
        judged(f"{lname}, {NAME[sender]}, {sname}: done=[{a}, {b}]", nxt(), sender, layout, done=[a, b], **extra)
        judged(f"{lname}, {NAME[sender]}, {sname}: done=[{b}], dropped=[{a}]", nxt(), sender, layout, done=[b], dropped=[a], **extra)
        for x, y in ((a, b), (b, a)):
            if x in his + own:
                wx = HIS_RW(x) if x in his else OWN_RW(x, base[x][1])
                judged(f"{lname}, {NAME[sender]}, {sname}: reword={{{x}}}, done=[{y}]", nxt(), sender, layout, rw={x: wx}, done=[y], **extra)
                if y in his + own:
                    wy = HIS_RW(y) if y in his else OWN_RW(y, base[y][1])
                    if x < y:
                        judged(f"{lname}, {NAME[sender]}, {sname}: reword={{{x}, {y}}}", nxt(), sender, layout, rw={x: wx, y: wy}, **extra)


# ---- 3. a next the caller sends: its lines are matched by their words to the sender's own open steps only
item(90, [op(AF), op(AM2), op(AF)], [(AF, "H"), (AM2, "A"), (AF, "A")])
said = call(90, "A", next=f"{AM2}\n{AF}", done=[3])
st90, order90 = state(90)
check("3 A marks its own copy done and sends next with the line once: H's copy stays H's and open, and no second open step reads the same",
      not said and st90[1] == ("H", AF, "open") and st90[3][2] == "done" and st90[2] == ("A", AM2, "open") and len(st90) == 3, (said, st90, order90, mt(90).get("next")))
item(91, [op(AF), op(AM2), op(AF)], [(AF, "H"), (AM2, "A"), (AF, "A")])
said = call(91, "A", next=AM2, done=[3])
st91, order91 = state(91)
check("3 A marks its own copy done and leaves it out of next: H's copy, which reads the same, stays H's and open",
      not said and st91 == {1: ("H", AF, "open"), 2: ("A", AM2, "open"), 3: (None, AF, "done")} and order91 == [1, 2], (said, st91, order91, mt(91).get("next")))
item(92, [op(AF), op(AM2)], [(AF, "H"), (AM2, "A")])
said = call(92, "A", next=f"{AM2}\n{AF}")
st92, _o = state(92)
check("3 a line of the caller's next that reads like another session's open step and is none of its own is that step, left as it is (merged, not a second step)",
      not said and st92 == {1: ("H", AF, "open"), 2: ("A", AM2, "open")}, (said, st92, mt(92).get("next")))
item(93, [op(AM2), op(AF), op(AF)], [(AM2, "A"), (AF, "A"), (AF, "H")])
said = call(93, "A", next=f"{AF}\n{AM2}")
st93, order93 = state(93)
check("3 the caller reorders its own lines: each step keeps its writer (H's copy stays H's), whatever line order results",
      not said and st93[1] == ("A", AM2, "open") and st93[2] == ("A", AF, "open") and st93[3] == ("H", AF, "open") and stored_whole(93), (said, st93, order93, mt(93).get("next")))

# ---- 4. a name that opens a step's line is stored as the session's permanent id on the two paths where the server writes step text: a reword and a next the server builds
SP_OLD, SP_NEW = "home-sparrow: ship the build", "home-sparrow: ship the signed build"
item(95, [op(SP_OLD), op(AM2)], [(SP_OLD, "A"), (AM2, "A")])
said = call(95, "A", reword={1: SP_NEW})
st95, _o = state(95)
check("4 reword={1: '<registry name>: new words'} stores the id as the opener of the step and of its line of next, and next_by is keyed by the stored line",
      not said and st95[1] == ("A", f"{SPARROW}: ship the signed build", "open") and mt(95)["next"].split("\n")[0] == f"{SPARROW}: ship the signed build"
      and [SID["A"], kk(f"{SPARROW}: ship the signed build")] in mt(95)["next_by"] and not any(kk(SP_NEW) == k for _w, k in mt(95)["next_by"]), (said, st95, mt(95).get("next"), mt(95).get("next_by")))
item(96, [op(SP_OLD), op(AM2)], [(SP_OLD, "A"), (AM2, "A")])
said = call(96, "A", done=[2], step=LONG)
st96, _o = state(96)
check("4 a next the server builds (none sent, a long step= split) from open steps whose text opens with a registry name stores the id, the step still open and A's",
      not said and mt(96)["next"].split("\n")[0] == f"{SPARROW}: ship the build" and st96[1][0] == "A" and st96[1][2] == "open" and st96[2][2] == "done", (said, st96, mt(96).get("next"), mt(96).get("next_by")))
check("4 …and the name still shows: steps.shown of the stored line reads the session's current name", S.shown(mt(96)["next"].split("\n")[0]).startswith("home-sparrow:"), S.shown(mt(96)["next"]))

print(("ok" if not fails else "FAILED") + f": step identity scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)
