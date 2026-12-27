"""move_pages.py — move a project's pages from one gbrain brain to another, same slugs, byte for byte (on the brain host, or where the CLI reaches the brain: a local-engine brain by its database settings, a thin client by its client secret).

A page is never retyped: each is read from the source brain and put into the target brain as it stands, its timeline and metadata with it. The
source keeps every page until a pointer replaces it, and nothing is ever deleted on the source. The default is a dry run: nothing is written
anywhere (no brain, no manifest, no ledger) until `--apply`.

    move_pages.py --from-home DIR --to-home DIR [--from-env FILE] [--to-env FILE] --phase plan|copy|verify|stub --prefix SLUG [--apply] [options]
    move_pages.py ... --phase stub --to-mirror URL --restub [--apply]   rewrite the link of a pointer page this tool already stubbed
    move_pages.py ... --undo-copy [--apply]     delete from the TARGET the pages the ledger lists (never the source)

Phases (run in this order, each one repeatable):
    plan    list the pages, their sizes, timeline-row and facts-row counts, the links that point outside the moved set and the mirror-URL count; writes nothing
    copy    put each page into the target and read it back (batches of 25, a read-back after each). A page the target already holds with the same content is
            skipped; a page whose source changed since the manifest is put again; a page that stands in the target and is not ours is refused. A source page that is already a pointer page (type: redirect) and was not stubbed by this tool is skipped by copy, verify and stub. Re-run after a
            failure: the finished pages are skipped.
    verify  source against target: pages, bytes, timeline rows and facts rows in total, and the body of each page byte for byte (frontmatter and trailing newlines left out: the brain stamps its own keys and trims trailing blank lines). A page that matches is
            marked verified in the manifest (with --apply).
    stub    only a page whose copy verified and whose source revision still equals the manifest's: the source page becomes a short pointer to the new
            brain. Its timeline section (marker, heading and every dated row) is kept as it stands and the "Moved to" row follows the last one, because the brain
            refuses a put that would drop timeline rows. A page that changed since the copy is refused and reported (copy it again, verify again).
            The brain refuses a put that shrinks a page over 256 KB to under half (page_shrink_refused); the stub then retries once with --allow-shrink (the revision guard stays) and says so, because the page is a verified copy.
            --restub (only with --phase stub and --to-mirror): a page the manifest marks `stubbed` is not skipped but gets its pointer's link rewritten to --to-mirror (the label is the target page's
            name or title); nothing else in the pointer changes, its timeline rows included. A page that is not stubbed is left alone. The live pointer is read first: one that already carries the
            link is not put again. The manifest entry records `restubbed` (the URL), so a second run skips the page. A dry run (the default) writes nothing.

Which pages: the slugs of the SOURCE brain's own list that are `--prefix` (required: the project's top page) or stand under it, compared with the
project record's page keys (pages the record lacks and record keys with no page are reported). `--keep SLUG` (repeatable) leaves a page out;
`--only SLUG` (repeatable) and `--limit N` narrow a run to part of the set (the moved set for the link report stays the whole set); with --restub, N counts the pages put or marked, not the pages listed.

Links: slugs stay the same, so a [[wikilink]] between moved pages stays valid. A [[link]] or a notes-repo mirror URL that points at a page
outside the moved set is only listed, never changed; mirror URLs inside a moved page stay as written (they are history).

--from-env / --to-env name env files with the database settings of each brain (read into the CLI's environment, never printed).

A brain that is a THIN CLIENT of a remote gbrain (the main brain on a client box: its CLI refuses `gbrain call <tool>` with `requires_local_engine` and forwards only the named commands) can be the SOURCE.
The side is recognised by that refusal and its later calls go straight to the named commands: `list --slug-prefix P --sort slug --limit 100 --offset N --json` (the page list, with each page's source_id),
`get SLUG --include-content --content-only --json` (the page; `get SLUG --json` for one too large for one response, which the CLI then pages),`timeline SLUG --limit N --json` (the timeline rows) and `put SLUG [--expected-revision REV]` (the stub). The client secret comes from the
`secret_file` of the configured brain ([gbrain] or [[brains]]) whose `home` is the side's `--from-home` / `--to-home`, read at each call through brains.prepare as rename_page does, and never printed; a thin
side with no readable secret is refused. A thin client's timeline answer can be cut at 100 rows: a page that reaches it is compared by its text only (verify says so). If a list names no source_id for a page,
the multi-source guard cannot check that page: a dry run says so, and `--apply` is refused unless `--assume-default-source` takes those pages as the default source's. `--undo-copy` deletes through
`call delete_page`, which a thin client refuses: use it on a local-engine target.
--manifest FILE (default <state>/move-pages/manifest.json) keeps what was copied and verified; the ledger of every put is beside it
(<manifest>.ledger.jsonl). --mirror-dir DIR also writes each page, once it reads back from the target, to DIR/<slug>.md (a dry run lists the files; a rerun writes the same bytes;
verify compares the files with the target). --to-mirror URL (with {slug}) and --to-name NAME are what the stub says about the new place.
"""
import os as _os, sys as _sys
if not __package__:   # started as a script (python3 stackshot/<area>/<name>.py): the checkout must be importable
    _here = _os.path.dirname(_os.path.abspath(__file__))
    _sys.path[:] = [_os.path.dirname(_os.path.dirname(_here))] + [p for p in _sys.path if _os.path.abspath(p or ".") != _here]
