"""Scenario test for a session's link in the fleet tool's web view: it is made of the session's permanent id, never of its display name — fixture data, no live store, no network.

Covers: [client] session_view with `{id}`: a renamed session (the old name is an alias) links by its id and is labelled with its new name; a retired session still gets its id link and its label
carries no mark; a name the registry cannot resolve (unknown, or two live sessions carry it) is linked by the name, as before; with no registry readable every link is by the name; a
template with `{name}` only is unchanged; the three places that draw a link (the board's sess_href, the Board mixin's sess_href, the terminal prompt's next line) go through it; the Android
form's prefix is read up to `{id}` too.

    tests/run-suite session_link        -> exit 0 / 1"""
import json, logging, os, pathlib, re, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="sesslink-"); T = pathlib.Path(tmp)
VIEW = "https://sala.example.org/s/{id}"
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = ""', f'session_links = "{tmp}/sala"', 1); assert f'session_links = "{tmp}/sala"' in toml
toml = toml.replace('session_view = ""', f'session_view = "{VIEW}"', 1); assert "sala.example.org" in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
for d in ("store/a", "fleet/a", "state", "secrets", "touch", "brain/projects", "sala/a"): (T / d).mkdir(parents=True)
(T / "store/next-id").write_text("100"); (T / "store/anchors.json").write_text("{}"); (T / "store/projects.json").write_text(json.dumps({"pages": {}}))
SALA = T / "sala/a/session-registry.json"
logging.disable(logging.INFO)

def uid(n): return f"00000000-0000-4000-8000-{n:012d}"
LIVE, GONE, TWIN1, TWIN2 = uid(1), uid(2), uid(3), uid(4)
def row(i, name, state="live", aliases=()):
    return {"id": i, "name": name, "aliases": list(aliases), "project": None, "project_key": None, "role": None, "lane": "max", "model": "opus", "effort": "medium", "pane": name,
            "cwd": "work", "state": state, "created": "2026-10-21T21:00:00Z", "retired_at": None if state == "live" else "2026-10-22T01:00:00Z", "transcripts": []}
ROWS = [row(LIVE, "zeta-new", aliases=["zeta-old"]), row(GONE, "gone-one", state="retired"), row(TWIN1, "twin"), row(TWIN2, "twin")]
SALA.write_text(json.dumps({"schema": 1, "machine": "a", "written": "2026-10-22T07:00:00Z", "sessions": {r["id"]: r for r in ROWS}}), encoding="utf-8")
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
now = time.time(); seen = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - 60))
(T / "fleet/a/sessions.json").write_text(json.dumps({"t-live": {"name": "zeta-new", "machine": "a", "seen": seen, "url": ""}, "t-unk": {"name": "cloud-only", "machine": "a", "seen": seen, "url": ""}}))

fails = []
def check(name, cond, got=None):
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:500]}" if got is not None else ""))

from stackshot.fleet import sessions_registry as sr
from stackshot.core import android_link as AL
from stackshot.service import terminal_prompt as tp
from stackshot.web import render as _render
from stackshot.web.ui import render_lookup as _lookup

