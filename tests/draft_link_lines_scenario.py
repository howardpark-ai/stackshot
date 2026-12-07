"""Scenario test for the refusal of a link line in a draft (model/draft_links.py): a save whose CHANGED draft holds a URL line or a "label: link" line is refused naming `links`; a URL in a sentence,
a website line in the signature at the end, an unchanged old draft and a changed draft with no link line pass. Fixture data, no live store, no network, no server socket.

  1  the rule (pure): bare URL, markdown link, labeled link, bulleted link; prose with a URL passes; the tail of the text (a signature) passes unless the URL is in links or is a Gmail address
  2  create: a draft holding a link line is refused naming links, nothing written; a sentence, a signature website line and a real Gmail-draft email body pass
  3  update: a changed draft is judged; an unchanged old draft holding a URL keeps saving (an update that leaves the draft out, or sends it as stored); a changed one that still holds the line is refused
  4  the tool text: create and update teach the refusal in the draft parameter and the snapshot carries it

    tests/run-suite draft_link_lines       -> exit 0 / 1"""
import html, json, os, re, subprocess, sys, pathlib, time, logging
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="draft-links-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml(), keywords=True)
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
toml = _instance.set_person(toml)
toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/no-such-root", "{tmp}/transcripts"]', toml); assert n == 1
toml, n = re.subn(r"(?m)^require_marks = true", "require_marks = false", toml); assert n == 1   # this suite is about the draft text, its writes replace next wholesale; the checklist has its own suite: checklist
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "transcripts/-home-x"): (T / d).mkdir(parents=True)
NAMES = ("home-front", "team-back", "home-stew")
U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
now0 = time.time(); H = 3600.0; DAY = 86400.0
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a", "seen": now0} for n, u in U.items()}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project", "session": "home-stew", "status": "active",
                                                                                "board": [], "board_open": 0, "agents": {"home-front": "the front", "team-back": "the back"}, "back_agents": {"team-back": "the back"}}}}))
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\ndisplay-name: home-stew\nagents:\n  home-front: the front\n  background:\n    team-back: the back\n---\n\n# Alpha\n")
(T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")
DESC = "- A thing\n- It lives here\n- Done when done"
def item(i, status="open", desc=None, subject=None, **meta):
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": subject or f"[home] item {i}", "description": desc or DESC, "status": status, "updated": now0 - 3 * H, "state_updated": now0 - 3 * H,
                                                      "confirmed": now0 - 3 * H, "metadata": {"owner": U["home-front"], "project": "projects/alpha", "next": "team-back: do the thing", **meta}}))
def rd(i): return json.loads((T / (f"store/{i[0]}/{i[1:]}.json" if isinstance(i, str) else f"store/a/{i}.json")).read_text())
mt = lambda i: rd(i)["metadata"]
raw = lambda i: (T / f"store/a/{i}.json").read_text()
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
def refused(name, f, *want):
    try:
        out = f(); check(name, False, out)
    except Exception as e:
        check(name, all(w in str(e) for w in want), str(e))
def refused_nw(name, i, f, *want):
    was = raw(i); refused(name, f, *want); check(name + " (nothing written)", raw(i) == was, None)
sys.path.insert(0, STACK); logging.disable(logging.INFO)
from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route; from stackshot.model import draft as D; from stackshot.github import ghsync; from stackshot.web import home; from stackshot.model import model
from stackshot.service import answer as answer_svc
from stackshot.web.tools import get as _get_tool
from stackshot.service import update as _update_svc
from stackshot.core import config as _cfg
from stackshot.web import publish as _web_publish
from stackshot.web import page_debts as _web_page_debts
from stackshot.web.tools import create as _wt_create
from stackshot.web.tools import get as _wt_get
from stackshot.web.tools import update as _wt_update
from stackshot.service import telling
from stackshot.web.ui import render as ui_render
_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
_web_page_debts._owing_note = lambda debtor: ""
telling.tell_woken = lambda *a, **k: None
upd = lambda i, sender="home-front", **kw: _update_svc._update(f"a{i}", sender=sender, **kw)
get = lambda i: _wt_get.stackshot_get(f"a{i}")
GUARDS = _cfg.CFG.setdefault("model", {})

from stackshot.model import draft_links as DL

GMAIL = "https://mail.google.com/mail/u/0/#drafts/FMfcgzQbcGxyz"
CANVAS = "https://claude.ai/canvas/abc123"
SITE = "https://www.example.com"
LINKS = [{"label": "Gmail draft", "url": GMAIL}, {"label": "Canvas", "url": CANVAS}]
# a realistic Gmail-draft email body: paragraphs, a sign-off and a signature block whose last line is the website
EMAIL = ("Hi Ann,\n\nThanks for the call yesterday. The revised plan is attached; the budget moves from Q3 to Q4 and the hiring line stays as we agreed.\n\n"
         "Could you confirm by Friday that the new dates work for your team? If not, I will propose two alternatives.\n\nBest regards,\nHoward Park\nHead of Operations, Example Co\n+82 10 0000 0000\n" + SITE)
