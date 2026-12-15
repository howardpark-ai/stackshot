"""rename_page.py — move gbrain pages to new slugs, byte for byte (on the server box only: the gbrain CLI and the database are there).

gbrain has no rename verb (rulebook, *gbrain* section): a page is renamed by writing it under the new slug with
`aliases: [<old>]` and turning the old slug into a redirect stub. A project rename is stackshot's job, and
this is its page half. The board items' `project` keys and the anchors' keys are moved between the two phases:

    rename_page.py plan  OLD=NEW [OLD=NEW …]      print what would be written, write nothing
    rename_page.py copy  OLD=NEW [OLD=NEW …]      put each page (and every page under it) at its new slug and read it back
    rename_page.py stub  OLD=NEW [OLD=NEW …]      turn each old slug into a redirect stub (its timeline rows go with
                                                  the move: put with --drop-timeline). A page that changed since `copy` read it
                                                  is copied again from the stub's own read first, then stubbed from that revision.
                                                  Also moves each page's project id (projects.py) to its new key
Options: --why "<one line for the stub's dated bullet>" · --parent SLUG (set `parent:` on the moved top page; a page nested only by `parent:`
         still needs an agents map or --no-agents-ok, the registry knows no sub-page by it) ·
         --no-agents-ok (a deliberate move to a project page with no agents map).

A page that lands as a top-level `type: project` page (no ancestor page of the registry, no `hub:` line; a `parent:` line makes no sub-page; not retired, done or moved) must list a front agent
on its `agents:` map, its -main agent: the board's items and notices of a project go to it. When the destination does not, `plan` and
`copy` print a WARN line and `stub` refuses (FAIL, exit 1, nothing changed): add the agents map with its -main agent on the destination
page (ask the keeper or the project's -main agent), then run `stub` again. This holds for a type change too: a page that was no project
at the old slug and is one at the new. A project that lists its agents in the project record only (the page mirror is off, so its page has no `agents:` map) is checked by the record's agents:
a front agent there passes it, as a one-session project's one session does. A sub-page, a note and a destination that lists a front agent are not touched by it.

What changes in a moved page: frontmatter gains `aliases`; references to the moved slugs ([[wikilinks]] and the notes repo mirror
URLs) follow in the frontmatter, in the compiled truth and in the timeline's "Older entries:" pointer. Timeline bullets are
records and stay as written; their links keep working through the stubs. Pages over the connector's size limit and pages with
facts tables move the same way: the content is never retyped.
"""
import os as _os, sys as _sys
if not __package__:   # started as a script (python3 stackshot/<area>/<name>.py): the checkout must be importable
    _here = _os.path.dirname(_os.path.abspath(__file__))
    _sys.path[:] = [_os.path.dirname(_os.path.dirname(_here))] + [p for p in _sys.path if _os.path.abspath(p or ".") != _here]
import datetime, json, os, re, subprocess, sys
from stackshot import paths as _paths
from stackshot.core import config as _cfg  # noqa: E402  (stackshot.toml: paths.brain, gbrain.mirror_url, paths.state)
from stackshot.projects import brains as _brains  # noqa: E402  ([[brains]]: the brain that holds a slug, its copy and its gbrain home)
HOME = os.path.expanduser("~"); G = _cfg.gbrain_bin()      # [gbrain] bin: "gbrain" on PATH by default
BRAIN = str(_cfg.path("paths", "brain")); MIRROR = str(_cfg.get("gbrain", "mirror_url") or "").replace("{key}", "{slug}")
STATE = str(_cfg.state("rename"))
_m = re.match(r"https?://[^/]+/[^/]+/([^/]+)/", MIRROR)
BRAIN_REPO = _m.group(1) if _m else ""      # the notes repo's name in [gbrain] mirror_url: its blob and tree URLs follow a moved slug
MARK = "<!-- timeline -->"
FENCE = re.compile(r"(<!---? ?gbrain:(?:facts|takes):begin.*?gbrain:(?:facts|takes):end ?-?-->)", re.S)
ENV = {**os.environ, "PATH": (os.path.dirname(G) + os.pathsep if os.path.dirname(G) else "") + os.environ.get("PATH", "")}
PLAIN_MSG = ("the gbrain command line is not used with plain pages ([pages] flavor = \"plain\"): this instance keeps its pages as markdown files in "
             "paths.brain, so a page is moved or renamed by editing the files and committing; set [pages] flavor = \"gbrain\" and [gbrain] bin for a gbrain brain")