import argparse, datetime, hashlib, json, os, re, sys, time
from collections import namedtuple
from pathlib import Path
from stackshot.core import atomic as _atomic
from stackshot.core import config as _cfg
from stackshot.core import proc as _proc
from stackshot.projects import rename_page as _rp      # the page read, the thin-client rule and the page splitter are rename_page's: one reader for every move
from stackshot.projects import brains as _brains       # the client secret of a thin-client brain: read from its secret_file, never printed

BATCH = 25
MARK = _rp.MARK; FENCE = _rp.FENCE
MIRROR = _rp.MIRROR                                     # [gbrain] mirror_url with {slug}: the notes repo's page links, read for the link report
Side = namedtuple("Side", "name home env_file")
Page = namedtuple("Page", "content rev")

class Unreadable(RuntimeError):
    """A read that failed for a reason other than "no such page": the caller never takes it for an absent page (a put over a page that is there)."""

# ---- the CLI, one side at a time

def load_env(path):
    """KEY=VALUE lines of an env file ({} for none): `export ` and one pair of quotes are taken off, comments and blank lines skipped. The values are never printed."""
    out = {}
    if not path: return out
    for line in open(os.path.expanduser(path), encoding="utf-8"):
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line: continue
        k, v = line.split("=", 1); k = k.strip(); v = v.strip()
        if k.startswith("export "): k = k[7:].strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"": v = v[1:-1]
        if k: out[k] = v
    return out

def brain_of(side):
    """The configured brain ([gbrain] home, [[brains]]) whose gbrain home is the side's `--*-home`, or None: it is where a thin client's secret_file is named."""
    if not side.home: return None
    want = os.path.abspath(os.path.expanduser(side.home))
    for b in _brains.all_brains():
        if b.home and os.path.abspath(os.path.expanduser(b.home)) == want: return b
    return None

def side_env(side):
    """(the CLI environment of the side, the env-file values, a refusal or ""). A side whose home is a configured brain with a secret_file gets that brain's client secret from the
    file (through brains.prepare, as rename_page does; the parent's own secret never passes); a refusal (an unusable secret_file) comes back as text and the call does not run."""
    extra = load_env(side.env_file); b = brain_of(side); why = ""
    if b is not None and b.secret_file: env, why = _brains.prepare("", _rp.ENV, b)
    else: env = {k: v for k, v in _rp.ENV.items() if k != _brains.SECRET_ENV}       # no secret_file: the parent's client secret does not pass either
    env.update(extra)
    if side.home: env["GBRAIN_HOME"] = os.path.expanduser(side.home)
    return env, extra, why

def gb(side, args, stdin=None):
    """One gbrain CLI call against `side`'s brain: GBRAIN_HOME of the side, the settings of its env file and the client secret of its brain's secret_file (see side_env).
    Returns (exit code, output) with every secret and env-file value blanked out of the output."""
    env, extra, why = side_env(side)
    if why: return 2, why
    r = _proc.run([_rp.G, *args], input=stdin, text=True, cwd=os.path.expanduser("~"), env=env, timeout=120)
    out = _brains.redact((r.stdout or "") + (r.stderr or ""), env)
    for v in extra.values():
        if len(v) >= 4: out = out.replace(v, "***")
    return r.returncode, out

THIN = set()        # side names whose CLI refused `call` (a thin client of a remote brain): their later calls go straight to the named commands, for the life of the process

def thin_problem(side):
    """"" when a thin-client side has a client secret to send, else why not (the text names no value)."""
    env, _extra, why = side_env(side)
    if why: return why
    if not env.get(_brains.SECRET_ENV): return (f"the {side.name} brain is a thin client (its CLI refuses `call`) and no client secret is readable for it: its home is not the home of a configured brain "
                                                 "with a secret_file ([gbrain] or [[brains]]), and its env file sets none")
    return ""

def _call(side, tool, params, named=None):
    """`gbrain call <tool> <json>`; for a thin-client brain (the CLI refuses `call`) the named form, when there is one. A thin side with no readable client secret is refused, not retried."""
    if named is not None and side.name in THIN: return gb(side, named)
    rc, out = gb(side, ["call", tool, json.dumps(params)])
    if _rp.thin_refused(rc, out):
        why = thin_problem(side)
        if why: return 2, "refused: " + why
        if named is not None: THIN.add(side.name); rc, out = gb(side, named)
    return rc, out

