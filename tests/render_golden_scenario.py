"""Golden capture of what the two renderers draw from one made-up board — fixture data, no live store, no network, no server socket.

The clock is fixed, so every byte below is held in tests/render_golden/, one file for each capture:

  board.md, brief.txt     the two text views (web/render.py)
  get-<id>.txt            the get tool's reply for the item
  history-<id>.html       the History as web/render.py's Board draws it (the search index and the tools read it)
  home.html               the board's home page (web/ui/render.py)
  item-<id>.html          the item's page
  brief-<id>.html         the item's full view, the brief
  helpers-<lang>.html     the text and link helpers both renderers export, called directly. `ko` is a made-up second language that words the link labels: web/render.py's helpers keep
                          the English label there and web/ui/render_text.py's use the language's, which an English capture cannot show.

<style> and <script> blocks are left out of the pages: no text helper writes them, and they would change the golden files with every change to the look.

After a change that is meant, or a merge conflict in a golden file, record again and read the diff:  tests/run-suite render_golden --write

    tests/run-suite render_golden        → exit 0 / 1"""
import datetime, difflib, json, logging, os, pathlib, re, subprocess, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _env

NOW = 1_800_000_000.0      # Fri Jan 15th 2027 08:00 UTC
_real_datetime, _real_date = datetime.datetime, datetime.date


class _Like(type):
    """isinstance against the fixed-clock class holds for a plain datetime or date too."""
    def __instancecheck__(cls, obj): return isinstance(obj, cls.__mro__[1])


class _Datetime(_real_datetime, metaclass=_Like):
    @classmethod
    def now(cls, tz=None): return cls.fromtimestamp(NOW, tz)
    @classmethod
    def utcnow(cls): return cls.fromtimestamp(NOW, datetime.timezone.utc).replace(tzinfo=None)
    @classmethod
    def today(cls): return cls.fromtimestamp(NOW)


class _Date(_real_date, metaclass=_Like):
    @classmethod
    def today(cls): return cls.fromtimestamp(NOW)


# before the first `from stackshot` import, so a module that binds a class by name binds the fixed one
datetime.datetime, datetime.date, time.time = _Datetime, _Date, lambda: NOW
os.environ["TZ"] = "UTC"; time.tzset()

tmp = _scratch.mkdtemp(prefix="rendergolden-"); T = pathlib.Path(tmp)
_env.write(tmp, _instance.apply(_instance.base_toml(), owner=True), prefixes=True, rulebook=False, timezone="UTC")
for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "locale"): (T / d).mkdir(parents=True)

OWNER = "00000000-0000-4000-8000-000000000001"
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({OWNER: {"name": "home-here", "machine": "a", "seen": NOW}}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                               "session": "home-here", "status": "active", "board": [], "board_open": 0}}}))
(T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")

LINKS = ("see https://github.com/o/r/releases and https://github.com/o/r/issues/7, https://docs.google.com/document/d/x, https://claude.ai/chat/x, "
         "example.com/path. [`code`](https://example.invalid/a?b=1&c=2) `https://not.invalid` <b>raw</b>")
RICH = (f"- Goal: a thing that works\n- {LINKS}\n\nA paragraph with **bold**, *italic* and a2.\n\n- top\n  - nested\n\n1. one\n\n> quoted\n\n```\nfenced <x>\n```\n\n"
        "![an image](https://example.invalid/i.png) [bad](javascript:alert(1))")


def item(i, status="open", subject=None, desc=RICH, **meta):
    base = {"owner": OWNER, "mover": OWNER, "project": "projects/alpha", "next": "home-here: read https://github.com/o/r/releases then `run it`\n  - and https://claude.ai/chat/x"}
    base.update(meta)
    at = NOW - 3 * 86400
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": subject or f"[home] item a{i}", "description": desc, "status": status,
                                                     "updated": at, "state_updated": at, "confirmed": at, "metadata": base}))


def commit(message, at):
    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_DATE": f"{int(at)} +0000", "GIT_COMMITTER_DATE": f"{int(at)} +0000",
           **{f"GIT_{who}_{what}": value for who in ("AUTHOR", "COMMITTER") for what, value in (("NAME", "test"), ("EMAIL", "test@example.invalid"))}}
    for args in (["add", "-A"], ["commit", "-qm", message]):
        subprocess.run(["git", "-C", str(T / "store"), *args], check=True, env=env, capture_output=True)