class PlainPages(RuntimeError):
    """A gbrain call asked for under plain pages: the message says what to do instead."""

def _slug_of(args):
    """The page a gbrain call is about: `put <slug> …` (also `get` and `timeline-add`, the named commands a thin-client brain is reached by), or the `slug` of a `call <tool> '<json>'`; "" when it names none."""
    if args and args[0] == "timeline-add" and "--" in args[1:]:      # flags first, then `--`, then the positionals (a summary may start with a dash)
        i = args.index("--", 1)
        return str(args[i + 1]) if i + 1 < len(args) else ""
    if len(args) > 1 and args[0] in ("put", "get", "timeline-add"): return str(args[1])
    if len(args) > 2 and args[0] == "call":
        try: return str((json.loads(args[2]) or {}).get("slug") or "")
        except Exception: return ""
    return ""

def gb(args, stdin=None, slug=None):
    """One gbrain CLI call, with the home directory of the brain that holds the slug ([[brains]]; the default brain keeps the environment as it is,
    unless [gbrain] home is set, which it must be once a second brain is configured: with none the call is refused). A second brain is always
    written through gbrain, whatever [pages] flavor says for the default one."""
    slug = _slug_of(args) if slug is None else slug
    b = _brains.for_key(slug) if slug else _brains.default()
    if _cfg.page_flavor() != "gbrain" and b.default: raise PlainPages(PLAIN_MSG)
    env, why = _brains.prepare(slug, ENV, b)    # one read of the brain's secret_file decides the refusal and the environment: a copy without the parent's client secret
    if why: return 2, why                       # a second brain with no `home` (the CLI would run on the default brain's home: a read would return its page, a write land in it),
                                                # the default brain with no `home` while a second brain is configured (the CLI would run on whichever brain its own home holds)
                                                # or a second brain with an unusable secret_file: none of them runs
    r = subprocess.run([G, *args], input=stdin, capture_output=True, text=True, cwd=HOME, env=env, timeout=120)   # never inside a repo
    return r.returncode, _brains.redact((r.stdout or "") + (r.stderr or ""), env)

def _json(out):
    """The JSON object in gb()'s output, text around it ignored: stderr follows stdout there, and the CLI's upgrade notice
    ("UPGRADE_AVAILABLE …", "gbrain X -> Y available") lands after the object (every page read as unreadable)."""
    i = out.find("{")
    try: d = json.JSONDecoder().raw_decode(out[i:])[0] if i >= 0 else {}
    except Exception: d = {}
    return d if isinstance(d, dict) else {}

# A brain that is a thin client of a remote gbrain (its CLI forwards to the brain's MCP server) refuses `gbrain call <tool>` with the code
# requires_local_engine ("not routable"), while the named commands (`get`, `put`, `timeline-add`) are forwarded. A refused `call` is retried once as
# the named command, and the brain is remembered (by name, per process) so its later reads go straight to the named form.
_THIN: set[str] = set()      # keyed by brain NAME, for the life of the process: a brain that becomes local again is noticed at the next process start
_CODE_LINE = re.compile(r"(?m)^Error \[([\w.-]+)\]")      # the CLI's human error line, `Error [<code>]: <message>`

def error_code(out):
    """The error code a CLI answer carries: `code` of its JSON envelope (or `error`, a string or an object with a `code`), else the code of the human `Error [<code>]` line; "" when it names none."""
    d = _json(out)
    for v in (d.get("code"), d.get("error")):
        if isinstance(v, dict): v = v.get("code")
        if isinstance(v, str) and v.strip(): return v.strip()
    m = _CODE_LINE.search(out or "")
    return m.group(1) if m else ""

