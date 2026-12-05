"""Scenario test for a click path on a Your move row as the all-boards home (the phone's page at the address root) gets it: a step that holds a summary and four click-path lines stays
one numbered list, one line each (the row passes the front door's row check, web/home_rows.py, instead of being flattened to plain text), a span with a space that is no command draws no
command template ("the command below", a Copy box), and the Done help stays in its hidden tooltip, never in the row's text. Fixture data, no server.

    tests/run-suite your_move_click_path        -> exit 0 / 1"""
import datetime, json, os, re, sys, pathlib, logging
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="movepathtest-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
toml = _instance.set_person(toml)
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/anchor-hub", "state/site", "brain/projects", "secrets"): (T / d).mkdir(parents=True)
NOW = datetime.datetime(2026, 10, 27, 10, 0, tzinfo=datetime.timezone(datetime.timedelta(hours=4)))
now = NOW.timestamp()
OWNER = "00000000-0000-4000-8000-000000000001"
AGENT = "00000000-0000-4000-8000-000000000002"
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({OWNER: {"name": "home-front", "machine": "a", "seen": now}, AGENT: {"name": "team-back", "machine": "a", "seen": now}}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project", "session": "home-front",
                                                                                "status": "active", "board": [], "board_open": 0}}}))
(T / "store/next-id").write_text("900")
PATH = ["Open GitHub, org settings", "Click GitHub Apps", "Open the app, Permissions", "Tick the three read-only boxes and save"]
SUMMARY = "Open GitHub, org settings (+3 more)"


def item(i, subject, lines):
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": subject, "description": "A fixture item.", "status": "open", "updated": now - 86400, "state_updated": now - 86400,
                                                    "confirmed": now - 86400, "metadata": {"owner": OWNER, "project": "projects/alpha", "state": "your-step", "step": SUMMARY, "owner_step": f"Oliver: {SUMMARY}", "needs": ["team-back"],
                                                                                           "next": "\n".join([f"Oliver: {SUMMARY}", *[f"Oliver: {x}" for x in lines]])}}))


item(60, "[home] a click path", PATH)
item(61, "[home] a click path with a value to check", [*PATH[:3], "Check that `Repository contents` reads read-only, then save"])
item(62, "[home] a click path with a real command", [*PATH[:2], "Run `sala op reauth box-a` and say done"])

fails = []


def check(name, cond, got=None):
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:1500]}" if got is not None else ""))
    else:
        print(f"ok   {name}")


logging.disable(logging.INFO)
from stackshot.web import home_rows
try:
    drawn = home_rows._draw("")      # what the board answers the front door (the phone's home) with: its own rows as markup
    shown = home_rows.checked(drawn, "board")["lists"]["your-move"]      # and what the page that places them keeps of each (a row that fails its check is flattened to plain text)
    at = {n: next((i for i, r in enumerate(drawn["lists"]["your-move"]) if f'href="/items/a{n}"' in r), -1) for n in (60, 61, 62)}      # the page keeps the rows in the board's order
    raw = {n: drawn["lists"]["your-move"][i] if i >= 0 else "" for n, i in at.items()}
    kept = {n: shown[i] if i >= 0 else "" for n, i in at.items()}
    for n in (60, 61, 62):
        r, k = raw[n], kept[n]
        print(f"--- row {n} as the page keeps it\n{k}\n")
        check(f"row {n}: found in Your move", bool(r) and bool(k))
        check(f"row {n}: the board's own row passes the front door's check (no plain-text flattening)", k == r, k)
        check(f"row {n}: the click path is one ordered list, one item per line, in order",
              k.count("<ol") == 1 and re.findall(r"<li>(.*?)(?=</li>)", k.split('class="hask"')[0])[:2] == PATH[:2], k)
        check(f"row {n}: the summary's own words are not drawn as a step", "(+3 more)" not in k, k)
        popless = re.sub(r'<span class="xp-pop"[^>]*>.*?</span>', "", k)
        check(f"row {n}: the Done help stays in its hidden tooltip, never in the row's text", "Finishes the step" in k and "Finishes the step" not in re.sub(r"<[^>]+>", " ", popless)
              and re.search(r'<span class="xp-pop"[^>]* hidden>Finishes the step', k) is not None, k)
    check("row 60: no command template and no Copy box on a click path with no command", all(x not in kept[60] for x in ("command below", "command 1 below", "Copy")), kept[60])
    check("row 61: a span with a space that is a value to check, no command, gets no command template and no Copy box",
          all(x not in kept[61] for x in ("command below", "Copy")) and "<code>Repository contents</code>" in kept[61], kept[61])
    check("row 62: a real command still has its Copy block and its line says so", "Run the command below and say done" in kept[62] and 'class="b copy"' in kept[62]
          and "<pre><code>sala op reauth box-a</code></pre>" in kept[62], kept[62])
finally:
    import shutil
    shutil.rmtree(tmp, ignore_errors=True)
print(f"{len(fails)} failed")
sys.exit(1 if fails else 0)