def read(side, slug):
    """The page as Page(content, revision), or None when the brain has no such page. Any other failure raises Unreadable."""
    answer = _call(side, "get_page", {"slug": slug, "include_content": True, "content_only": True}, ["get", slug, "--include-content", "--content-only", "--json"])
    rc, out = _rp.paged_if_too_large(slug, answer, lambda args: gb(side, args))
    d = _rp._json(out)
    if "content" in d and "revision" in d: return Page(_rp.page_text(d["content"], slug), str(d["revision"]))
    code = _rp.error_code(out)
    if code == "page_not_found": return None          # only this exact code is "no such page": "host not found", "command not found" and the like are failures
    raise Unreadable(f"{side.name}: {slug} unreadable ({(code or out.strip().replace(chr(10), ' '))[:160]})")

def json_array(out):
    """The JSON array in a CLI answer (`list_pages` and `get_timeline` answer with a bare array), text around it ignored; None when there is none."""
    i = out.find("[")
    try: d = json.JSONDecoder().raw_decode(out[i:])[0] if i >= 0 else None
    except Exception: return None
    return d if isinstance(d, list) else None

UNKNOWN = "?"      # the source id of a listed page whose row names none

def list_slugs(side, prefix):
    """({slug: sorted source ids}) of every page of the brain at or under `prefix`: `list_pages` answers with a bare array of {slug, source_id, ...}, sorted by slug and paged with limit and offset
    (at most 100 rows a call). A thin-client brain answers the named `list --slug-prefix P --sort slug --limit N --offset N --json` with the same array. A row with no source_id counts as UNKNOWN ("?").
    A short page ends the list; a page that adds nothing new also ends it, so a server that ignores the offset cannot loop."""
    seen, offset, step = {}, 0, 100
    while True:
        rc, out = _call(side, "list_pages", {"limit": step, "offset": offset, "sort": "slug", "slug_prefix": prefix},
                        ["list", "--slug-prefix", prefix, "--sort", "slug", "--limit", str(step), "--offset", str(offset), "--json"])
        rows = json_array(out)
        if rc != 0 or rows is None: raise Unreadable(f"{side.name}: the page list is unreadable ({out.strip()[:160]})")
        grew = False
        for r in rows:
            s = str(r.get("slug") if isinstance(r, dict) else r or ""); src = (str(r.get("source_id") or "") if isinstance(r, dict) else "") or UNKNOWN
            if s and src not in seen.setdefault(s, set()): seen[s].add(src); grew = True
        if len(rows) < step or not grew: break
        offset += len(rows)
    return {s: sorted(v) for s, v in sorted(seen.items()) if in_set(s, prefix)}

def in_set(slug, prefix): return slug == prefix or slug.startswith(prefix.rstrip("/") + "/")

def server_timeline(side, slug):
    """The timeline row count the brain itself holds for a page (`get_timeline`: a bare array, `[]` for a page it does not have), or None when the answer has no array."""
    try:
        rc, out = _call(side, "get_timeline", {"slug": slug, "limit": 100000}, ["timeline", slug, "--limit", "100000", "--json"])
        rows = json_array(out) if rc == 0 else None
        if rows is not None and side.name in THIN and len(rows) >= 100: return None      # a thin client's answer may be cut at the remote's limit of 100: no count is better than a short one
        return len(rows) if rows is not None else None
    except Exception: return None

# ---- the board's page files (--mirror-dir)

def mirror_path(root, slug):
    """<root>/<slug>.md; a slug that could leave the folder is refused."""
    if slug.startswith("/") or ".." in slug.split("/"): raise ValueError(f"unsafe slug {slug!r}")
    return os.path.join(os.path.expanduser(root), *slug.split("/")) + ".md"

def mirror_write(run, slug, content):
    """Write the target's page text to the mirror folder (the same bytes again on a rerun: a file that already holds them is left alone). Dry run: names the file."""
    if not run.a.mirror_dir: return
    path = mirror_path(run.a.mirror_dir, slug); data = content.encode("utf-8")
    try: same = open(path, "rb").read() == data
    except FileNotFoundError: same = False
    if not run.apply: run.say(f"dry run: would write {path}" + (" (already identical)" if same else "")); return
    if same: return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    _atomic.write_text(Path(path), data, tmp=Path(path + ".tmp")); run.say(f"  file {path}")

def mirror_check(run, slug, content):
    """The file against the target's page text: a failure line when it is missing or differs."""
    if not run.a.mirror_dir: return True
    path = mirror_path(run.a.mirror_dir, slug)
    try: ok = open(path, "rb").read() == content.encode("utf-8")
    except FileNotFoundError: run.fail(f"{slug}: no file {path}"); return False
    if not ok: run.fail(f"{slug}: the file {path} differs from the target's page")
    return ok

# ---- what a page holds

def sha(text): return hashlib.sha256(text.encode("utf-8")).hexdigest()

def body_bytes(content):
    """The page body the copy, the skip check, verify and stub compare: frontmatter left out (the brain stamps its own keys there) and trailing newlines stripped (the brain trims trailing blank lines on every put)."""
    try: return _rp.split_fm(content)[1].encode("utf-8").rstrip(b"\n")
    except Exception: return content.encode("utf-8").rstrip(b"\n")        # no frontmatter: the whole text is the body

