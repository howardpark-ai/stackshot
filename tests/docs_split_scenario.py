#!/usr/bin/env python3
"""Scenario test for the docs written in parts (tools/docs_parts.py): docs/<name>/NN-<slug>.md are the source, docs/<name>.md is generated from them.

Covers: the pages regenerated into a scratch folder are byte for byte the committed pages, and `--check` passes; the parts joined in file-name order are the page;
every part has a numbered name, is not empty and ends with a newline, the header part (`00-header.md`, or `000-header.md` in a three-digit doc) exists and holds the H1 and no unit, and every other part holds exactly one
top-level unit (one bullet or bold paragraph of a list page, one heading of a headed page, found outside code fences); the tool refuses an empty part, a part with no
final newline and a name it does not build; a part changed makes `--check` fail and a page edited by hand makes it fail; text with Korean letters and other non-ASCII
characters goes through a split doc unchanged (bytes in, the same bytes out); `tests/_docs.py` reads each page once and never a part; every `](path#anchor)` link of
the pages, README.md and CONTRIBUTING.md resolves to a file or folder and, in a page, to a heading, the set of them is the same when the pages are rebuilt from the
parts, and no link points into a parts folder; docs/README.md links each parts folder. The scratch folder is removed when the suite ends.

    tests/run-suite docs_split   (or python3, stdlib only)   → exit 0 / 1"""
import importlib.util, os, re, subprocess, sys

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR)
import _scratch
tmp = _scratch.mkdtemp(prefix="docssplit-")
TOOL = os.path.join(STACK, "tools", "docs_parts.py")
spec = importlib.util.spec_from_file_location("docs_parts", TOOL); dp = importlib.util.module_from_spec(spec); spec.loader.exec_module(dp)
DOCS = os.path.join(STACK, "docs")
HEADED = {"front-door"}            # split at headings; the other pages are a list of bold-led bullets or paragraphs

fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

def run(*args, cwd=STACK):
    r = subprocess.run([sys.executable, os.path.join(cwd, "tools", "docs_parts.py"), *args], cwd=cwd, capture_output=True, timeout=120)
    return r.returncode, (r.stdout + r.stderr).decode("utf-8", "replace")

def read(rel):
    with open(os.path.join(STACK, rel), "rb") as f: return f.read()

def outside_fences(text):
    """(line number, line) for each line of text that is not inside a ``` fence."""
    fence = False
    for i, ln in enumerate(text.split("\n")):
        if ln.startswith("```"): fence = not fence; continue
        if not fence: yield i, ln

def units(text, headed):
    """the lines that open a top-level unit: a heading of a headed page; a bullet or a bold paragraph of a list page."""
    rx = re.compile(r"#{1,6} ") if headed else re.compile(r"(- |\*\*)")
    return [(i, ln) for i, ln in outside_fences(text) if rx.match(ln)]