DESC = "- A thing\n- It lives here\n- Done when done"
mk = lambda **kw: _wt_create._create(subject="[home] filed with a draft", description=DESC, project="projects/alpha", owner="home-front", next="team-back: build it", needs=["team-back"], **kw)
gid_of = lambda out: (re.match(r"created (\w\d+)", out) or [0, ""])[1]
NAME = ("links", "Refused")

# ================================================================ 1. the rule
check("1 rule: a bare URL line, with a bullet or angle brackets, is a link line", all(DL.link_url(x) for x in ("https://x.example.com/p", "- https://x.example.com/p", "<https://x.example.com/p>", "  * https://x.example.com/p  ")), None)
check("1 rule: a markdown link alone and a short label with a URL are link lines", DL.link_url("[the plan](https://x.example.com/p)") and DL.link_url("Gmail draft: https://mail.google.com/x") and DL.link_url("Website: https://x.example.com"), None)
check("1 rule: prose with a URL is no link line", not any(DL.link_url(x) for x in ("The plan is at https://x.example.com/p and ready.", "See https://x.example.com/p", "Note: see https://x.example.com/p for the plan",
      "Please look at the long plan we wrote together last week: https://x.example.com/p", "no link here")), [DL.link_url(x) for x in ("See https://x.example.com/p", "Note: see https://x.example.com/p for the plan")])
check("1 rule: a link line above the tail is refused", DL.faults("Hi\nhttps://x.example.com/p\na\nb\nc\nd\ne\nf\ng") != [], None)
check("1 rule: a link line 6th from the end passes, the 7th from the end does not", DL.faults("a\nhttps://x.example.com\nb\nc\nd\ne\nf") == [] and DL.faults("https://x.example.com\nb\nc\nd\ne\nf\ng") != [], None)
check("1 rule: a numbered line and a bold-wrapped line are link lines, above the tail refused", all(DL.link_url(x) == "https://x.example.com/p" for x in ("1. https://x.example.com/p", "2) https://x.example.com/p", "**https://x.example.com/p**", "__https://x.example.com/p__", "- **https://x.example.com/p**"))
      and all(DL.faults(x + "\nb\nc\nd\ne\nf\ng") != [] for x in ("1. https://x.example.com/p", "1) https://x.example.com/p", "**https://x.example.com/p**", "__https://x.example.com/p__")), None)
check("1 rule: a numbered or bold line in a sentence is no link line, and a numbered tail website line passes", not any(DL.link_url(x) for x in ("1. See https://x.example.com/p", "**Plan** https://x.example.com/p and more", "**see https://x.example.com/p**"))
      and DL.faults("a\n1. https://x.example.com/p") == [], None)
check("1 rule: a tail URL matches links whatever the scheme, www, query or fragment", all(DL.faults("a\n" + u, LINKS) != [] for u in ("http://claude.ai/canvas/abc123", "https://www.claude.ai/canvas/abc123", "https://claude.ai/canvas/abc123?x=1", "https://claude.ai/canvas/abc123#top", "HTTP://WWW.CLAUDE.AI/canvas/abc123/?a=b#c"))
      and DL.faults("a\nhttps://claude.ai/canvas/other", LINKS) == [], None)
check("1 rule: a tail Gmail address is refused in http, trailing-dot and www.google.com/mail forms", all(DL.faults("a\n" + u) != [] for u in ("http://mail.google.com/mail/u/0/", "https://mail.google.com./mail/u/0/", "https://www.google.com/mail/u/0/#inbox", "http://www.google.com/mail"))
      and DL.faults("a\nhttps://www.google.com/maps") == [] and DL.faults("a\nhttps://www.google.com/mailing") == [], None)
check("1 rule: blank lines do not count toward the tail", DL.faults("a\nb\nhttps://x.example.com\n\n\nc\n\nd\n\ne\n") == [], None)
check("1 rule: a tail line whose URL is in links, or a Gmail address, is refused", DL.faults("a\nWebsite: " + CANVAS, LINKS) != [] and DL.faults("a\n" + GMAIL) != [] and DL.faults("a\n" + CANVAS) == [], None)
check("1 rule: the refusal names links and the form", all(w in DL.faults("a\nhttps://x.example.com/p\n1\n2\n3\n4\n5\n6")[0] for w in ("`links`", "Refused", "inside a sentence", "chip")), DL.faults("a\nhttps://x.example.com/p\n1\n2\n3\n4\n5\n6"))

