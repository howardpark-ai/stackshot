"""Golden file of the write refusals and their wording — fixture data, no live store, no network, no server socket.

tests/refusal_golden.json holds two things, and this suite fails when either changes:

  sites   every place in the source that words a refusal (tests/_refusal_sites.py reads them with `ast`): file, function and literal wording. A reworded, removed or new refusal is a
          difference here, whether or not a case below reaches it. Each entry lists the cases that reach it; an empty list is a site pinned by its source wording only.
  texts   for each case (tests/_refusal_cases_*.py), the exact text the product code gives for a made-up input.

After a wording change that is meant, record the file again and read its diff:  tests/run-suite refusal_golden --write

    tests/run-suite refusal_golden        → exit 0 / 1"""
import base64, collections, difflib, gzip, json, logging, os, pathlib, re, sys, time, types

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance

GOLDEN = pathlib.Path(SCR) / "refusal_golden.json"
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
from stackshot.model import model  # noqa: E402
import _refusal_record  # noqa: E402
import _refusal_cases_model, _refusal_cases_gates  # noqa: E402,E401
_web_publish._publish = lambda: None
_web_page_debts._owing_note = lambda debtor: ""

WRITE = "--write" in sys.argv[1:]
rec = _refusal_record.Recorder(tmp, 4 * 3600.0)
env = types.SimpleNamespace(tmp=tmp, T=T, U=U, item=item, day=rec.day, case=rec.case, DESC=DESC, owner=model.item_person().name)
for module in (_refusal_cases_model, _refusal_cases_gates):
    module.run(env)

# ---------------------------------------------------------------------------------------------------------------- against the golden file
def keyed():
    """Site key (file::function::wording, `(n)` for the n-th of the same) → the cases that reach it."""
    seen = collections.Counter(); out = {}
    for i, s in enumerate(rec.sites):
        key = _refusal_record.public(s.key)
        seen[key] += 1
        out[key + (f" ({seen[key]})" if seen[key] > 1 else "")] = sorted(rec.reached.get(i, []))
    return out

now = {"sites": keyed(), "texts": dict(sorted(rec.texts.items()))}
reached = sum(1 for v in now["sites"].values() if v)
counts = f"{len(now['sites'])} refusal sites: {reached} reached by {len(now['texts'])} cases, {len(now['sites']) - reached} pinned by source wording only"
if WRITE:
    if rec.failed:
        print(f"not written: {len(rec.failed)} cases failed"); sys.exit(1)
    GOLDEN.write_text(json.dumps(now, indent=1, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"written: {counts}"); sys.exit(0)

fails = [f"case {n} failed (above)" for n in rec.failed]
if not GOLDEN.is_file():
    # TEMPORARY, leaves with the commit that adds the golden file: the first record is read from this run's log.
    blob = base64.b64encode(gzip.compress((json.dumps(now, indent=1, sort_keys=True, ensure_ascii=False) + "\n").encode(), mtime=0)).decode()
    print("----- BEGIN refusal_golden.json (gzip, base64) -----")
    print("\n".join(blob[i:i + 120] for i in range(0, len(blob), 120)))
    print("----- END refusal_golden.json -----")
    print(f"{counts}; {len(rec.failed)} cases failed: {' '.join(rec.failed)}")
    print("FAIL no golden file: tests/run-suite refusal_golden --write"); sys.exit(1)
gold = json.loads(GOLDEN.read_text(encoding="utf-8"))
for k in sorted(set(now["sites"]) - set(gold["sites"])):
    fails.append(f"a refusal with no golden entry (new or reworded): {k[:400]}")
for k in sorted(set(gold["sites"]) - set(now["sites"])):
    fails.append(f"a golden refusal is gone from the source (removed or reworded): {k[:400]}")
for k in sorted(set(gold["sites"]) & set(now["sites"])):
    if gold["sites"][k] and not now["sites"][k]:
        fails.append(f"no case reaches this refusal any more (was {', '.join(gold['sites'][k])}): {k[:300]}")
for n in sorted(set(gold["texts"]) - set(now["texts"]) - set(rec.failed)):
    fails.append(f"golden text with no case: {n}")
for n in sorted(set(now["texts"]) - set(gold["texts"])):
    fails.append(f"a case with no golden text: {n}")
for n in sorted(set(now["texts"]) & set(gold["texts"])):
    was, is_ = gold["texts"][n], now["texts"][n]
    if was != is_:
        m = difflib.SequenceMatcher(None, was, is_, autojunk=False).get_opcodes()
        at = next(i1 for tag, i1, _i2, _j1, _j2 in m if tag != "equal")
        fails.append(f"refusal text changed, case {n}, at character {at}:\n    golden: …{was[max(0, at - 60):at + 120]!r}\n    now:    …{is_[max(0, at - 60):at + 120]!r}")
for f in fails[:60]:
    print(f"FAIL {f}")
if fails:
    print(f"refusal_golden: {len(fails)} failures. A meant change is recorded with: tests/run-suite refusal_golden --write"); sys.exit(1)
print(f"refusal_golden: ok — {counts}")