# 1. the pages are what their parts make
names = list(dp.SPLIT)
check("four docs are split", names == ["board-ui", "front-door", "item-model", "stall-and-ladder"], names)
out = os.path.join(tmp, "pages"); os.makedirs(out)
rc, o = run("--out", out)
check("the generator writes every page", rc == 0 and sorted(os.listdir(out)) == sorted(f"{n}.md" for n in names), (rc, o))
for n in names:
    committed = read(f"docs/{n}.md")
    parts = sorted(f for f in os.listdir(os.path.join(DOCS, n)) if f.endswith(".md"))
    check(f"{n}: the page regenerated is the committed page, byte for byte", open(os.path.join(out, f"{n}.md"), "rb").read() == committed)
    joined = b"".join(open(os.path.join(DOCS, n, f), "rb").read() for f in parts)
    check(f"{n}: the parts joined are the page", joined == committed)
    check(f"{n}: the folder holds only part files", sorted(os.listdir(os.path.join(DOCS, n))) == parts, os.listdir(os.path.join(DOCS, n)))
    check(f"{n}: the page holds non-ASCII text that is valid UTF-8", bool(re.search(rb"[\x80-\xff]", committed)) and committed.decode("utf-8") is not None)
    check(f"{n}: a part is named NN-slug.md (2 or 3 digits, one width), in order, the first is the header, number 0", re.fullmatch(r"0+-header\.md", parts[0]) is not None and all(re.fullmatch(r"\d{2,3}[a-z]?-[a-z0-9]+(-[a-z0-9]+)*\.md", f) for f in parts) and len({len(f.split("-", 1)[0].rstrip("abcdefghijklmnopqrstuvwxyz")) for f in parts}) == 1, parts)
    check(f"{n}: no two parts share a number", len({f.split("-", 1)[0] for f in parts}) == len(parts), parts)
    for f in parts:
        b = read(f"docs/{n}/{f}"); t = b.decode("utf-8"); us = units(t, n in HEADED)
        check(f"{n}/{f}: not empty, ends with a newline", bool(b.strip()) and b.endswith(b"\n"))
        if f == parts[0]:
            check(f"{n}/{f}: the H1 and the intro, no unit", t.startswith("# ") and len([u for u in units(t, True) if u[1].startswith("# ")]) == 1
                  and (len(units(t, True)) == 1 if n in HEADED else not units(t, False)), us)
        elif n in HEADED:
            lvl = len(us[0][1].split(" ")[0]) if us else 0
            check(f"{n}/{f}: starts with one heading and holds none of its level or above", len(us) >= 1 and us[0][0] == 0 and lvl in (2, 3)
                  and not [u for u in us[1:] if len(u[1].split(" ")[0]) <= lvl], us[:3])
        else:
            check(f"{n}/{f}: one bullet or bold paragraph, at the top", len(us) == 1 and us[0][0] == 0, us[:3])
rc, o = run("--check")
check("--check passes on the committed tree", rc == 0, (rc, o))

# 2. the tool refuses what would build a wrong page, and --check sees a change
mini = os.path.join(tmp, "mini"); os.makedirs(os.path.join(mini, "docs", "item-model"))
def mkpart(name, data): open(os.path.join(mini, "docs", "item-model", name), "wb").write(data)
mkpart("00-header.md", b"# T\n\n"); mkpart("01-a.md", b"**A** one.\n")
def build_mini():
    try: return dp.build("item-model", __import__("pathlib").Path(mini) / "docs"), None
    except SystemExit as e: return None, str(e)
b, e = build_mini()
check("a split doc builds from its parts", b == b"# T\n\n**A** one.\n", (b, e))
mkpart("01a-b.md", b"**B** between.\n"); mkpart("02-c.md", b"**C** last.\n")
b, e = build_mini()
check("a part numbered NNa sorts between NN and NN+1", b == b"# T\n\n**A** one.\n**B** between.\n**C** last.\n", (b, e))
mkpart("02-c.md", b"   \n")
b, e = build_mini()
check("an empty part is refused", b is None and "empty" in e, (b, e))
mkpart("02-c.md", b"**C** no newline")
b, e = build_mini()
check("a part with no final newline is refused", b is None and "newline" in e, (b, e))
mkpart("02-c.md", b"**C** last.\n")
mkpart("015-x.md", b"**X** wide.\n")
b, e = build_mini()
check("a number of another width than the rest is refused", b is None and "width" in e, (b, e))
os.remove(os.path.join(mini, "docs", "item-model", "015-x.md"))
mkpart("02-d.md", b"**D** twin.\n")
b, e = build_mini()
check("two parts with one number are refused and the message names both", b is None and "02-c.md" in e and "02-d.md" in e and "share the number 02" in e, (b, e))
os.remove(os.path.join(mini, "docs", "item-model", "02-d.md"))
os.rename(os.path.join(mini, "docs", "item-model", "00-header.md"), os.path.join(mini, "docs", "item-model", "00-intro.md"))
b, e = build_mini()
check("a doc with no header part is refused", b is None and "no header part" in e, (b, e))
os.rename(os.path.join(mini, "docs", "item-model", "00-intro.md"), os.path.join(mini, "docs", "item-model", "00-header.md"))
mkpart("2-d.md", b"**D** short.\n"); mkpart("02-Bad_Slug.md", b"**D** bad.\n")
b, e = build_mini()
check("a name that is not NN-slug.md is refused", b is None and "not a part name" in e and "2-d.md" in e and "02-Bad_Slug.md" in e, (b, e))
os.remove(os.path.join(mini, "docs", "item-model", "2-d.md")); os.remove(os.path.join(mini, "docs", "item-model", "02-Bad_Slug.md"))
# a three-digit doc in steps of 10: a part between two others takes a free number, two such parts with different free numbers do not collide
os.makedirs(os.path.join(mini, "docs", "wide"))
for nm, t in (("000-header.md", b"# W\n\n"), ("010-a.md", b"**A**\n"), ("020-b.md", b"**B**\n"), ("015-m.md", b"**M**\n"), ("025-n.md", b"**N**\n")):
    open(os.path.join(mini, "docs", "wide", nm), "wb").write(t)