# ================================================================ 2. create
BAD = "Hi Ann,\n\nThe plan is here:\nhttps://docs.example.com/plan\n\nThanks for reading.\nWe talk Friday.\nPlease reply soon.\nBest\nHoward\nCo"
refused("2 create: a draft with a bare URL line is refused naming links", lambda: mk(draft=BAD), *NAME, "inside a sentence")
refused("2 create: a labeled link line is refused", lambda: mk(draft=BAD.replace("https://docs.example.com/plan", "Plan: https://docs.example.com/plan")), *NAME)
refused("2 create: the Gmail draft link at the end of the box is refused", lambda: mk(draft="Hi Ann,\n\nShort note.\n\nGmail draft: " + GMAIL), *NAME)
n_before = len(list((T / "store/a").glob("*.json")))
check("2 create: the refusals write nothing", len(list((T / "store/a").glob("*.json"))) == n_before, None)
out = mk(draft="Hi Ann,\n\nThe plan is at https://docs.example.com/plan and ready.\n\nThanks")
check("2 create: a URL inside a sentence passes", rd(gid_of(out))["metadata"].get("draft", "").count("https://docs.example.com/plan") == 1, out[:200])
out = mk(draft="Hi Ann,\n\nThe plan is attached.\n\nThanks")
check("2 create: a draft with no URL passes", gid_of(out) != "", out[:200])
out = mk(draft=EMAIL, links=LINKS)
check("2 create: a real email body whose signature ends in a website line passes (the website is not in links)", rd(gid_of(out))["metadata"].get("draft") == EMAIL, out[:200])
refused("2 create: the same email with the Gmail-draft link above the signature is refused", lambda: mk(draft=EMAIL.replace("Could you confirm", GMAIL + "\n\nCould you confirm"), links=LINKS), *NAME)
refused("2 create: the same email whose last line is a URL that links already holds is refused", lambda: mk(draft=EMAIL.replace(SITE, CANVAS), links=LINKS), *NAME)

# ================================================================ 3. update
OLD = BAD
item(5, mover="team-back", needs=["team-back"], draft=OLD)
upd(5, next="team-back: another step")
check("3 update: an update that leaves the draft out saves, the old draft with its URL stays", mt(5).get("draft") == OLD and "another step" in str(mt(5).get("next")), mt(5))
upd(5, draft=OLD, next="team-back: one more")
check("3 update: sending the stored draft again is no change and saves", mt(5).get("draft") == OLD and "one more" in str(mt(5).get("next")), mt(5))
upd(5, draft=OLD + "\n", next="team-back: third")
check("3 update: the same text with a trailing blank line is no change", mt(5).get("draft") == OLD and "third" in str(mt(5).get("next")), mt(5))
refused_nw("3 update: a changed draft that still holds the line is refused naming links", 5, lambda: upd(5, draft=OLD.replace("reply soon", "reply by Friday")), *NAME)
refused_nw("3 update: a changed draft with a new link line is refused", 5, lambda: upd(5, draft="Hi\n\nShort.\nCanvas: " + CANVAS + "\n\nThanks\nA\nB\nC\nD\nE"), *NAME)
upd(5, draft="Hi Ann,\n\nThe plan is at https://docs.example.com/plan.\n\nThanks")
check("3 update: a changed draft with the URL in a sentence passes", "plan." in mt(5)["draft"], mt(5))
item(6, mover="team-back", needs=["team-back"], draft=OLD)
upd(6, draft="Hi Ann,\n\nThe plan is attached.\n\nThanks")
check("3 update: a changed draft with no URL passes", mt(6)["draft"].endswith("Thanks") and "https" not in mt(6)["draft"], mt(6))
item(7, mover="team-back", needs=["team-back"], draft="Hi\n\nOld text.", links=LINKS)
refused_nw("3 update: a changed draft whose last line is a URL in the item's stored links is refused", 7, lambda: upd(7, draft="Hi\n\nNew text.\n" + CANVAS), *NAME)
upd(7, draft=EMAIL)
check("3 update: the real email body with a signature website passes", mt(7)["draft"] == EMAIL, mt(7))
upd(7, clear_draft=True)
check("3 update: clear_draft needs no check", "draft" not in mt(7), mt(7))

# ================================================================ 4. the tool text
snap = json.loads(pathlib.Path(STACK, "tests/tool_text.snapshot.json").read_text(encoding="utf-8"))["tools"]
for tool in ("create", "update"):
    d = snap[tool]["parameters"]["draft"]["description"]
    check(f"4 text: {tool}'s draft parameter says a link line is refused and names links", "Refused" in d and "links" in d and "link line" in d, d[:200])
    check(f"4 text: {tool} says the unchanged draft and the signature pass", "unchanged" in d and "signature" in d, d[:300])

import shutil; shutil.rmtree(tmp, ignore_errors=True)
print(("ok" if not fails else "FAILED") + f": draft link lines scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)