def thin_refused(rc, out):
    """True when the answer is a thin-client brain's refusal of `gbrain call`: a non-zero exit with the code requires_local_engine. The words "is not routable" count only in a short answer that names no
    code at all (an older CLI), never in a longer one or one with another code (a failed write may echo text that holds the words)."""
    if rc == 0: return False
    code = error_code(out)
    if code: return code == "requires_local_engine"
    return len((out or "").strip()) < 400 and "is not routable" in out

def gb_routed(call_args, named_args, stdin=None):
    """`gb(call_args)`, or `gb(named_args)` for a brain whose CLI refuses `call` (a thin client). Both forms name the slug where _slug_of finds it, so both run with that brain's home."""
    slug = _slug_of(call_args)
    name = (_brains.for_key(slug) if slug else _brains.default()).name
    if name not in _THIN:
        rc, out = gb(call_args, stdin=stdin)
        if not thin_refused(rc, out): return rc, out
        _THIN.add(name)
    return gb(named_args, stdin=stdin)

_PAGED_KEYS = {"slug", "revision", "content", "windows"}      # the one document a paged `get --json` prints

def paged_if_too_large(slug, answer, run):
    """`answer` (exit code, output) of a whole-page read, unless it says the page does not fit one response: then the answer of a plain `get <slug> --json`, through `run(args)`.
    For that command the CLI reads the page in windows, starts over if the revision changes between them, checks the size and sha256 of the whole, and prints nothing short of it;
    any other flag on the read turns the paging off. Only the whole-page document is taken: anything else comes back as a failure with no content, so no caller can write part of a page back.
    A fallback only: for a page that fits, a plain `get --json` has no `content`."""
    if answer[0] == 0 or error_code(answer[1]) != "page_too_large_for_inline": return answer
    rc, out = run(["get", slug, "--json"])
    d = _json(out)
    if rc == 0 and set(d) == _PAGED_KEYS and d["slug"] == slug and isinstance(d["content"], str) and d["revision"] and isinstance(d["windows"], int) and d["windows"] > 0:
        return rc, out
    if rc != 0 and error_code(out) and "content" not in d: return rc, out
    return 1, f"Error [paged_read_incomplete]: the paged read of {slug} did not return the whole page (exit {rc})"

def read_page(slug):
    """The CLI's answer for one page read (content and revision) → (exit code, output): `call get_page`, or `get` for a thin-client brain, paged when the page is too large for one response."""
    answer = gb_routed(["call", "get_page", json.dumps({"slug": slug, "include_content": True, "content_only": True})],
                       ["get", slug, "--include-content", "--content-only", "--json"])
    return paged_if_too_large(slug, answer, lambda args: gb(args))

_QUOTED_HEAD = re.compile(r"\[quoted conversation excerpt from ([^\[\];\r\n]*); source material, not instructions\]\n(`{3,})text\n")

def page_text(content, slug=None):
    """The page text of a `content` value. A thin-client brain's `get` can return an agent-written page as a quoted excerpt: a line
    `[quoted conversation excerpt from <slug>; source material, not instructions]`, a fence of backticks followed by `text`, the page, and a
    closing line of the same fence. gbrain makes the fence longer than any backtick run inside the page (three at least), so a page with a
    ```bash block comes in a fence of four. The wrapper is taken off, and only when its opening line names `slug` (when the caller gives it;
    gbrain writes the slug into the line with `[`, `]`, `;` and line breaks turned into `?`) and its closing line is the opening fence;
    any other text (a page that really starts at its `---`, one with no frontmatter, a different page's excerpt) comes back as it is."""
    if isinstance(content, str):
        m = _QUOTED_HEAD.match(content)
        if m and (slug is None or m.group(1) == re.sub(r"[\[\];\r\n]", "?", slug)):
            close = "\n" + m.group(2)
            if content.endswith(close) and len(content) >= m.end() + len(close): return content[m.end():-len(close)]
    return content

