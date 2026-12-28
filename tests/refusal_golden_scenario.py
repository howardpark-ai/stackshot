"""Golden files of the write refusals: what the real code answers to made-up writes — fixture data, no live store, no network, no server socket.

Each case calls the product code with one made-up input and keeps the exact answer in tests/refusal_golden/, one file for each module of cases. The suite fails when an answer changes, and when a case
has no golden answer or an answer has no case:

  rules.json   for each rule of the write guards (`check` of stackshot/model/model_guards.py), writes it refuses and writes just inside its limits that no rule refuses (tests/_refusal_cases_rules.py),
               each with the whole verdict: every problem in its order, or "accepted", and the text of the problems of the case's own rule.
  model.json   the refusals worded in stackshot/model/ (tests/_refusal_cases_model.py): the text; for one that is raised, its class too.
  gates.json   the same for the write gates of stackshot/service/gates.py and the options gate of service/wait_gates.py (tests/_refusal_cases_gates.py).

Only what a case reaches is held. A refusal no case gives, the HTTP status a route answers with and the wording of every other module are not: a list of the source's own texts was tried, went out
of date with more than one merge in five, and could only say again what the diff of the source shows.

After a change that is meant, or a merge conflict in a golden file, record again and read the diff:  tests/run-suite refusal_golden --write
To see that the rule cases fail for a change to any one condition of the write guards (by hand, some minutes):  tests/run-suite refusal_golden --mutants

    tests/run-suite refusal_golden        → exit 0 / 1"""
import itertools, json, logging, os, pathlib, re, sys, time, types

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance

tmp = _scratch.mkdtemp(prefix="refusaltest-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml(), owner=True)
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/transcripts"]', toml); assert n == 1   # never the host's transcripts
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "store/g", "fleet/a", "state/anchor-hub", "brain/projects", "transcripts/-srv-demo"): (T / d).mkdir(parents=True)

# ---- the made-up fleet and projects: a front agent, two background agents, a retired pane, and a second project
NAMES = ("home-stew", "team-back", "home-front", "home-other", "home-lost", "home-beta-front")
U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a", **({"gone": "2026-01-01T00:00:00Z"} if n == "home-lost" else {})} for n, u in U.items()}))
def _proj(session, agents, back):
    return {"title": "x", "name": "x", "org": "home", "tags": [], "type": "project", "session": session, "status": "active", "board": [], "board_open": 0, "agents": agents, "back_agents": back}
