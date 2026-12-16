"""Scenario test for the shared-board rule on a Slack channel (stage 6 of the personal-source consent plan): no direct Slack channel link on a shared board. Fixture data in a temp
folder, no network, no server socket. The rule is the one a Gmail, Drive or Slack direct-message anchor already follows (anchors.reads_own_account: the tool refuses the add, the store skips it,
the anchor hub drops the route, the wait is never watched), reached for `slack:C...` from the day `[consent] slack_channels_from = "YYYY-MM-DD"` (the board's zone); before that day, or with the key unset,
nothing is changed and the hub's log says what the day would drop.

Covered:
  * the reader: a channel id (`slack:C...`, any case) is a Slack channel, a direct message (`D`) and a group message (`G`) are not; the day key reads unset, a bad value, a day to come and today;
  * the rule through reads_own_account: a channel is no account read with the key unset or a day to come, and is one from today; a direct message always is; a GitHub issue and a Notion page never are;
  * the anchors tool (shared board): the add of a channel link is allowed before the day and refused from it (nothing stored), a direct message is refused always, a removal is never refused; a personal
    board's owner may add one on any day; the store's own add skips it on a shared board from the day;
  * the anchor hub (`_personal_only`): before the day a shared board keeps its channel routes and one log line says how many the day would drop (said once); from the day they are dropped and said once;
    a personal board keeps them either way;
  * the wait line: an item that waits on a channel anchor is `unwatched` only from the day, and says so naming a Slack channel (not a person's account), with and without a consent record; one that
    waits on a channel and a GitHub issue is not; the catalog holds each text the same as get says it;
  * the dry run (tools/slack_channel_dryrun.py): from made-up anchors (this board and, through the boards listing, others) it lists each channel anchor once per item (item, project, board, host only: no channel id, no message id, no text), project-wide
    ones as `project-wide`, none of another shape, nothing on a personal board, and writes nothing.

    tests/run-suite consent_slack_channel  → exit 0 / 1"""
import datetime as dt, hashlib, io, json, logging, os, pathlib, re, sys
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="consent-slack-channel-"); T = pathlib.Path(tmp)
os.environ["HOME"] = str(T / "home"); (T / "home").mkdir()
OWNER = "you@example.com"
BASE = _instance.apply(_instance.base_toml())
BASE = BASE.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1)
CH, CH2, DM, GH, NO = "slack:C0123ABCD", "slack:C0BBBB2222", "slack:D0123ABCD", "github:acme/widgets#7", "notion:" + "a" * 32
URL_CH = "https://example-team.slack.com/archives/C0123ABCD/p1700000000000100"
URL_CH2 = "https://example-team.slack.com/archives/C0BBBB2222"
URL_DM = "https://example-team.slack.com/archives/D0123ABCD"
fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""), flush=True)


root = T / "main"
for d in ("store/a", "state/anchor-hub", "secrets", "touch", "repo", "brain/projects", "fleet/a"):
    (root / d).mkdir(parents=True, exist_ok=True)
t = BASE
for key, val in (("repo", root), ("store", root / "store"), ("markdown", root / "board.md"), ("brain", root / "brain"), ("state", root / "state"), ("secrets", root / "secrets"), ("project_touch", root / "touch"),
                 ("rules", root / "RULES.md"), ("timezone", "Asia/Dubai")):
    t, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', t); assert n == 1, key
t, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', t); assert n == 1
t, n = re.subn(r'(?m)^kind = "shared"[^\n]*\n', "", t, count=1); assert n == 1
(root / "stackshot.toml").write_text(t, encoding="utf-8")
page = {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project", "name_line": "home-beta", "agents": {"home-beta-main": "talks"}, "status": "active", "board": [], "board_open": 0}
(root / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": page}}))
(root / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
(root / "store/next-id").write_text("10"); (root / "store/anchors.json").write_text("{}")
(root / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"})); (root / "fleet/a/sessions.json").write_text("{}")
os.environ.update(STACKSHOT_CONFIG=str(root / "stackshot.toml"), STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=str(root / "fleet")); os.environ.pop("STACKSHOT_URL", None)
sys.path.insert(0, STACK); logging.disable(logging.CRITICAL)

from stackshot.core import config as cfg
from stackshot.anchors import anchors as anc
from stackshot.model import consent as K
from stackshot.service import watching
from stackshot.waits import watchers
from stackshot.web import i18n
from stackshot.web import server  # noqa: F401  (registers the tools)
from stackshot.web import publish as _web_publish
from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route
_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
from stackshot.anchors.anchorhub import core
from stackshot.tools import slack_channel_dryrun as dry

today = dt.datetime.now(cfg.tz()).date()
FUTURE = (today + dt.timedelta(days=30)).isoformat()


def setup(kind, day):
    b = cfg.CFG.setdefault("board", {})
    if kind is None: b.pop("kind", None)
    else: b["kind"] = kind
    c = cfg.CFG.setdefault("consent", {})
    c.pop("slack_channels_from", None)
    if day: c["slack_channels_from"] = day


stored = lambda: [e["url"] for e in json.loads((root / "store/anchors.json").read_text()).get("projects/alpha", [])]


def add(who, *urls):
    try: return "OK " + _wt_anchors._anchors("projects/alpha", add=list(urls), who=who)
    except Exception as e: return f"REFUSED {e}"      # noqa: BLE001


try:
    # ---- the reader and the rule
    check("reader: a channel id is a Slack channel, any case", anc.is_slack_channel(CH) and anc.is_slack_channel("slack:c01") and anc.anchor_id(URL_CH) == CH)
    check("reader: a direct message, a group message, other shapes and an empty id are not", not any(anc.is_slack_channel(a) for a in (DM, "slack:G01", GH, NO, "")))
    for val, want in ((None, None), ("", None), ("soon", None), ("2026-13-45", None), (FUTURE, today + dt.timedelta(days=30)), (today.isoformat(), today)):
        setup("shared", val)
        check(f"reader: slack_channels_from {val!r} reads {want}", anc.slack_channels_from() == want, anc.slack_channels_from())
    setup("shared", None)
    check("rule: with the key unset a channel is no account read", not anc.reads_own_account(CH) and not anc.channel_rule_live())
    setup("shared", FUTURE)
    check("rule: with a day to come a channel is no account read", not anc.reads_own_account(CH) and not anc.channel_rule_live())
    setup("shared", today.isoformat())
    check("rule: from today a channel is one, a direct message always, a GitHub issue and Notion never",
          anc.reads_own_account(CH) and anc.reads_own_account("slack:c01") and anc.reads_own_account(DM) and not anc.reads_own_account(GH) and not anc.reads_own_account(NO) and anc.channel_rule_live())

    # ---- the anchors tool
    setup("shared", None)
    out = add(OWNER, URL_CH)
    check("tool: before the day a channel link is added on a shared board (log-only)", out.startswith("OK") and URL_CH in stored(), (out[:200], stored()))
    setup("shared", FUTURE)
    out = add(OWNER, URL_CH2)
    check("tool: with a day to come it is still added", out.startswith("OK") and URL_CH2 in stored(), (out[:200], stored()))
    setup("shared", today.isoformat())
    out = add(OWNER, "slack:C0CCCC3333")
    check("tool: from the day a channel link is refused on a shared board, naming the rule and the key", out.startswith("REFUSED") and "Slack channel" in out and "shared board: never" in out and 'kind = "personal"' in out, out)
    check("tool: …and stored nowhere", "slack:C0CCCC3333" not in stored(), stored())
    out = add(OWNER, URL_DM)
    check("tool: a direct message is refused as before", out.startswith("REFUSED") and URL_DM not in stored(), out)
    try: _wt_anchors._anchors("projects/alpha", remove=[URL_CH], who=OWNER); gone = URL_CH not in stored()
    except Exception as e: gone = False; print("remove:", e)      # noqa: BLE001
    check("tool: a removal of a channel link already held is never refused", gone, stored())
    out = add(OWNER, "https://github.com/acme/widgets/pull/12")
    check("tool: a GitHub pull request link is added as before", out.startswith("OK"), out[:200])
    st = {"projects/alpha": []}
    anc.add(st, "projects/alpha", [URL_CH], None, "t", account_ok=True)
    check("store: the store's own add skips a channel on a shared board from the day, even for an owner", st["projects/alpha"] == [], st)
    setup("personal", today.isoformat())
    out = add(OWNER, URL_CH)
    check("tool: a personal board's owner adds a channel link from the day too", out.startswith("OK") and URL_CH in stored(), (out[:200], stored()))
    anc.add(st, "projects/alpha", [URL_CH], None, "t", account_ok=True)
    check("store: …and the store keeps it", [e["url"] for e in st["projects/alpha"]] == [URL_CH], st)

    # ---- the anchor hub
    logs: list[str] = []
    class Grab(logging.Handler):
        def emit(self, r): logs.append(r.getMessage())
    core.log.addHandler(Grab()); core.log.setLevel(logging.INFO); logging.disable(logging.NOTSET)
    routes = {CH: [], CH2: [], DM: [], GH: []}
    for day, label in ((None, "unset"), (FUTURE, "a day to come")):
        setup("shared", day); core._KIND_SAID.clear(); logs.clear()
        got = core._personal_only("shar", "shared", dict(routes))
        check(f"hub: key {label}: a shared board keeps its channel routes and loses its direct message", CH in got and CH2 in got and DM not in got and GH in got, sorted(got))
        said = [m for m in logs if "Slack channel" in m]
        check(f"hub: key {label}: one line says 2 channel routes would be dropped from the key's day", len(said) == 1 and "2 Slack channel route(s) would be dropped" in said[0] and "board shar " in said[0], logs)
        core._personal_only("shar", "shared", dict(routes)); core._personal_only("shar", "shared", dict(routes))
        check(f"hub: key {label}: the line is said once, not at every pass", len([m for m in logs if "Slack channel" in m]) == 1, logs)
    setup("shared", today.isoformat()); core._KIND_SAID.clear(); logs.clear()
    got = core._personal_only("shar", "shared", dict(routes))
    check("hub: from the day a shared board loses its channel routes and its direct message, and keeps the GitHub one", sorted(got) == [GH], sorted(got))
    check("hub: …said once in the existing drop line, with no would-drop line", len([m for m in logs if "not personal" in m and CH in m]) == 1 and not any("would be dropped" in m for m in logs), logs)
    core._personal_only("shar", "shared", dict(routes))
    check("hub: …and not again at the next pass", len([m for m in logs if "not personal" in m]) == 1, logs)
    for day in (None, today.isoformat()):
        setup("shared", day); core._KIND_SAID.clear(); logs.clear()
        check(f"hub: a personal board keeps every route (key {day})", core._personal_only("pers", "personal", dict(routes)) == routes and not logs, logs)
    logging.disable(logging.CRITICAL)

    # ---- the wait line
    def item(*anchors):
        return {"id": "7", "gid": "a7", "status": "open", "metadata": {"wait_kind": "anchor", "wait_anchor": anchors[0], "project": "projects/alpha"}}
    consent = {"source": "the channel", "condition": "a reply", "item": "a7", "member": "member-a", "state": "A", "may_cross": "none"}
    it = item(CH)
    setup("shared", None)
    check("wait: with the key unset the wait on a channel is watched", not watching.anchors_unwatched(it, {}) and not watching.anchors_unwatched_channel(it, {}))
    setup("shared", today.isoformat())
    check("wait: from the day it is never watched, and the line names a Slack channel", watching.anchors_unwatched(it, {}) and watching.anchors_unwatched_channel(it, {}))
    check("wait: a wait on a direct message is unwatched but says nothing of a channel", watching.anchors_unwatched(item(DM), {}) and not watching.anchors_unwatched_channel(item(DM), {}))
    check("wait: a wait on a GitHub issue is still watched", not watching.anchors_unwatched(item(GH), {}) and not watching.anchors_unwatched_channel(item(GH), {}))
    setup("personal", today.isoformat())
    check("wait: a personal board watches it", not watching.anchors_unwatched(it, {}))
    line = watchers.matches_line(0, 0.0, 0.0, unwatched=True, channel=True)
    check("wait: get's line names a Slack channel and that a member's personal board would have to tell the item", line == "matches: " + K.NOT_WATCHED_CHANNEL_NONE and "Slack channel directly" in line and "personal board would have to tell" in line, line)
    line = watchers.matches_line(0, 0.0, 0.0, unwatched=True, channel=True, consent=consent)
    check("wait: with a consent record it adds where the consent stands", line.startswith("matches: " + K.NOT_WATCHED_CHANNEL + "; consent: "), line)
    check("wait: an account line is the one it was", watchers.matches_line(0, 0.0, 0.0, unwatched=True) == "matches: " + K.NOT_WATCHED_NONE and "person's own account" in K.NOT_WATCHED_NONE)
    check("wait: the catalog holds each text the same as get says it", i18n.EN["wait.not_watched_channel"] == K.NOT_WATCHED_CHANNEL_NONE and i18n.EN["wait.not_watched_channel_consent"] == K.NOT_WATCHED_CHANNEL
          and "person's own account" not in K.NOT_WATCHED_CHANNEL, (i18n.EN.get("wait.not_watched_channel"), i18n.EN.get("wait.not_watched_channel_consent")))

    # ---- the dry run
    A = {"projects/alpha": [{"url": URL_CH, "items": ["a1", "a2"], "added": 1, "by": "t", "text": "SECRETWORDS"}, {"url": URL_CH2, "items": None, "added": 2, "by": "t"},
                            {"url": URL_DM, "items": ["a3"], "added": 3}, {"url": "https://github.com/acme/widgets/pull/12", "items": ["a4"], "added": 4}, {"url": "slack:C0DDDD4444", "items": ["a1"], "added": 5}],
         "projects/beta": [{"url": URL_CH, "items": ["b1"], "added": 6}]}
    rows = dry.affected(A, "main", "shared")
    want = [("a1", "projects/alpha", "main", "example-team.slack.com"), ("a1", "projects/alpha", "main", "slack"), ("a2", "projects/alpha", "main", "example-team.slack.com"),
            ("b1", "projects/beta", "main", "example-team.slack.com"), ("project-wide", "projects/alpha", "main", "example-team.slack.com")]
    check("dry run: each channel anchor once per item, project-wide ones as such, no direct message and no GitHub link", rows == sorted(want), rows)
    text = "\n".join("\t".join(r) for r in rows)
    check("dry run: no channel id, message id or text in the list", not re.search(r"C0123ABCD|C0BBBB2222|C0DDDD4444|p1700000000000100|SECRETWORDS|archives", text), text)
    check("dry run: a personal board has none, a bad store has none", dry.affected(A, "main", "personal") == [] and dry.affected(None, "main", "shared") == [] and dry.affected({"p": "x"}, "main", "shared") == [])
    before = json.dumps(A, sort_keys=True)
    dry.affected(A, "main", "shared")
    check("dry run: the records are as they were", json.dumps(A, sort_keys=True) == before)
    copy = T / "anchors-copy.json"; copy.write_text(json.dumps(A))
    h0 = hashlib.sha256(copy.read_bytes()).hexdigest(); live0 = (root / "store/anchors.json").read_bytes()
    setup("shared", None)
    out, err = io.StringIO(), io.StringIO()
    import contextlib
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = dry.main(["--anchors", str(copy)])
    check("dry run: the command lists the copy, says the rule is not live, and exits 0", rc == 0 and len(out.getvalue().splitlines()) == 5 and "not live" in err.getvalue() and "nothing written" in err.getvalue(), (rc, out.getvalue(), err.getvalue()))
    check("dry run: the copy and the board's own anchors file are untouched", hashlib.sha256(copy.read_bytes()).hexdigest() == h0 and (root / "store/anchors.json").read_bytes() == live0)
    from stackshot.core import boards as _boards
    for nm, kd in (("sh2", "shared"), ("pe2", "personal")):
        (T / nm / "store").mkdir(parents=True); (T / nm / "store/anchors.json").write_text(json.dumps({"projects/gamma": [{"url": URL_CH2, "items": ["c1"], "added": 1}]}))
    listing0 = _boards.listing
    _boards.listing = lambda: ([_boards.Board("sh2", "", T / "sh2" / "store", None, "", "shared"), _boards.Board("pe2", "", T / "pe2" / "store", None, "", "personal")], [])
    setup("shared", None)
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            rc = dry.main([])
    finally:
        _boards.listing = listing0
    check("dry run: with no file given it also reads the other boards by their own anchors file, and a personal one adds none", rc == 0 and "c1\tprojects/gamma\tsh2\texample-team.slack.com" in out.getvalue() and "pe2" not in out.getvalue(), out.getvalue())
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
        rc = dry.main(["--anchors", str(T / "missing.json")])
    check("dry run: a file that does not read exits 1", rc == 1, rc)
finally:
    pass

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