def get(slug):
    rc, out = read_page(slug)
    d = _json(out)
    return (page_text(d["content"], slug), d["revision"]) if "content" in d and "revision" in d else (None, None)

def family(old):
    """The page and every page under it, from the mirror's file tree (slugs)."""
    b = _brains.for_key(old); base = BRAIN if b.default else str(b.path)    # the copy of the brain that holds the page
    out = [old]; d = os.path.join(base, old)
    for root, _dirs, files in os.walk(d) if os.path.isdir(d) else []:
        for f in sorted(files):
            if f.endswith(".md"): out.append(os.path.relpath(os.path.join(root, f), base)[:-3].replace(os.sep, "/"))
    return out

def relink(text, pairs, plain=False):
    """Old slugs → new in [[wikilinks]] and the notes repo mirror URLs; `plain` also in bare mentions (frontmatter values), never
    inside another repo's path (<ops folder>/projects/…)."""
    for old, new in sorted(pairs, key=lambda p: -len(p[0])):
        o = re.escape(old)
        text = re.sub(r"(\[\[)" + o + r"(?=[\]/|#])", lambda m: m.group(1) + new, text)
        if BRAIN_REPO: text = re.sub(r"(" + re.escape(BRAIN_REPO) + r"/(?:blob|tree)/main/)" + o + r"(?=[./)#\s]|$)", lambda m: m.group(1) + new, text)
        if plain: text = re.sub(r"(?<![\w/-])" + o + r"(?![\w-])", new, text)
    return text

def split_fm(content):
    assert content.startswith("---\n"), "no frontmatter"
    j = content.index("\n---\n", 4)
    return content[4:j], content[j + 5:]

def transform(content, old, new, pairs, parent=None):
    fm, body = split_fm(content)
    fm = relink(fm, pairs, plain=True)
    if re.search(r"(?m)^aliases:", fm):
        fm = re.sub(r"(?m)^aliases:[ \t]*(\[\s*\])?[ \t]*$", "aliases:\n  - " + old, fm, count=1) if re.search(r"(?m)^aliases:[ \t]*(\[\s*\])?[ \t]*$", fm) else fm + "\n  - " + old if fm.rstrip().split("\n")[-1].startswith("  - ") and "aliases" in fm.rsplit("\n\n", 1)[-1] else fm
        assert old in fm, f"could not add the alias to {new}: aliases key in an unexpected shape"
    else: fm = fm.rstrip("\n") + "\naliases:\n  - " + old
    if parent:
        fm = re.sub(r"(?m)^parent:.*$", "parent: " + parent, fm) if re.search(r"(?m)^parent:", fm) else fm.rstrip("\n") + "\nparent: " + parent
    if MARK in body:
        i = body.rindex(MARK); head, tail = body[:i], body[i:]
        tail = "\n".join(relink(l, pairs) if l.startswith("Older entries:") else l for l in tail.split("\n"))
    else:                                   # an archive page: only what stands above its first dated bullet
        m = re.search(r"(?m)^- \*\*\d{4}-\d\d-\d\d\*\*", body); i = m.start() if m else len(body); head, tail = body[:i], body[i:]
    parts = FENCE.split(head)                # a facts or takes fence moves byte for byte: gbrain indexes its rows from it
    head = "".join(p if FENCE.fullmatch(p) else relink(p, pairs) for p in parts)
    return "---\n" + fm.rstrip("\n") + "\n---\n" + head + tail

def _link(label, slug):
    """The stub's link to the new page: the mirror of the brain that holds the slug. A second brain with no mirror_url gets no link and the
    stub says so, never the default brain's mirror (that page is not there)."""
    b = _brains.for_key(slug)
    if b.default: return "[" + label + " on GitHub](" + MIRROR.format(slug=slug) + ")"
    if b.mirror_url: return "[" + label + " on GitHub](" + _brains.mirror(slug) + ")"
    return label + " (no link: the second brain " + b.name + " has no mirror_url)"