def is_redirect(content):
    try: return bool(re.search(r"(?m)^type:[ \t]*redirect", _rp.split_fm(content)[0]))
    except Exception: return False

DATED = re.compile(r"(?m)^- \*\*\d{4}-\d\d-\d\d\*\*")
SEP = re.compile(r"^\|[\s:|-]+\|?\s*$")

def timeline_rows(content): return len(DATED.findall(body_bytes(content).decode("utf-8")))

def facts_rows(content):
    """Table rows inside the facts and takes fences, header rows left out."""
    n = 0
    for p in FENCE.findall(content):
        rows = [l for l in p.split("\n") if l.lstrip().startswith("|") and not SEP.match(l.strip())]
        n += max(0, len(rows) - 1)
    return n

WIKI = re.compile(r"\[\[([^\]|#\n]+?)(?:[|#][^\]\n]*)?\]\]")

def mirror_prefix(override=""):
    t = override or MIRROR
    return t.split("{slug}")[0] if "{slug}" in t else ""

def links_of(content, moved, mirror=""):
    """(outside wikilink targets, outside mirror-URL page keys, count of mirror URLs) of one page; a target is outside when it is not in `moved`."""
    wl = sorted({m.strip().strip("/") for m in WIKI.findall(content)} - set(moved) - {""})
    pre = mirror_prefix(mirror); urls = []; n = 0
    if pre:
        for m in re.finditer(re.escape(pre) + r"([^\s)>\]\"'#]+?)\.md", content): urls.append(m.group(1)); n += 1
        n = max(n, content.count(pre))
    return wl, sorted(set(urls) - set(moved)), n

# ---- manifest and ledger (written only under --apply)

def load_manifest(path):
    try: d = json.load(open(path, encoding="utf-8"))
    except FileNotFoundError: return {"version": 1, "pages": {}}
    return d if isinstance(d, dict) and isinstance(d.get("pages"), dict) else {"version": 1, "pages": {}}

class Run:
    def __init__(self, a, src, dst):
        self.a, self.src, self.dst = a, src, dst
        self.apply = a.apply; self.manifest_path = a.manifest; self.ledger_path = a.manifest + ".ledger.jsonl"
        self.m = load_manifest(a.manifest); self.bad = 0
    def say(self, s): print(s)
    def fail(self, s): print("FAIL " + s); self.bad += 1
    def save(self):
        if not self.apply: return
        os.makedirs(os.path.dirname(os.path.abspath(self.manifest_path)), exist_ok=True)
        tmp = self.manifest_path + ".tmp"
        json.dump({**self.m, "from": self.src.name, "to": self.dst.name}, open(tmp, "w", encoding="utf-8"), indent=1, sort_keys=True); os.replace(tmp, self.manifest_path)
    def ledger(self, op, slug, **kw):
        if not self.apply: return
        os.makedirs(os.path.dirname(os.path.abspath(self.ledger_path)), exist_ok=True)
        with open(self.ledger_path, "a", encoding="utf-8") as f: f.write(json.dumps({"ts": time.time(), "op": op, "slug": slug, "target": self.dst.name, **kw}) + "\n")
    def ledger_rows(self):
        try: return [json.loads(l) for l in open(self.ledger_path, encoding="utf-8") if l.strip()]
        except FileNotFoundError: return []
    def entry(self, slug): return self.m["pages"].setdefault(slug, {})

# ---- the set

def select(run):
    """(whole set, the pages this run works on): the source list under the prefix, minus --keep; --only and --limit narrow the second."""
    a = run.a
    srcs = list_slugs(run.src, a.prefix); listed = list(srcs); run.sources = srcs
    run.unknown_ids = any(UNKNOWN in v for v in srcs.values())
    if run.unknown_ids and run.apply and not a.assume_default_source:
        raise Unreadable("refused: the source's page list names no source id for some pages, so this tool cannot tell whether a slug stands in more than one source; a dry run goes on, but --apply "
                         "needs --assume-default-source (every page of the source is taken to be in its default source: check with `sources list` on the brain host)")
    many = {k: v for k, v in srcs.items() if len(v) > 1}
    if many:       # get_page and put name no source: with one slug in two sources the tool cannot tell which page it moves
        raise Unreadable("refused: a slug stands in more than one source of the source brain (" + "; ".join(f"{k}: {', '.join(v)}" for k, v in sorted(many.items())[:5]) + "); this tool moves a brain with one source per slug")
    whole = [s for s in listed if s not in set(a.keep)]
    work = [s for s in whole if not a.only or s in set(a.only)]
    for s in a.only or []:
        if s not in listed: run.fail(f"--only {s}: not a page of the source under {a.prefix}")
    if a.limit and not (a.restub and a.phase == "stub"): work = work[:a.limit]       # --restub counts its own limit: pages put or recorded, after the skipped ones are dropped
    return listed, whole, work