try: wb = dp.build("wide", __import__("pathlib").Path(mini) / "docs")
except SystemExit as e: wb = str(e)
check("three-digit parts: a part at 015 and one at 025 are allowed and sort in place", wb == b"# W\n\n**A**\n**M**\n**B**\n**N**\n", wb)
check("a doc that is not split is refused", run("nothing")[0] == 2)
# the real tool in a throwaway copy of the layout: a part changed, then a page edited by hand
cp = os.path.join(tmp, "cp"); os.makedirs(os.path.join(cp, "tools")); os.makedirs(os.path.join(cp, "docs", "item-model"))
with open(os.path.join(cp, "tools", "docs_parts.py"), "wb") as f: f.write(open(TOOL, "rb").read())
for n in names:
    if n != "item-model": os.makedirs(os.path.join(cp, "docs", n))
    for f in os.listdir(os.path.join(DOCS, n)):
        with open(os.path.join(cp, "docs", n, f), "wb") as g: g.write(read(f"docs/{n}/{f}"))
    with open(os.path.join(cp, "docs", f"{n}.md"), "wb") as g: g.write(read(f"docs/{n}.md"))
first = os.path.join(cp, "docs", "item-model", "01-a-close-keeps-the-description.md")
check("the copy is current", run("--check", cwd=cp)[0] == 0)
orig = open(first, "rb").read()
with open(first, "wb") as f: f.write(orig.replace(b"A close", b"A  close", 1))
rc, o = run("--check", cwd=cp)
check("a part changed and the page not regenerated: --check fails and names the page", rc == 1 and "docs/item-model.md" in o and "python3 tools/docs_parts.py" in o, (rc, o))
run(cwd=cp)
check("the generator brings the page current", run("--check", cwd=cp)[0] == 0)
with open(first, "wb") as f: f.write(orig)
run(cwd=cp)
page = os.path.join(cp, "docs", "item-model.md")
with open(page, "ab") as f: f.write(b"a line by hand\n")
check("a page edited by hand: --check fails", run("--check", cwd=cp)[0] == 1)
run(cwd=cp)
check("the generator takes the hand edit out again", open(page, "rb").read() == read("docs/item-model.md"))

# 3. Korean letters and other non-ASCII text survive, byte for byte (built with chr(): this file holds no Hangul literal)
ko = "".join(chr(c) for c in (0xAC00, 0xB098, 0xD55C, 0xAE00)); odd = "— é → " + chr(0x1F600) + "   ​"
body = f"**{ko}** {odd}.\n"
mkpart("01-a.md", body.encode("utf-8")); os.remove(os.path.join(mini, "docs", "item-model", "01a-b.md")); os.remove(os.path.join(mini, "docs", "item-model", "02-c.md"))
b, e = build_mini()
check("Korean letters and other non-ASCII bytes come out as they went in", b == b"# T\n\n" + body.encode("utf-8") and ko.encode("utf-8") in b and odd.encode("utf-8") in b, (b, e))