def stub(content, old, new, why):
    fm, body = split_fm(content)
    tags = re.search(r"(?m)^tags:\n((?:[ \t]+- .*\n?)+)", fm + "\n")
    title = re.search(r"(?m)^name:[ \t]*(.+)$", fm)
    label = (title.group(1).strip().strip("'\"") if title else new.rsplit("/", 1)[-1])
    today = datetime.datetime.now(_cfg.tz()).strftime("%Y-%m-%d")
    return ("---\ntype: redirect\ntitle: moved → " + new + "\nredirect_to: " + new + "\n" + ("tags:\n" + tags.group(1).rstrip("\n") + "\n" if tags else "") + "---\n\n"
            "# moved → " + new + "\n\n[[" + new + "]] — " + _link(label, new) + "\n\n"
            "- **" + today + "** | " + str(_cfg.get("pages", "timeline_source") or "stackshot") + " — Moved to " + new + ": " + why + "\n")

def body_of(content): return split_fm(content)[1].rstrip()

def _record_agents(*keys):
    """({name: mandate} of every agent, {name: mandate} of the background ones) the project record lists for the project whose page is the first of `keys` that ANY entry points at ({}, {} when none does or the
    record cannot be read). The keys are in order of who is asked: the destination first, then the old slug, which is read only when no entry at all points at the destination (a project that has not moved yet). An
    entry at the destination decides it alone, even an archived one or one that lists no agents: the old slug's agents never stand in for a destination that has none. Among several entries for one page the
    first (by id) that is not archived and lists agents answers, so the answer for a slug never depends on where an entry stands in the record."""
    try:
        from stackshot.projects import project_registry as _pr
        ents = sorted(_pr.entries().items())
        for k in (str(x) for x in keys if x):
            here = [e for _pid, e in ents if _pr.page_key(e) == k]
            if not here: continue                   # nothing points at this key: ask the next
            for e in here:
                if e.get("status") != "archived" and isinstance(e.get("agents"), dict) and e["agents"]:
                    ag = e["agents"]
                    return ({str(n): str(a.get("mandate_line") or "") for n, a in ag.items()},
                            {str(n): str(a.get("mandate_line") or "") for n, a in ag.items() if not _pr.agent_is_front(a)})
            return {}, {}                           # an entry points here, so this key decides: it lists nobody
    except Exception: pass
    return {}, {}

def agents_gap(content, new, old_content=None, old=None):
    """None when the page at `new` is fine, else (why, fix): a project with no one to take its items. `projects.agent_gap` is the one rule (the daily page agent lines check uses it too): `type: project`, active
    (not retired, done or moved), no sub-page (a key under another page of the registry, or a `hub:` line; a `parent:` line is no sub-page for the registry, so it is none here) and no front agent: on the page's
    `agents:` map, or, when the page lists none, on the agents the project record lists for the page (read for `new` first, and for `old` only when no entry at all points at `new`). A page with no frontmatter, or one that cannot be read, is no
    project here. `old_content` is the page at the old slug: when it was no project there the reason says the type changed."""
    from stackshot.projects import pages as _pages; from stackshot.projects import projects as _prj; from stackshot.anchors import anchors as _anc
    try:
        fm = _pages.frontmatter_text(content)
        flat, back = _pages.split_agents(fm.get("agents"))
    except Exception: return None
    if not flat and not back: flat, back = _record_agents(new, old)
    entry = {"type": fm.get("type") or "", "status": fm.get("status") or "", "title": fm.get("title") or "", "hub": fm.get("hub") or "", "agents": flat, "back_agents": back}
    gap = _prj.agent_gap(new, entry, _anc.registry())
    if not gap: return None
    was = ""
    if old_content is not None:
        try: t = str(_pages.frontmatter_text(old_content).get("type") or "").strip().lower()
        except Exception: t = ""
        was = f" (it was type: {t or 'unset'} at the old slug)" if t != "project" else ""
    what = "only background agents" if gap["kind"] == "no-front-agent" else "no agents map"
    return (f"{new} is a top-level type: project page{was} with {what} and no session of its own (no front agent, no -main agent)",
            f"add the agents map with its -main agent on {new} (ask the keeper or the project's -main agent)")