def record_report(run, listed):
    try:
        from stackshot.projects import project_registry as _pr
        keys = {k for k in (_pr.page_key(e) for e in _pr.entries().values()) if k and in_set(k, run.a.prefix)}
    except Exception as e:
        run.say(f"note: the project record is not readable here ({type(e).__name__}); not compared"); return
    lacks = sorted(set(listed) - keys); orphan = sorted(keys - set(listed))
    run.say(f"record: {len(keys)} key(s) under {run.a.prefix}, {len(listed)} page(s) in the source")
    for s in lacks: run.say(f"  page the record lacks: {s}")
    for s in orphan: run.say(f"  record key with no page: {s}")

# ---- phases

def phase_plan(run, whole, work):
    tot = {"b": 0, "t": 0, "f": 0, "u": 0}; outside = {}
    for s in work:
        try: p = read(run.src, s)
        except Unreadable as e: run.fail(str(e)); continue
        if p is None: run.fail(f"{s}: listed but not readable on the source"); continue
        if is_redirect(p.content): run.say(f"skip {s}: already a pointer page"); continue
        wl, urls, n = links_of(p.content, whole, run.a.mirror_url)
        b, t, f = len(p.content.encode("utf-8")), timeline_rows(p.content), facts_rows(p.content)
        tot["b"] += b; tot["t"] += t; tot["f"] += f; tot["u"] += n
        run.say(f"plan {s}  ({b} B, {t} timeline row(s), {f} facts row(s), {n} mirror URL(s))")
        if wl or urls: outside[s] = (wl, urls)
    run.say(f"plan total: {len(work)} page(s), {tot['b']} B, {tot['t']} timeline row(s), {tot['f']} facts row(s), {tot['u']} mirror URL(s) (left as written)")
    if outside:
        run.say("links pointing outside the moved set (reported only, left unchanged):")
        for s, (wl, urls) in sorted(outside.items()):
            for x in wl: run.say(f"  {s}: [[{x}]]")
            for x in urls: run.say(f"  {s}: mirror URL of {x}")
    else: run.say("links pointing outside the moved set: none")

def phase_copy(run, whole, work):
    todo = []                                           # (slug, source Page)
    for s in work:
        try: p = read(run.src, s); t = read(run.dst, s)
        except Unreadable as e: run.fail(str(e)); continue
        if p is None: run.fail(f"{s}: listed but not readable on the source"); continue
        m = run.m["pages"].get(s, {})
        if is_redirect(p.content): run.say(f"skip {s}: already a pointer page"); continue
        if t is not None:
            same = body_bytes(t.content) == body_bytes(p.content) and not (m.get("copied") and m.get("sha") != sha(p.content))   # the brain's own normalization (stamps, trailing newlines) is no difference; a source changed since our copy is put again
            if same or (m.get("copied") and m.get("sha") == sha(p.content) and m.get("target_sha") == sha(t.content)):
                run.say(f"skip {s}: already in the target")
                e = run.entry(s); e.update(rev=p.rev, sha=sha(p.content), target_sha=sha(t.content), bytes=len(p.content.encode("utf-8")), copied=True)
                mirror_write(run, s, t.content); continue
            if not (m.get("copied") and m.get("target_sha") == sha(t.content)):
                run.fail(f"{s}: a different page already stands in the target and this run did not put it; not touched"); continue
            run.say(f"{s}: the source changed since the copy (revision {str(m.get('rev'))[:8]} -> {p.rev[:8]}): put again")
        todo.append((s, p, t.rev if t is not None else None))
    if not run.apply:
        for s, p, _tr in todo: run.say(f"dry run: would put {s} ({len(p.content.encode('utf-8'))} B)"); mirror_write(run, s, p.content)
        run.say(f"dry run: {len(todo)} page(s) would be put; nothing written (--apply)"); return
    for i in range(0, len(todo), BATCH):
        batch = todo[i:i + BATCH]; sent = []
        for s, p, trev in batch:
            rc, res = gb(run.dst, ["put", s, *(["--expected-revision", trev] if trev else [])], stdin=p.content)   # a page already there (our earlier copy) is replaced only against the revision just read
            if rc != 0 or '"error"' in res: run.fail(f"put {s}: {res.strip()[:300]}"); continue
            run.ledger("put", s, sha=sha(p.content), rev=p.rev); sent.append((s, p))
        for s, p in sent:                               # the read-back of the batch
            try: back = read(run.dst, s)
            except Unreadable as e: run.fail(str(e)); continue
            if back is None or body_bytes(back.content) != body_bytes(p.content): run.fail(f"{s}: read-back differs from what was put"); continue
            e = run.entry(s); e.update(rev=p.rev, sha=sha(p.content), target_sha=sha(back.content), bytes=len(p.content.encode("utf-8")), copied=True, verified=False, verified_rev="")
            run.say(f"copy {s}: ok, reads back identical"); mirror_write(run, s, back.content)
        run.save()
        run.say(f"batch {i // BATCH + 1}: {len(sent)} of {len(batch)} put")
    run.save()

