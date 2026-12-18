"""Scenario test for the plain page store next to a pages folder that gbrain manages (page_debt.PlainIO, router_live.add_timeline / _note): a checkout that holds
gbrain's ownership marker (`.gbrain-owner.json`) is never edited as a file. No live board, no gbrain, no network.

Covers, under `[pages] flavor = "plain"`: in a checkout with the marker, a timeline line (the router's note entry point and PlainIO.add_timeline), a put and a create are refused with the
reason `the pages folder is managed by gbrain; write through gbrain`, and every file of the checkout is byte for byte what it was; the router's note leaves `note_error` on the ruling line and no `noted`;
a read of the page still works. The same calls in a checkout without the marker write the page as before.

    tests/run-suite page_io_gbrain_owner        -> exit 0 / 1"""
import json, os, pathlib, re, sys
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="pageio-owner-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml())
for key, val in (("store", f"{tmp}/store"), ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("brain", f"{tmp}/brain")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_FLEET_DIR=f"{tmp}/fleet")
for d in ("store", "state", "secrets", "brain/projects"): (T / d).mkdir(parents=True)
sys.path.insert(0, STACK)
fails = []
def check(name, cond, got=None):
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

from stackshot.core import config as _cfg
from stackshot.router import page_debt, router_live
assert _cfg.page_flavor() == "plain"
BRAIN = T / "brain"; WHY = "managed by gbrain"
PAGE = "---\ntitle: Harbor\n---\n# Harbor\n\n## Timeline\n- **2026-01-02** | harbor-main \u2014 first line\n"
def snap(): return {str(p.relative_to(BRAIN)): p.read_bytes() for p in sorted(BRAIN.rglob("*")) if p.is_file()}
def fill(owned):
    for p in sorted(BRAIN.rglob("*"), reverse=True):
        p.unlink() if p.is_file() else p.rmdir()
    (BRAIN / "projects").mkdir(parents=True, exist_ok=True)
    (BRAIN / "projects/harbor.md").write_text(PAGE, encoding="utf-8")
    if owned: (BRAIN / ".gbrain-owner.json").write_text("{}", encoding="utf-8")

io = page_debt.PlainIO()
# a checkout gbrain manages: nothing is written
fill(True); before = snap()
why = router_live.add_timeline("projects/harbor", "2026-02-03", "the quay survey is done", "router notice 7, ruled passed", "stackshot-router-note-7")
check("owned: router add_timeline refused with the reason", WHY in why, why)
check("owned: PlainIO.add_timeline refused", WHY in io.add_timeline("projects/harbor", "2026-02-03", "x", "", "s", "r1"))
content, rev = io.get("projects/harbor")
check("owned: a read still works", content == PAGE and rev, content)
st, note = io.put("projects/harbor", PAGE + "- edit\n", rev)
check("owned: put refused", st == "refused" and WHY in note, (st, note))
st, note = io.create("projects/newpage", "# New\n")
check("owned: create refused", st == "refused" and WHY in note, (st, note))
check("owned: the page-debt store of this instance is the plain one", isinstance(page_debt.page_io(), page_debt.PlainIO))
base = {"note": "the quay survey is done", "ruling": "passed"}
router_live._note(base, "projects/harbor", "7")
check("owned: the ruling line keeps note_error and no noted", WHY in base.get("note_error", "") and not base.get("noted"), base)
check("owned: no file of the checkout changed, none was added", snap() == before, set(snap()) ^ set(before))

# a plain folder: the same calls write
fill(False)
check("plain: add_timeline writes", io.add_timeline("projects/harbor", "2026-02-03", "the quay survey is done", "", "s", "r1") == "")
check("plain: the line is on the page", "the quay survey is done" in (BRAIN / "projects/harbor.md").read_text())
content, rev = io.get("projects/harbor")
check("plain: put writes", io.put("projects/harbor", content + "- edit\n", rev)[0] == "ok")
check("plain: create writes", io.create("projects/newpage", "# New\n")[0] == "ok" and (BRAIN / "projects/newpage.md").exists())

print("FAIL" if fails else "ok", len(fails), "failed")
sys.exit(1 if fails else 0)