sr.reset()
check("the fixture registry is read", sr.available())
# ---- the helper
check("a renamed session (called by its old name) links by its id, labelled with the new name", sr.session_link("zeta-old") == (f"https://sala.example.org/s/{LIVE}", "zeta-new"), sr.session_link("zeta-old"))
check("... called by its new name, the same link", sr.session_link("zeta-new") == (f"https://sala.example.org/s/{LIVE}", "zeta-new"), sr.session_link("zeta-new"))
check("... called by its id, the same link", sr.session_link(LIVE) == (f"https://sala.example.org/s/{LIVE}", "zeta-new"), sr.session_link(LIVE))
check("a retired session still links by its id, its label is its name with no mark", sr.retired("gone-one") and sr.session_link("gone-one") == (f"https://sala.example.org/s/{GONE}", "gone-one"), sr.session_link("gone-one"))
check("a name the registry does not know is linked by the name", sr.session_link("cloud-only") == ("https://sala.example.org/s/cloud-only", "cloud-only"), sr.session_link("cloud-only"))
check("a name two live sessions carry is linked by the name (no id is guessed)", sr.session_link("twin") == ("https://sala.example.org/s/twin", "twin"), sr.session_link("twin"))
check("a name with a space is url-quoted in the fallback", sr.session_link("a b")[0] == "https://sala.example.org/s/a%20b", sr.session_link("a b"))
check("a template with {name} only is as before (by the name)", sr.session_link("zeta-old", "https://v.example/#s={name}")[0] == "https://v.example/#s=zeta-old")
check("no template and an empty name give no href", sr.session_link("zeta-new", "")[0] == "" and sr.session_link("")[0] == "")
# ---- the three places
b = _render.Board(str(T / "store"))
check("Board.sess_href links a live pane by its id", b.sess_href("zeta-new") == f"https://sala.example.org/s/{LIVE}", b.sess_href("zeta-new"))
check("Board.sess_href links a live pane the registry does not know by its name", b.sess_href("cloud-only") == "https://sala.example.org/s/cloud-only", b.sess_href("cloud-only"))
check("the lookup mixin's sess_href is the same", _lookup.LookupMixin.sess_href(b, "zeta-new") == f"https://sala.example.org/s/{LIVE}", _lookup.LookupMixin.sess_href(b, "zeta-new"))
check("the page's session name is a link to the id", f'href="https://sala.example.org/s/{LIVE}"' in b.sess_html("zeta-new"), b.sess_html("zeta-new"))
nxt = tp._terminal_next("zeta-old", "which one?")
check("the terminal prompt's next line carries the id link", f"https://sala.example.org/s/{LIVE}" in nxt and "zeta-old" not in nxt.split(" open ", 1)[-1].split(" and answer")[0], nxt)
check("... a retired session's too", f"https://sala.example.org/s/{GONE}" in tp._terminal_next("gone-one", "q?"), tp._terminal_next("gone-one", "q?"))
check("... an unknown name's by the name", "https://sala.example.org/s/cloud-only" in tp._terminal_next("cloud-only", "q?"), tp._terminal_next("cloud-only", "q?"))
# ---- [fleet] operator_session as the new name, the old name or the id: one project
from stackshot.service import stall as _stall
_cfg_get, _roles = _stall._cfg.get, _stall._anc.session_roles
_stall._anc.session_roles = lambda *a, **k: {"zeta-new": {"role": "back", "project": "projects/example"}}
try:
    for who in ("zeta-new", "zeta-old", LIVE):
        _stall._cfg.get = lambda sect, key, *a, _w=who, **k: _w if (sect, key) == ("fleet", "operator_session") else _cfg_get(sect, key, *a, **k)
        got = _stall.stall_pause_log_project()
        check(f"operator_session {who}: its project", got == "projects/example", got)
finally:
    _stall._cfg.get, _stall._anc.session_roles = _cfg_get, _roles
# ---- Android
p = f'<a href="https://sala.example.org/s/{LIVE}" target="_blank" rel="noopener">x</a>'
check("the Android form reads the prefix up to {id}", AL.plain_session_links(p, VIEW) == f'<a href="https://sala.example.org/s/{LIVE}">x</a>', AL.plain_session_links(p, VIEW))
check("... and a template that starts with {id} changes nothing", AL.plain_session_links(p, "{id}") == p)
# ---- no registry readable
SALA.unlink(); sr.reset()
os.environ["STACKSHOT_CONFIG"] = f"{tmp}/stackshot.toml"
check("no registry readable: the link is by the name", sr.session_link("zeta-new") == ("https://sala.example.org/s/zeta-new", "zeta-new") and sr.session_link("zeta-old")[0].endswith("/s/zeta-old"), sr.session_link("zeta-new"))
check("... also in the terminal prompt's line", "https://sala.example.org/s/zeta-new" in tp._terminal_next("zeta-new", "q?"), tp._terminal_next("zeta-new", "q?"))

print(f"session_link: {'FAIL' if fails else 'ok'} ({len(fails)} failed)")
sys.exit(1 if fails else 0)