def phase_verify(run, whole, work):
    tot = {"p": 0, "sb": 0, "tb": 0, "st": 0, "tt": 0, "sf": 0, "tf": 0}; tl_skipped = 0
    for s in work:
        m = run.m["pages"].get(s)
        try: p = read(run.src, s); t = read(run.dst, s)
        except Unreadable as e: run.fail(str(e)); continue
        if p is not None and is_redirect(p.content) and not (m or {}).get("stubbed"): run.say(f"skip {s}: already a pointer page"); continue
        if not m or not m.get("copied"): run.fail(f"{s}: no copy on record (run copy first)"); continue
        if t is None: run.fail(f"{s}: not in the target"); continue
        if m.get("stubbed"):                            # the source is the pointer now: the target is held to the manifest
            ok = sha(t.content) == m.get("target_sha"); run.say(f"{'ok' if ok else 'FAIL'} {s}: stubbed; target {'matches' if ok else 'differs from'} the manifest")
            if not ok: run.bad += 1
            mirror_check(run, s, t.content); continue
        if p is None: run.fail(f"{s}: not readable on the source"); continue
        sb, tb = body_bytes(p.content), body_bytes(t.content)
        st, tt = timeline_rows(p.content), timeline_rows(t.content)
        sf, tf = facts_rows(p.content), facts_rows(t.content)
        ss, ts = server_timeline(run.src, s), server_timeline(run.dst, s)
        if ss is None or ts is None: tl_skipped += 1
        tot["p"] += 1; tot["sb"] += len(sb); tot["tb"] += len(tb); tot["st"] += st; tot["tt"] += tt; tot["sf"] += sf; tot["tf"] += tf
        why = []
        if sb != tb: why.append("body differs" + (f" (first byte at {next((i for i, (x, y) in enumerate(zip(sb, tb)) if x != y), min(len(sb), len(tb)))})"))
        if st != tt: why.append(f"timeline rows {st} vs {tt}")
        if sf != tf: why.append(f"facts rows {sf} vs {tf}")
        if ss is not None and ts is not None and ss != ts: why.append(f"timeline rows held by the brains {ss} vs {ts}")
        if p.rev != m.get("rev"): why.append(f"source changed since the copy (revision {p.rev[:8]} vs {str(m.get('rev'))[:8]}): copy again")
        if not mirror_check(run, s, t.content): why.append("mirror file")
        if why: run.fail(f"{s}: " + "; ".join(why)); m["verified"] = False; continue
        m["verified"] = True; m["verified_rev"] = p.rev; run.say(f"ok {s}")
    run.say(f"verify: pages {tot['p']}, bytes source {tot['sb']} / target {tot['tb']}, timeline rows {tot['st']} / {tot['tt']}, facts rows {tot['sf']} / {tot['tf']}")
    if tl_skipped: run.say(f"note: the timeline rows the brains themselves hold were not available for {tl_skipped} page(s) (a thin client's answer can be cut at 100 rows); those pages are compared by their text only")
    if run.apply: run.save()
    else: run.say("dry run: the verified marks are not recorded (--apply)")

TL_HEAD = re.compile(r"(?m)^## Timeline[ \t]*$")
TL_MARK = "<!-- timeline -->"

def timeline_section(body):
    """The page's own timeline, from its `## Timeline` heading (with the marker line right above it) or else from the marker line, to the end; "" when it holds no dated row."""
    m = TL_HEAD.search(body)
    if m:
        i = body.rfind(TL_MARK, 0, m.start())
        start = i if i != -1 and not body[i + len(TL_MARK):m.start()].strip() else m.start()
    else:
        start = body.find(TL_MARK)
        if start == -1: return ""
    sec = body[start:]
    return sec.rstrip("\n") + "\n" if DATED.search(sec) else ""

def page_label(content, slug):
    """The page's own name (or title) from its frontmatter, else the last part of the slug: the text of the pointer's link."""
    fm = _rp.split_fm(content)[0]
    title = re.search(r"(?m)^name:[ \t]*(.+)$", fm) or re.search(r"(?m)^title:[ \t]*(.+)$", fm)
    return title.group(1).strip().strip("'\"") if title else slug.rsplit("/", 1)[-1]

def stub_text(content, slug, a):
    fm, _body = _rp.split_fm(content)
    keep = timeline_section(_body)
    tags = re.search(r"(?m)^tags:\n((?:[ \t]+- .*\n?)+)", fm + "\n")
    label = page_label(content, slug)
    name = a.to_name or "the new brain"
    link = f"[{label}]({a.to_mirror.replace('{slug}', slug)})" if a.to_mirror else f"{label} (no link: no --to-mirror was given)"
    today = datetime.datetime.now(_cfg.tz()).strftime("%Y-%m-%d")
    return ("---\ntype: redirect\ntitle: moved to " + name + ": " + slug + "\nredirect_to: " + slug + "\n" + ("tags:\n" + tags.group(1).rstrip("\n") + "\n" if tags else "") + "---\n\n"
            "# moved to " + name + "\n\nThis page moved to " + name + " under the same slug `" + slug + "`: " + link + "\n\n" + keep +
            "- **" + today + "** | " + str(_cfg.get("pages", "timeline_source") or "stackshot") + " - Moved to " + name + ": " + a.why + "\n")