# two versions of the store in git, so the History has a changed description and a changed ask to draw
subprocess.run(["git", "init", "-q", str(T / "store")], check=True, capture_output=True)
item(1, desc="As first written: see https://claude.ai/chat/x")
item(2, needs="decision", ask="First question? https://github.com/o/r/releases", next="home-here: ship it")
commit("first", NOW - 5 * 86400)
item(1)
item(2, needs="decision", ask="Ship it? see https://github.com/o/r/releases", next="home-here: ship it")
item(3, status="completed", outcome="done", reason="shipped, see https://claude.ai/chat/x")
item(4, hold_until="2027-03-01", desc="One sentence here. Another one with example.com/path.", next="")
commit("second", NOW - 3 * 86400)

sys.path.insert(0, STACK); logging.disable(logging.CRITICAL)
from stackshot.core import config as _cfg  # noqa: E402
from stackshot.web import server  # noqa: E402,F401  — fills every hook table, as the running server does
from stackshot.web import i18n, render as text_render  # noqa: E402
from stackshot.web.tools import get as get_tool  # noqa: E402
from stackshot.web.ui import brief as ui_brief, render as page_render, render_text as page_helpers  # noqa: E402

_cfg.CFG.setdefault("ui", {})["locale_dir"] = str(T / "locale")
(T / "locale/ko.json").write_text(json.dumps({"link.releases": "KO-REL {repo}", "link.google_doc": "KO-DOC", "link.session": "KO-SESSION"}))


def clean(text):
    return re.sub(r"\?v=[0-9a-f]{12}\b", "?v=<v>", str(text).replace(tmp, "<tmp>"))      # an asset's version is the hash of its file


def page(html):
    html = re.sub(r'(<meta name="stackshot-(?:shell|blocks)" content=")[^"]*', r"\1<v>", html)      # hashes of the page, its scripts and styles included
    return clean(re.sub(r"(?s)<(script|style)\b[^>]*>.*?</\1>", r"<\1></\1>", html))


def helpers():
    out = []
    for where, mod in (("stackshot/web/render.py", text_render), ("stackshot/web/ui/render_text.py", page_helpers)):
        for name in ("linkify", "md_block", "md_inline"):
            for text in (LINKS, RICH):
                out.append(f"==== {where} {name}\n{getattr(mod, name)(text)}")
        out.append(f"==== {where} nested_html\n{mod.nested_html([(0, LINKS), (1, 'under'), (0, 'next')])}")
        out.append(f"==== {where} m_link\n{mod.m_link(LINKS)}")
    return "\n".join(out) + "\n"


def capture():
    store = str(T / "store")
    text = text_render.Board(store)
    drawn = text.render({"brief", "full"})
    out = {"board.md": clean(drawn["full"]), "brief.txt": clean(drawn["brief"])}
    pages = page_render.Board(store)
    out["home.html"] = page(pages.html())
    for gid in ("a1", "a2", "a3", "a4"):
        out[f"get-{gid}.txt"] = clean(get_tool.stackshot_get(gid))
        events, more = text.item_log(next(r for r in text.rows if r["gid"] == gid))      # item_log, not item_events: that one drops the fold md_block draws
        out[f"history-{gid}.html"] = clean("".join(f"{e['ts']}\t{e['kind']}\t{e['html']}\n" for e in events) + f"more: {more}\n")
        out[f"item-{gid}.html"] = page(pages.item_html(gid))
        out[f"brief-{gid}.html"] = page(ui_brief.page(pages, gid, None))
    out["helpers-en.html"] = helpers()
    with i18n.use("ko"):
        out["helpers-ko.html"] = helpers()
    return out


FOLDER = pathlib.Path(SCR) / "render_golden"
got = capture()
if "--write" in sys.argv[1:]:
    FOLDER.mkdir(exist_ok=True)
    for old in FOLDER.iterdir():
        if old.name not in got: old.unlink()
    for name, body in got.items():
        (FOLDER / name).write_bytes(body.encode("utf-8"))
    print(f"wrote {len(got)} files to {FOLDER}"); sys.stdout.flush(); os._exit(0)

held = {p.name: p.read_bytes() for p in FOLDER.iterdir()} if FOLDER.is_dir() else {}
fails = sorted(n for n in {*got, *held} if n not in got or n not in held or held[n] != got[n].encode("utf-8"))
for name in fails:
    print(f"FAIL {name}" + ("" if name in got and name in held else " (no golden file)" if name in got else " (no capture)"))
    if name in got and name in held:
        print("".join(list(difflib.unified_diff(held[name].decode("utf-8", "replace").splitlines(True), got[name].splitlines(True), "golden", "now"))[:30])[:2000])
print(("ok" if not fails else "FAILED") + f": render golden, {len(got)} captures" + (f", {len(fails)} differ (after a meant change: tests/run-suite render_golden --write)" if fails else ""))
sys.stdout.flush(); os._exit(1 if fails else 0)