(T / "store/projects.json").write_text(json.dumps({"pages": {
    "projects/alpha": _proj("home-stew", {"home-front": "the front", "team-back": "the back", "home-other": "the other"}, {"team-back": "the back", "home-other": "the other"}),
    "projects/beta": _proj("home-beta-front", {"home-beta-front": "the front", "home-beta-bg": "listed, no pane"}, {"home-beta-bg": "listed, no pane"})}}))
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\ndisplay-name: home-stew\nagents:\n  home-front: the front\n  background:\n    team-back: the back\n    home-other: the other\n---\n\n# Alpha\n")
(T / "brain/projects/beta.md").write_text("---\ntitle: Beta\ndisplay-name: home-beta-front\nagents:\n  home-beta-front: the front\n  background:\n    home-beta-bg: listed, no pane\n---\n\n# Beta\n")
(T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")

DESC = "- Goal: a thing that works\n- It lives here\n- Done when done"

def item(i, status="open", subject=None, desc=None, **meta):
    """Write item a<i> into the made-up store and return it."""
    base = {"owner": U["home-front"], "project": "projects/alpha", "next": "home-front: do the thing"}
    base.update(meta)
    su = time.time() - 10 * 86400
    it = {"id": str(i), "subject": subject or f"item {i}", "description": DESC if desc is None else desc, "status": status,
          "updated": su, "state_updated": su, "confirmed": su, "metadata": base}
    (T / f"store/a/{i}.json").write_text(json.dumps(it))
    return it

sys.path.insert(0, STACK); logging.disable(logging.INFO)
from stackshot.web import server  # noqa: E402,F401  — fills every hook table, as the running server does
from stackshot.web import publish as _web_publish, page_debts as _web_page_debts  # noqa: E402
from stackshot.model import model, model_guards  # noqa: E402
import _refusal_record  # noqa: E402
import _refusal_cases_gates, _refusal_cases_model, _refusal_cases_rules  # noqa: E402
_web_publish._publish = lambda: None
_web_page_debts._owing_note = lambda debtor: ""

MODULES = {"rules": _refusal_cases_rules, "model": _refusal_cases_model, "gates": _refusal_cases_gates}      # golden file → its cases
FOLDER = pathlib.Path(SCR) / "refusal_golden"

def recorded(module):
    """The cases of this module, run."""
    rec = _refusal_record.Recorder(tmp, 4 * 3600.0)
    module.run(types.SimpleNamespace(tmp=tmp, T=T, U=U, item=item, new_id=rec.new_id, day=rec.day, case=rec.case, rule=rec.rule, DESC=DESC, owner=model.item_person().name))
    return rec

def golden(name):
    """The answers a golden file holds, or None for a file that is missing or does not read (a merge conflict left in it)."""
    try:
        return json.loads((FOLDER / f"{name}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


if "--mutants" in sys.argv[1:]:
    import _refusal_mutants
    sys.exit(_refusal_mutants.main(lambda: recorded(_refusal_cases_rules), golden("rules"), [a for a in sys.argv[1:] if a != "--mutants"]))

recs = {name: recorded(module) for name, module in MODULES.items()}
fails = [f"case {n} failed (above)" for rec in recs.values() for n in rec.failed]
rules = sorted({*model_guards.GUARDS, *_refusal_cases_rules.RULES})
verdicts = {rule: [v[0] == "accepted" for n, v in recs["rules"].cases.items() if n.startswith(f"{rule}: ")] for rule in rules}
fails += [f"the rule {rule} has no refused case or no accepted one" for rule, accepted in verdicts.items() if all(accepted) or not any(accepted)]
said = ", ".join(f"{len(rec.cases)} {name}" for name, rec in recs.items())
counts = f"{len(rules)} write guard rules, {sum(len(rec.cases) for rec in recs.values())} answers ({said})"

if "--write" in sys.argv[1:]:
    if fails:
        print("\n".join(f"FAIL {f}" for f in fails) + f"\nnot written: {len(fails)} failures"); sys.exit(1)
    FOLDER.mkdir(exist_ok=True)
    for name, rec in recs.items():
        (FOLDER / f"{name}.json").write_text(json.dumps(rec.cases, indent=1, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"refusal_golden: written — {counts}"); sys.exit(0)

for name, rec in recs.items():
    gold = golden(name)
    if gold is None:
        fails.append(f"no golden file that reads: tests/refusal_golden/{name}.json"); continue
    fails += [f"a golden answer with no case ({name}.json): {n}" for n in sorted(gold.keys() - rec.cases.keys() - set(rec.failed))]
    fails += [f"a case with no golden answer ({name}.json): {n}" for n in sorted(rec.cases.keys() - gold.keys())]
    for n in sorted(rec.cases.keys() & gold.keys()):
        if gold[n] != rec.cases[n]:
            lines = [f"\n    golden: {was}\n    now:    {is_}" for was, is_ in itertools.zip_longest(gold[n], rec.cases[n]) if was != is_]
            fails.append(f"the answer changed ({name}.json), case {n}{''.join(lines)}")
for f in fails[:60]:
    print(f"FAIL {f}")
if fails:
    print(f"refusal_golden: {len(fails)} failures. A meant change is recorded with: tests/run-suite refusal_golden --write"); sys.exit(1)
print(f"refusal_golden: ok — {counts}")