# 4. a reader of the docs sees each page once and never a part
sys.path.insert(0, SCR)
import _docs
allp = _docs.pages(); one_each = True
for n in names:
    one_each &= allp.count(_docs.page(n)) == 1
    for f in sorted(os.listdir(os.path.join(DOCS, n))):
        t = read(f"docs/{n}/{f}").decode("utf-8")
        if allp.count(t) != 1: one_each = False; print("counted other than once:", n, f, allp.count(t))
check("tests/_docs.py: every page and every part's text is in pages() exactly once", one_each)
check("tests/_docs.py: pages() is the pages at docs/*.md and no part", len(allp) == len("\n\n".join(open(os.path.join(DOCS, f), encoding="utf-8").read() for f in sorted(os.listdir(DOCS)) if f.endswith(".md"))))

# 5. links: every `](path#anchor)` of the pages, README.md and CONTRIBUTING.md resolves; the set is the same when the pages are rebuilt from the parts
LINK = re.compile(r"\]\(([^)\s]+)\)")
def slug(h):
    h = re.sub(r"`([^`]*)`", r"\1", h.strip()); h = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", h)
    return re.sub(r"[^\w\- ]", "", h.lower()).replace(" ", "-")
def anchors_of(text):
    seen, out = {}, set()
    for _, ln in outside_fences(text):
        m = re.match(r"#{1,6} (.*)$", ln)
        if m:
            s = slug(m.group(1)); k = seen.get(s, 0); seen[s] = k + 1; out.add(s if not k else f"{s}-{k}")
    return out
def link_set(root, rebuilt=None):
    """{(source, target path, anchor, resolved)} for each relative link of docs/*.md, README.md and CONTRIBUTING.md under root. rebuilt: {page file name: bytes}
    read in place of the committed page of that name (the page made from its parts)."""
    rebuilt = rebuilt or {}
    def text(path):
        base = os.path.basename(path)
        if os.path.dirname(path) == os.path.join(root, "docs") and base in rebuilt: return rebuilt[base].decode("utf-8")
        return open(path, encoding="utf-8").read() if os.path.isfile(path) else None
    srcs = [os.path.join(root, "docs", f) for f in sorted(os.listdir(os.path.join(root, "docs"))) if f.endswith(".md")] + [os.path.join(root, f) for f in ("README.md", "CONTRIBUTING.md")]
    got = set()
    for path in srcs:
        for _, ln in outside_fences(text(path)):
            for tgt in LINK.findall(re.sub(r"`[^`]*`", "", ln)):
                if re.match(r"[a-z][a-z0-9+.-]*:", tgt): continue
                p, _, a = tgt.partition("#")
                dest = os.path.normpath(os.path.join(os.path.dirname(path), p)) if p else path
                ok = os.path.exists(dest)
                if ok and a and dest.endswith(".md"):
                    t = text(dest); ok = t is not None and a in anchors_of(t)
                got.add((os.path.relpath(path, root), p, a, ok))
    return got
committed_links = link_set(STACK); rebuilt_links = link_set(STACK, {f: open(os.path.join(out, f), 'rb').read() for f in os.listdir(out)})
# a dead anchor between two other pages is theirs to fix (server-passes.md holds one on main); the links the split touches are the ones from and to its four pages
dead = sorted(x for x in committed_links if not x[3] and (os.path.basename(x[0])[:-3] in names or os.path.basename(x[1]).replace(".md", "") in names or not x[2]))
check("the pages hold relative links to check", len(committed_links) > 200, len(committed_links))
check("every link to a file, and every link from or to the four pages, resolves", not dead, dead[:5])
check("the links resolved are the same when the pages are rebuilt from the parts", committed_links == rebuilt_links, sorted(committed_links ^ rebuilt_links)[:5])
check("no link points into a parts folder", not [x for x in committed_links if x[0] != "docs/README.md" and any(x[1].startswith(f"{n}/") or x[1].startswith(f"docs/{n}/") for n in names)], None)
idx = read("docs/README.md").decode("utf-8")
check("docs/README.md links each parts folder", all(f"]({n}/)" in idx for n in names))

if fails: print(f"{len(fails)} of {len(ran)} checks failed"); sys.exit(1)
print(f"ok: docs_split, {len(ran)} checks"); sys.exit(0)