def phase_stub(run, whole, work):
    if run.a.restub: return phase_restub(run, whole, work)
    for s in work:
        m = run.m["pages"].get(s, {})
        if m.get("stubbed"): run.say(f"skip {s}: already stubbed"); continue
        try: p = read(run.src, s); t = read(run.dst, s)
        except Unreadable as e: run.fail(str(e)); continue
        if p is not None and is_redirect(p.content): run.say(f"skip {s}: already a pointer page"); continue
        if not (m.get("copied") and m.get("verified")): run.fail(f"{s}: not stubbed: the copy is not verified (run copy, then verify --apply)"); continue
        if p is None: run.fail(f"{s}: not readable on the source"); continue
        if p.rev != m.get("rev") or p.rev != m.get("verified_rev"):
            run.fail(f"{s}: refused: changed on the source since the copy (revision {p.rev[:8]} vs {str(m.get('rev'))[:8]}); copy and verify it again"); continue
        if t is None or body_bytes(t.content) != body_bytes(p.content): run.fail(f"{s}: refused: the target no longer holds the page as copied"); continue
        if not run.apply: run.say(f"dry run: would stub {s}"); continue
        text = stub_text(p.content, s, run.a); put = ["put", s, "--expected-revision", p.rev]
        rc, res = gb(run.src, put, stdin=text); forced = ""
        if (rc != 0 or '"error"' in res) and "page_shrink_refused" in res:       # the brain's guard against a window sent back as a whole page: this put is deliberate, the page is a verified copy
            rc, res = gb(run.src, [*put, "--allow-shrink"], stdin=text); forced = " (forced past the shrink guard: verified copy)"
        if rc != 0 or '"error"' in res: run.fail(f"stub {s}: {res.strip()[:300]}"); continue
        m["stubbed"] = True; run.ledger("stub", s, rev=p.rev); run.save(); run.say(f"stub {s}{forced}")

def restub_text(stub, slug, label, a):
    """The pointer page `stub` with the link after "under the same slug `slug`: " replaced by the one for --to-mirror; None when the pointer has no such line (not one of ours)."""
    new = f"[{label}]({a.to_mirror.replace('{slug}', slug)})"
    pat = re.compile(r"(?m)^(This page moved to .* under the same slug `" + re.escape(slug) + r"`: ).*$")
    if len(pat.findall(stub)) != 1: return None
    return pat.sub(lambda m: m.group(1) + new, stub)

def phase_restub(run, whole, work):
    left = run.a.limit or None       # --limit N: N pages put or recorded (in a dry run, N pages that would be); skipped and failed pages do not count
    for s in work:
        if left == 0: break
        m = run.m["pages"].get(s, {}); url = run.a.to_mirror.replace("{slug}", s)
        if not m.get("stubbed"): run.say(f"skip {s}: not stubbed by this tool; --restub leaves it alone"); continue
        if m.get("restubbed") == url: run.say(f"skip {s}: already restubbed"); continue
        try: p = read(run.src, s); t = read(run.dst, s)
        except Unreadable as e: run.fail(str(e)); continue
        if p is None: run.fail(f"{s}: not readable on the source"); continue
        if not is_redirect(p.content): run.fail(f"{s}: marked stubbed but the source is not a pointer page; not touched"); continue
        if t is None: run.fail(f"{s}: not in the target; not touched"); continue
        text = restub_text(p.content, s, page_label(t.content, s), run.a)
        if text is None: run.fail(f"{s}: the pointer has no 'This page moved to ... under the same slug' line to rewrite; not touched"); continue
        same = text == p.content
        if left: left -= 1
        if not run.apply: run.say(f"dry run: {'the pointer already carries the link, would only record it:' if same else 'would restub'} {s}"); continue
        if not same:
            rc, res = gb(run.src, ["put", s, "--expected-revision", p.rev], stdin=text)
            if rc != 0 or '"error"' in res:
                run.fail(f"restub {s}: {res.strip()[:300]}"); left = left + 1 if left is not None else None; continue
            run.ledger("restub", s, rev=p.rev, url=url)
        m["restubbed"] = url; run.save(); run.say(f"skip {s}: the pointer already carries the link" if same else f"restub {s}")