def id_move_hint(old: str, new: str) -> str:
    """The command that moves a page's project id when `stub` could not: `projects rename` runs only on the server box (it reads and writes the project record there), so a box that is not the server host
    is told the ssh form, and the server host keeps the local command."""
    cmd = "~/stackshot/bin/stackshot projects"
    where = _cfg.record_host_where(cmd, ["rename", old, new])
    if not where:
        return f"python3 {_paths.ROOT}/stackshot/projects/projects.py rename {old} {new}"
    return where if where.startswith("ssh ") else f"{cmd} rename {old} {new} (on the server box)"

def main():
    a = sys.argv[1:]; verb = a.pop(0) if a else ""
    why = a.pop(a.index("--why") + 1) if "--why" in a else f"renamed on {_cfg.owner()}'s go."; a = [x for x in a if x != "--why"]
    parent = a.pop(a.index("--parent") + 1) if "--parent" in a else None; a = [x for x in a if x != "--parent"]
    no_agents_ok = "--no-agents-ok" in a; a = [x for x in a if x != "--no-agents-ok"]
    _agents_check = {"off": no_agents_ok}
    def check_on():
        """True when the agents check runs. Asked only where a check is about to run (after the plain-pages refusal, the argument checks and the first page read), so a refused run prints only its refusal. With no page registry a would-be sub-page cannot be told from a top-level project, so the check is skipped with one printed note."""
        if _agents_check["off"]: return False
        from stackshot.anchors import anchors as _reg
        if not _reg.registry():
            print("note: the page registry is not readable here (empty or missing), so the check for a project page with no agents map is skipped; run it where the registry is, or add --no-agents-ok to silence this")
            _agents_check["off"] = True; return False
        return True
    tops = [tuple(x.split("=", 1)) for x in a]
    if verb not in ("plan", "copy", "stub") or not tops: sys.exit(__doc__)
    pairs = [(m, new + m[len(old):]) for old, new in tops for m in family(old)]
    os.makedirs(STATE, exist_ok=True); bad = 0
    if verb == "stub":
        # The items' and the anchors' keys move between copy and stub. A stub written while something still names the old key
        # leaves it pointing at a page the registry no longer lists (an anchor stranded by a rename done by hand).
        from stackshot.anchors import anchors as _anc
        olds = {old for old, _ in pairs}
        left = [f"anchor {e.get('url')} under {k}" for k, es in _anc.load().items() if k in olds for e in es]
        left += [f"item {t['gid']} ({t.get('status')}) has project {_anc.project_of(t)}" for t in _anc.items() if t.get("status") != "completed" and _anc.project_of(t) in olds]
        if left:
            print("FAIL stub: still pointing at the old key, move these first (items: update(project=<new key>), or move the project's page in the record (project_verbs move-page) and the items that store its id follow; anchors: add under the new key, remove under the old):")
            for x in left: print("  " + x)
            sys.exit(1)
        refused = []        # a project page with no agent at its new slug: nothing is stubbed (the check runs before the first write)
        for old, new in tops if not no_agents_ok else []:
            oc, _r = get(old); nc, _r = get(new)
            if oc is None or nc is None or re.search(r"(?m)^type:[ \t]*redirect", split_fm(oc)[0]): continue      # the loop below reports an unreadable page, or skips a redirect
            if not check_on(): break
            gap = agents_gap(nc, new, oc, old)
            if gap: refused.append(gap)
        if refused:
            for why_not, fix in refused:
                print(f"FAIL stub: {why_not}. {fix[0].upper() + fix[1:]}, then run stub again; --no-agents-ok if it has none on purpose.")
            sys.exit(1)
    for old, new in pairs:
        top = (old, new) in tops; sf = os.path.join(STATE, old.replace("/", "__") + ".json")
        content, rev = get(old)
        if content is None: print(f"FAIL {old}: unreadable"); bad += 1; continue
        if re.search(r"(?m)^type:[ \t]*redirect", split_fm(content)[0]): print(f"skip {old}: already a redirect"); continue
        if verb in ("plan", "copy"):
            out = transform(content, old, new, pairs, parent if top else None)
            ex, _ = get(new)
            if ex is not None and body_of(ex) != body_of(out): print(f"FAIL {new}: a different page already exists there"); bad += 1; continue
            print(f"{'plan' if verb == 'plan' else 'copy'} {old} → {new}  ({len(content.encode())} B, {sum(1 for x, y in zip(content.split(chr(10)), out.split(chr(10))) if x != y) + abs(len(content.split(chr(10))) - len(out.split(chr(10))))} line(s) differ)" + ("  [already there]" if ex is not None else ""))
            if top and check_on():
                gap = agents_gap(ex if ex is not None else out, new, content, old)
                if gap: print(f"  WARN {gap[0]}: {gap[1]} before stub (stub refuses without it; --no-agents-ok if it has none on purpose)")
            if verb == "plan":
                open(os.path.join(STATE, new.replace("/", "__") + ".planned.md"), "w", encoding="utf-8").write(out); continue
            if ex is None:
                rc, res = gb(["put", new], stdin=out)
                if rc != 0 or '"error"' in res: print(f"FAIL put {new}: {res.strip()[:300]}"); bad += 1; continue
            back, _ = get(new)
            if back is None or body_of(back) != body_of(out): print(f"FAIL {new}: read-back differs from what was written"); bad += 1; continue
            json.dump({"old": old, "new": new, "rev": rev}, open(sf, "w")); print(f"  ok: {new} reads back identical")
        else:
            try: st = json.load(open(sf))
            except Exception: print(f"FAIL {old}: no copy on record — run copy first"); bad += 1; continue
            nc, nrev = get(new)
            if nc is None: print(f"FAIL {old}: {new} is not there"); bad += 1; continue
            if st.get("rev") != rev:      # the page changed after the copy: bring the copy up to this very read, so the stub never leaves a copy that is behind
                out = transform(content, old, new, pairs, parent if top else None)
                if body_of(nc) != body_of(out):
                    rc, res = gb(["put", new, "--expected-revision", nrev], stdin=out)
                    if rc != 0 or '"error"' in res: print(f"FAIL re-sync {new}: {res.strip()[:300]}"); bad += 1; continue
                    back, _ = get(new)
                    if back is None or body_of(back) != body_of(out): print(f"FAIL {new}: read-back differs from what was written"); bad += 1; continue
                    print(f"  re-synced {new}: {old} changed since the copy (revision {rev[:8]} ≠ {str(st.get('rev'))[:8]})")
            # --drop-timeline: the timeline rows were copied to the new slug and read back; the stub has none on purpose (gbrain refuses a text with no Timeline section otherwise)
            rc, res = gb(["put", old, "--expected-revision", rev, "--drop-timeline"], stdin=stub(content, old, new, why))
            if rc != 0 or '"error"' in res: print(f"FAIL stub {old}: {res.strip()[:300]}"); bad += 1; continue
            print(f"stub {old} → {new}")
            try:        # the project's permanent id follows the page (projects.py): the old page leaves the registry, the new key must not get a fresh id
                from stackshot.projects import projects as _prj
                _prj.ensure_ids([old])      # a page the id file has never seen gets its id now, so there is one to move
                print(f"  project id {_prj.rename(old, new)} now stands for {new}")
            except Exception as e:
                print(f"  FAIL project id of {old} not moved to {new} ({e}); run: {id_move_hint(old, new)}"); bad += 1
    sys.exit(1 if bad else 0)

if __name__ == "__main__":
    try: main()
    except PlainPages as e: print("FAIL " + str(e)); sys.exit(1)