def undo_copy(run):
    last = {}
    for r in run.ledger_rows():
        if r.get("op") == "put": last[r["slug"]] = r
        elif r.get("op") == "undo" and r["slug"] in last: del last[r["slug"]]
    if not last: run.say("undo-copy: the ledger lists no page"); return
    for s, r in sorted(last.items()):
        if (run.m["pages"].get(s) or {}).get("stubbed"): run.fail(f"{s}: the source is stubbed to this copy; not deleted"); continue
        try: t = read(run.dst, s)
        except Unreadable as e: run.fail(str(e)); continue
        if t is None: run.say(f"skip {s}: not in the target"); continue
        if sha(t.content) not in (r.get("sha"), run.m["pages"].get(s, {}).get("target_sha")):
            run.fail(f"{s}: the target page changed since it was put; not deleted"); continue
        if not run.apply: run.say(f"dry run: would delete {s} from the target"); continue
        rc, res = gb(run.dst, ["call", "delete_page", json.dumps({"slug": s, "expected_revision": t.rev})])
        if rc != 0 or '"error"' in res: run.fail(f"delete {s} on the target: {res.strip()[:300]}"); continue
        run.ledger("undo", s)
        e = run.m["pages"].get(s)
        if e: e.update(copied=False, verified=False)
        run.say(f"deleted {s} from the target")
    run.save()

# ---- main

def parser():
    p = argparse.ArgumentParser(prog="move_pages.py", description="Move the stackshot project pages from one gbrain brain to another (see the module text).")
    p.add_argument("--from-home", required=True); p.add_argument("--to-home", required=True)
    p.add_argument("--from-env", default=""); p.add_argument("--to-env", default="")
    p.add_argument("--phase", choices=("plan", "copy", "verify", "stub"), default="plan")
    g = p.add_mutually_exclusive_group(); g.add_argument("--dry-run", action="store_true", help="the default"); g.add_argument("--apply", action="store_true")
    p.add_argument("--only", action="append", default=[]); p.add_argument("--keep", action="append", default=[]); p.add_argument("--limit", type=int, default=0)
    p.add_argument("--prefix", required=True, help="the project's top page slug: it and every page under it move")
    p.add_argument("--mirror-dir", default="", help="also write each copied page's Markdown to <dir>/<slug>.md (the board's page files); verify compares the files with the target")
    p.add_argument("--manifest", default=os.path.join(str(_cfg.state("move-pages")), "manifest.json"))
    p.add_argument("--assume-default-source", action="store_true", help="--apply when the source's page list names no source id for some pages: take them all to be in the default source")
    p.add_argument("--undo-copy", action="store_true")
    p.add_argument("--mirror-url", default="", help="the notes repo's page link with {slug}, for the link report (default: [gbrain] mirror_url)")
    p.add_argument("--to-mirror", default="", help="the new brain's page link with {slug}, for the stub")
    p.add_argument("--restub", action="store_true", help="with --phase stub and --to-mirror: rewrite the link of a pointer page already stubbed by this tool (recorded as restubbed in the manifest)")
    p.add_argument("--to-name", default=""); p.add_argument("--why", default="the project's pages moved to the new brain.")
    return p

def main(argv=None):
    a = parser().parse_args(argv)
    src, dst = Side("source", a.from_home, a.from_env), Side("target", a.to_home, a.to_env)
    if (os.path.abspath(os.path.expanduser(a.from_home)), a.from_env) == (os.path.abspath(os.path.expanduser(a.to_home)), a.to_env):
        print("FAIL the source and the target are the same brain (same --from-home and --to-home, same env file)"); return 2
    for side in (src, dst):     # a side with no env file gets the caller's environment: a database URL there would point both sides at one database
        have = load_env(side.env_file) if side.env_file else {}
        hit = [k for k in ("GBRAIN_DATABASE_URL", "DATABASE_URL") if os.environ.get(k) and k not in have]
        if hit:
            print(f"FAIL the {side.name} brain has no env file that sets {' / '.join(hit)}, and the environment sets it: both sides could reach one database. Give each side an env file (--from-env, --to-env) that sets it, or unset it"); return 2
    if a.restub and (a.phase != "stub" or not a.to_mirror or a.undo_copy):
        print("FAIL --restub needs --phase stub and --to-mirror (and no --undo-copy)"); return 2
    run = Run(a, src, dst)
    run.say(f"move_pages: {a.phase if not a.undo_copy else 'undo-copy'}, {'APPLY' if a.apply else 'dry run (nothing is written)'}")
    try:
        if a.undo_copy: undo_copy(run); return 1 if run.bad else 0
        listed, whole, work = select(run)
        if a.phase == "plan": record_report(run, listed)
        if a.phase == "plan":
            ids = sorted({x for v in run.sources.values() for x in v} - {UNKNOWN})
            run.say("source ids seen on the source: " + (", ".join(ids) or "none") + ("; some pages name none (the list carries no source id): the multi-source guard cannot check them"
                    + (", taken as the default source (--assume-default-source)" if a.assume_default_source else ", so --apply is refused without --assume-default-source") if run.unknown_ids else ""))
        run.say(f"{len(listed)} page(s) under {a.prefix} on the source, {len(listed) - len(whole)} kept back, {len(work)} in this run")
        {"plan": phase_plan, "copy": phase_copy, "verify": phase_verify, "stub": phase_stub}[a.phase](run, whole, work)
    except Unreadable as e: run.fail(str(e))
    return 1 if run.bad else 0

if __name__ == "__main__":
    sys.exit(main())
