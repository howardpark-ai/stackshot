"""connectors.py — one name for every call to this instance's own connectors, whichever way it came in.

A hook writes its rule as a `server.tool` pattern (`stackshot.update`, `gbrain.*`) and asks this module what a tool call reaches,
direct connector or MCP portal script. How the catalog is built, how a server's names are matched and how a portal script is
read (read, never run): docs/configuration-integrations.md, *The connector catalog*.

    resolve(tool_name, tool_input, mcp_server=None)
        → Resolution(route, calls=[Call(server, tool, args, …)], ok, why), or None when this box has no catalog
    matches(calls, patterns)  → the calls whose `server.tool` matches one of the fnmatch patterns

CLI:  connectors.py build [--quiet]        regenerate the catalog (one summary line; the token is never printed)
      connectors.py resolve  < hook.json   the Resolution of a hook's JSON (a probe)
      connectors.py prefix <server>        a server's direct tool prefix (`mcp__claude_ai_<Name>__`), for shell scripts
      connectors.py prefixes <server>      every prefix of a server, the primary first, then its aliases', one per line
      connectors.py servers                the catalog's server ids, one per line
"""
from __future__ import annotations
import os as _os, sys as _sys
if not __package__:   # started as a script (python3 stackshot/<area>/<name>.py): the checkout must be importable
    _here = _os.path.dirname(_os.path.abspath(__file__))
    _sys.path[:] = [_os.path.dirname(_os.path.dirname(_here))] + [p for p in _sys.path if _os.path.abspath(p or ".") != _here]

import contextlib
import fnmatch
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field

from stackshot.core import config as _cfg  # noqa: E402  (stackshot.toml: [portal] and the state dir; stdlib tomllib)

EXECUTE = "portal_codemode_execute"
PORTAL = "portal"                                   # the server id of the portal's own meta-tools (search, list, toggle)
BOARD = "stackshot"                                 # this package's own server id in the catalog (pages.py's rules name it)
CF_API = "https://api.cloudflare.com/client/v4"
PUSH_TRIES = 3                                      # a catalog push is made again only while the branch keeps moving
CLAUDE_JSON = "~/.claude.json"                      # the CLI's own config: user-scope and per-project MCP servers (aliases)


class _Dynamic:
    """The value of an argument the script computes: truthy, never a str, printed as <dynamic>."""
    __slots__ = ()

    def __bool__(self):
        return True

    def __repr__(self):
        return "DYNAMIC"

    def __str__(self):
        return "<dynamic>"


DYNAMIC = _Dynamic()


# ---------------------------------------------------------------------------------------------------------- names
def cli_name(connector: str) -> str:
    """What a server's display name becomes inside `mcp__<here>__<tool>`: the CLI's own rule (claude 2.1.296, In())."""
    r = re.sub(r"[^a-zA-Z0-9_-]", "_", connector)
    if connector.startswith("claude.ai "):
        r = re.sub(r"_+", "_", r)
        r = re.sub(r"^_|_$", "", r)
    return r


def prefix_of(connector: str) -> str:
    return f"mcp__{cli_name(connector)}__"


def host_of(url: str) -> str:
    u = str(url or "").strip()
    if "://" not in u:
        u = "https://" + u
    return (urllib.parse.urlsplit(u).hostname or "").lower()


# -------------------------------------------------------------------------------------------------------- catalog
def catalog_path() -> str:
    v = _cfg.PORTAL_CATALOG_FILE.value()
    return os.path.expanduser(str(v)) if v else str(_cfg.state("connectors.json"))


def _read_catalog(path: str | None = None) -> dict | None:
    """The catalog as the file holds it: what `build` carries names over from."""
    try:
        with open(path or catalog_path(), encoding="utf-8") as f:
            d = json.load(f)
    except Exception:
        return None
    return d if isinstance(d, dict) and isinstance(d.get("servers"), dict) else None


def load_catalog(path: str | None = None) -> dict | None:
    """The catalog as the hooks read it: the file, and the board server's bare id as one more of its names."""
    d = _read_catalog(path)
    if d is None:
        return None
    # A session may hold the board server under its bare id (`mcp__stackshot__<tool>`). `build` cannot be relied on to list
    # that name: it sees only the CLI's list and ~/.claude.json, matched by the portal's upstream host.
    board = d["servers"].get(BOARD)
    if isinstance(board, dict) and prefix_of(BOARD) not in [p for _, p in names_of(board)]:
        board["aliases"] = [*(board.get("aliases") or []), {"connector": BOARD, "prefix": prefix_of(BOARD)}]
    return d


def names_of(entry: dict | None) -> list[tuple[str, str]]:
    """[(connector, prefix)] of a catalog entry (a server or the portal): the primary first, then its aliases."""
    e = entry if isinstance(entry, dict) else {}
    out = []
    if e.get("connector"):
        out.append((str(e["connector"]), str(e.get("prefix") or "")))
    for a in e.get("aliases") or []:
        if isinstance(a, dict) and a.get("connector"):
            out.append((str(a["connector"]), str(a.get("prefix") or "")))
    return out


def _strip(name: str, entry: dict) -> str | None:
    """The tool name with the longest of the entry's prefixes it starts with taken off; None when it starts with none."""
    pres = sorted((p for _, p in names_of(entry) if p and name.startswith(p)), key=len, reverse=True)
    return name[len(pres[0]):] if pres else None


# ------------------------------------------------------------------------------------------------------- resolve
@dataclass
class Call:
    server: str | None       # a catalog id; PORTAL for the portal's own meta-tools; None for an entry the catalog lacks
    tool: str
    args: dict
    route: str               # "direct" | "portal"
    known: bool = True       # the server is in the catalog
    clean: bool = True       # the args were read in full: an object literal with plain keys, no spread
    note: str = ""           # why not clean

    @property
    def name(self) -> str:
        return f"{self.server or '?'}.{self.tool}"


@dataclass
class Resolution:
    route: str | None        # "direct" | "portal" | None: not a tool of ours
    calls: list[Call] = field(default_factory=list)
    ok: bool = False         # every call known and every script read with confidence
    why: str = ""

    @property
    def own(self) -> bool:
        """At least one call, every one to a server of the catalog (the portal's own meta-tools included), nothing in doubt."""
        return self.route is not None and self.ok and bool(self.calls) and all(c.known for c in self.calls)

    def to_json(self) -> dict:
        return {"route": self.route, "ok": self.ok, "why": self.why, "own": self.own,
                "calls": [{"server": c.server, "tool": c.tool, "args": plain(c.args), "known": c.known, "clean": c.clean, "note": c.note}
                          for c in self.calls]}


def plain(v):
    """A value with DYNAMIC rendered as "<dynamic>", for JSON."""
    if v is DYNAMIC:
        return "<dynamic>"
    if isinstance(v, dict):
        return {k: plain(x) for k, x in v.items()}
    if isinstance(v, list):
        return [plain(x) for x in v]
    return v


def resolve(tool_name, tool_input=None, mcp_server=None, catalog: dict | None = None) -> Resolution | None:
    """The calls a Claude Code tool call makes to this instance's own servers, by either route; None without a catalog.
    `mcp_server` is the hook input's {name, source} of the server (claude 2.1.274+); the name wins over the prefix table."""
    cat = load_catalog() if catalog is None else catalog
    if not cat:
        return None
    name = str(tool_name or "")
    inp = tool_input if isinstance(tool_input, dict) else {}
    if not name.startswith("mcp__"):
        return Resolution(None, [], False, "not an MCP tool")
    srv = str((mcp_server or {}).get("name") or "") if isinstance(mcp_server, dict) else ""
    servers = cat.get("servers") or {}
    hit = None                                          # a server by its primary connector name or any alias
    for sid, s in servers.items():
        if srv and any(srv == n for n, _ in names_of(s)):
            hit = (sid, "")
            break
    if hit is None:                                     # else by prefix, the primary's or an alias's: the longest wins
        for sid, s in servers.items():
            for _, pre in names_of(s):
                if pre and name.startswith(pre) and (hit is None or len(pre) > len(hit[1])):
                    hit = (sid, pre)
    if hit:
        sid = hit[0]
        tool = _strip(name, servers[sid])
        return Resolution("direct", [Call(sid, tool if tool is not None else name.rsplit("__", 1)[-1], inp, "direct")], True)
    portal = cat.get("portal") or {}
    tool = _strip(name, portal)
    if not ((srv and any(srv == n for n, _ in names_of(portal))) or tool is not None):
        return Resolution(None, [], False, "not one of ours")
    if tool is None:
        tool = name.rsplit("__", 1)[-1]
    if tool != EXECUTE:
        return Resolution("portal", [Call(PORTAL, tool, inp, "portal")], True)
    calls, problems = read_script(str(inp.get("code") or ""), cat)
    return Resolution("portal", calls, not problems, "; ".join(problems))


def matches(calls, patterns) -> list[Call]:
    """The calls whose `server.tool` matches one of the patterns (fnmatch: `stackshot.update`, `gbrain.*`, `*.send_gmail_message`)."""
    pats = [patterns] if isinstance(patterns, str) else list(patterns or ())
    return [c for c in calls if c.known and any(fnmatch.fnmatchcase(c.name, p) for p in pats)]


# --------------------------------------------------------------------------------------------- the script reader
_CALL = re.compile(r"\s*\.\s*([A-Za-z_$][\w$]*)\s*\(")
_NUM = re.compile(r"-?(?:0[xX][0-9a-fA-F]+|\d+(?:\.\d*)?(?:[eE][+-]?\d+)?|\.\d+(?:[eE][+-]?\d+)?)")
_KW = re.compile(r"(?:true|false|null|undefined)(?![\w$])")
_IDENT = re.compile(r"[A-Za-z_$][\w$]*")
_BEFORE_REGEX = frozenset("return typeof instanceof in new delete void throw case do else await break continue debugger".split())  # `of`, `yield`: mask()
_EOL = "\n\r" + chr(0x2028) + chr(0x2029)     # JavaScript's line terminators
_LINE_END = re.compile("[" + _EOL + "]")
_GENERATOR = re.compile(r"\bfunction\s*\*|[{},;]\s*(?:(?:static|async)\s+)*\*\s*[\w$\[]")
_MAX_DEPTH = 64              # objects and arrays nested deeper than this in one call's args are not read
_MAX_NUMBER = 1000           # nor is a number written longer than this (Python refuses to print a huge int)
_CODE_POINT = re.compile(r"\{([0-9a-fA-F]+)\}")   # after the u of a \u{…} escape


def _line_end(s: str, i: int) -> int:
    """The index of the first line terminator at or after i, or len(s)."""
    m = _LINE_END.search(s, i)
    return m.start() if m else len(s)


def read_script(code: str, cat: dict) -> tuple[list[Call], list[str]]:
    """Every `codemode.<entry>_<tool>(<args>)` of a Code Mode script → ([Call], [what keeps it from being read with confidence]).

    Whether a `/` opens a regex literal is told by the token before it, which can be wrong. So the script is read twice,
    with and without regex literals: what only the second reading finds is returned as well, and is a problem."""
    entries = sorted(cat.get("servers") or {}, key=len, reverse=True)
    regexes: list[tuple[int, int]] = []
    html: list[int] = []
    masked, spans = mask(code, regexes, html=html)
    plain_masked, plain_spans = mask(code, regex_literals=False)
    # a comment to a script, operators to a module, and which of the two will run it is not known here
    problems: list[str] = ["an HTML-style comment"] if html else []
    for text, parts in ((masked, spans), (plain_masked, plain_spans)):
        if re.search(r"(?<![\w$.])(?:eval|Function)\s*\(", text) or re.search(r"\bnew\s+Function\b", text):
            problems.append("eval/Function")
        if any(re.search(r"(?<![\w$])codemode(?![\w$])", code[a:b]) for a, b in parts):
            problems.append("codemode inside a template literal")
    if any(re.search(r"(?<![\w$])codemode(?![\w$])", code[a:b]) for a, b in regexes):
        problems.append("codemode inside a regex literal")
    calls: list[Call] = []
    read: dict[int, Call | None] = {}        # where the first reading met `codemode`, and the call it read there
    for at, call, why in _codemode_uses(code, masked, entries):
        read[at] = call
        if call:
            calls.append(call)
        if why:
            problems.append(why)
    for at, call, why in _codemode_uses(code, plain_masked, entries):
        first = read.get(at)
        if at in read and (not call or (first and (not call.clean or call.args == first.args))):
            continue
        problems.append("codemode read differently without regex literals")
        if call:
            calls.append(call)
        if why:
            problems.append(why)
    return calls, list(dict.fromkeys(problems))


def _codemode_uses(code: str, masked: str, entries: list[str]):
    """(index, the Call read there or None, what is wrong with it or "") of every `codemode` in one reading's masked text."""
    pairs = closers(masked)
    for m in re.finditer(r"(?<![\w$.])codemode(?![\w$])", masked):
        mm = _CALL.match(masked, m.end())
        if not mm:
            yield m.start(), None, "codemode used other than as codemode.<name>(…)"
            continue
        ident = mm.group(1)
        open_at = mm.end() - 1
        close_at = pairs.get(open_at, -1)
        if close_at < 0:
            yield m.start(), None, f"codemode.{ident}: unbalanced call"
            continue
        args, clean, note = read_args(code, masked, pairs, open_at + 1, close_at)
        server, tool = split_entry(ident, entries)
        why = f"codemode.{ident}: unknown entry" if server is None else "" if clean else f"codemode.{ident}: {note}"
        yield m.start(), Call(server, tool, args, "portal", known=server is not None, clean=clean, note=note), why


def split_entry(ident: str, entries: list[str]) -> tuple[str | None, str]:
    for e in entries:
        if ident.startswith(e + "_") and len(ident) > len(e) + 1:
            return e, ident[len(e) + 1:]
    return None, ident


def mask(code: str, regexes: list | None = None, regex_literals: bool = True,
         html: list | None = None) -> tuple[str, list[tuple[int, int]]]:
    """The code with every string, template, regex literal and comment blanked (same length, line ends kept), so a scan
    sees only structure (a regex's two slashes become quotes); and the spans of the templates' outermost ${…} parts,
    which are blanked too. `regexes`, when given, gets the span of every regex literal. No recursion, and time grows
    with the code's length alone. Without `regex_literals` a `/` never opens one, a ${…} part has no comments and
    `<!--` and `-->` are operators: read_script()'s second reading. `html`, when given, gets where each HTML-style
    comment of the first reading starts."""
    out = list(code)
    n = len(code)
    spans: list[tuple[int, int]] = []
    heads: set[int] = set()                  # the ")" that closes an if/while/for/with head: a regex may follow it
    parens: list[str] = []                   # per open "(" of the code being read: the head's keyword, or ""
    generator = _GENERATOR.search(code) is not None
    dead: set[tuple[int, bool]] = set()      # (index, in a class) from which no `/` closes a regex on that line

    def blank(a, b):
        for k in range(a, min(b, n)):
            if out[k] not in _EOL:
                out[k] = " "

    def back(k):
        """The last index at or before k that holds code (comments are already blank), or -1."""
        while k >= 0 and out[k].isspace():
            k -= 1
        return k

    def line_start(i):
        """Only space and comments stand between the start of the line and i."""
        k = i - 1
        while k >= 0 and out[k] not in _EOL and out[k].isspace():
            k -= 1
        return k < 0 or out[k] in _EOL

    def word(k):
        """(the word that ends at k, whether it is a member name after a dot or a `#`, the index before it)."""
        j = k
        while j >= 0 and (out[j].isalnum() or out[j] in "_$"):
            j -= 1
        dot = back(j)
        return "".join(out[j + 1:k + 1]), dot >= 0 and out[dot] in ".#", dot

    def regex_may_start(i):
        """A `/` here opens a regex literal, not a division: told by what stands before it."""
        k = back(i - 1)
        if k < 0:
            return True
        p = out[k]
        if p == "." and out[k - 2:k] == [".", "."]:      # a spread: ...
            return True
        if p in "+-" and k and out[k - 1] == p:          # i++ / 2
            return False
        if p in "(,=:[!&|?{};+-*%<>~^/}":
            return True
        if p == ")":
            return k in heads
        w, member, before = word(k)
        if member:
            return False
        if w == "of":                                    # a name, but for `for (x of /a/.source)`
            return bool(parens) and parens[-1] == "for" and before >= 0 and (out[before].isalnum() or out[before] in "_$]}")
        if w == "yield":                                 # a name outside a generator
            return generator
        return w in _BEFORE_REGEX

    def regex_end(i):
        """The index of the `/` that closes a regex opened at i, or -1 (none on this line: it was no regex)."""
        j, in_class, seen = i + 1, False, []
        while j < n and code[j] not in _EOL and (j, in_class) not in dead:
            seen.append((j, in_class))
            c = code[j]
            if c == "\\":
                if _LINE_END.match(code, j + 1):         # a regex literal never goes over a line
                    break
                j += 2
                continue
            if c == "/" and not in_class:
                return j
            in_class = c != "]" and (in_class or c == "[")
            j += 1
        dead.update(seen)
        return -1

    def string_end(i, q):
        j = i + 1
        while j < n and code[j] != q and code[j] not in "\n\r":      # U+2028 and U+2029 may stand in a string
            if code[j] == "\\":                          # a CRLF after it is one line end
                j += 3 if code.startswith("\r\n", j + 1) else 2
            else:
                j += 1
        return j

    subs: list[tuple] = []                   # the open ${…}: where its `$` and its template start, the code around it
    template = -1                            # where the template whose text is being read starts, or -1 in code
    depth = i = 0
    while i < n:
        c = code[i]
        d = code[i + 1] if i + 1 < n else ""
        if template >= 0:
            if c == "\\":
                i += 2
            elif c == "`":
                if not subs:                 # an inner template goes with the outermost one, once
                    blank(template + 1, i)
                template = -1; i += 1
            elif c == "$" and d == "{":
                subs.append((i, template, depth, parens))
                template, depth, parens = -1, 0, []
                i += 2
            else:
                i += 1
        elif regex_literals and (code.startswith("<!--", i) or code.startswith("-->", i) and line_start(i)):
            if html is not None:
                html.append(i)
            j = _line_end(code, i)
            blank(i, j); i = j
        elif c == "/" and d == "/" and (regex_literals or not subs):
            j = _line_end(code, i)
            blank(i, j); i = j
        elif c == "/" and d == "*" and (regex_literals or not subs):
            j = code.find("*/", i + 2)
            j = n if j < 0 else j + 2
            blank(i, j); i = j
        elif c in "'\"":
            j = string_end(i, c)
            blank(i + 1, j); i = j + 1
        elif c == "`":
            template = i; i += 1
        elif c == "/" and regex_literals and regex_may_start(i) and (j := regex_end(i)) > 0:
            if regexes is not None:
                regexes.append((i, j + 1))
            out[i] = out[j] = '"'
            blank(i + 1, j); i = j + 1
        else:
            if c == "(":
                w, member, before = word(back(i - 1))
                if w == "await" and word(before)[0] == "for":
                    w = "for"
                parens.append(w if w in ("if", "while", "for", "with") and not member else "")
            elif c == ")" and parens and parens.pop():
                heads.add(i)
            elif subs and c == "{":
                depth += 1
            elif subs and c == "}":
                if depth:
                    depth -= 1
                else:
                    start, template, depth, parens = subs.pop()
                    if not subs:
                        spans.append((start, i + 1))
            i += 1
    if subs:                                 # left open: blank to the end, from the outermost template
        spans.append((subs[0][0], n))
        template = subs[0][1]
    if template >= 0:
        blank(template + 1, n)
    return "".join(out), spans


def closers(masked: str) -> dict[int, int]:
    """{index of an opening bracket: index of the one closing it} in masked text (strings blanked); an open one has none."""
    stack: list[int] = []
    pairs: dict[int, int] = {}
    for k, ch in enumerate(masked):
        if ch in "([{":
            stack.append(k)
        elif ch in ")]}" and stack:
            pairs[stack.pop()] = k
    return pairs


def read_args(code: str, masked: str, pairs: dict[int, int], start: int, end: int) -> tuple[dict, bool, str]:
    """(args, clean, note) of code[start:end], the text between a call's parentheses: a tool's input is its first
    argument, an object. `masked` and `pairs` are mask()'s and closers()'s of the whole code."""
    p = _Lit(code, masked, pairs, start, end)
    p.ws()
    if p.at_end():
        return {}, True, ""
    if p.peek() != "{":
        return {}, False, "the argument is not an object literal"
    args, clean, note = p.obj()
    if p.bad_escape:
        return args, False, "; ".join(filter(None, (note, "a bad \\u{…} escape")))
    return args, clean, note


class _Lit:
    """A reader of a JavaScript literal: objects, arrays, strings, numbers, keywords; anything else is DYNAMIC.
    Values are read from the source `s`; where an expression or a template ends is read from its masked text `m`."""

    def __init__(self, s: str, masked: str, pairs: dict[int, int], start: int, end: int):
        self.s, self.m, self.pairs, self.i, self.n = s, masked, pairs, start, end
        self.depth = 0
        self.bad_escape = False

    def peek(self) -> str:
        return self.s[self.i] if self.i < self.n else ""

    def at_end(self) -> bool:
        return self.i >= self.n

    def ws(self):
        while self.i < self.n:
            c = self.s[self.i]
            if c in " \t\v\f" or c in _EOL:
                self.i += 1
            elif self.s.startswith(("//", "<!--"), self.i):
                self.i = _line_end(self.s, self.i)
            elif self.s.startswith("/*", self.i):
                j = self.s.find("*/", self.i + 2)
                self.i = self.n if j < 0 else j + 2
            else:
                break

    def obj(self) -> tuple[dict, bool, str]:
        self.i += 1                                   # past {
        out: dict = {}
        clean, notes = True, []
        while True:
            self.ws()
            if self.at_end():
                return out, False, "unterminated object"
            c = self.peek()
            if c == "}":
                self.i += 1
                break
            if c in ")]":                             # skip_expr() stops here and never moves past it
                return out, False, "unbalanced bracket"
            if c == ",":
                self.i += 1
                continue
            if self.s.startswith("...", self.i):
                clean = False; notes.append("a spread")
                self.i += 3; self.skip_expr()
                continue
            if c == "[":
                clean = False; notes.append("a computed key")
                self.i += 1; self.skip_expr()
                if self.peek() == "]":
                    self.i += 1
                self.ws()
                if self.peek() == ":":
                    self.i += 1; self.value()
                else:
                    self.skip_expr()
                continue
            key = self.key()
            if key is None:
                clean = False; notes.append("an unreadable member")
                self.skip_expr()
                continue
            self.ws()
            c = self.peek()
            if c == ":":
                self.i += 1
                v, vclean, vnote = self.value()
                out[key] = v
                if not vclean:
                    clean = False; notes.append(vnote)
            elif c in (",", "}"):                     # shorthand {id}: the key is plain, the value a variable
                out[key] = DYNAMIC
            else:                                     # a method, async x(){}, get x(){} …
                clean = False; notes.append("a method or an unreadable member")
                self.skip_expr()
        return out, clean, "; ".join(dict.fromkeys(notes))

    def arr(self) -> tuple[list, bool, str]:
        self.i += 1                                   # past [
        out: list = []
        clean, notes = True, []
        while True:
            self.ws()
            if self.at_end():
                return out, False, "unterminated array"
            c = self.peek()
            if c == "]":
                self.i += 1
                break
            if c in ")}":                             # skip_expr() stops here and never moves past it
                return out, False, "unbalanced bracket"
            if c == ",":
                self.i += 1
                continue
            if self.s.startswith("...", self.i):
                clean = False; notes.append("a spread")
                self.i += 3; self.skip_expr()
                continue
            v, vclean, vnote = self.value()
            out.append(v)
            if not vclean:
                clean = False; notes.append(vnote)
        return out, clean, "; ".join(dict.fromkeys(notes))

    def key(self) -> str | None:
        c = self.peek()
        if c in ("'", '"'):
            return self.string()
        m = _IDENT.match(self.s, self.i, self.n) or _NUM.match(self.s, self.i, self.n)
        if m:
            self.i = m.end()
            return m.group(0)
        return None

    def value(self) -> tuple[object, bool, str]:
        """One value: a literal when it stands alone, else the whole expression skipped and DYNAMIC."""
        self.ws()
        start = self.i
        c = self.peek()
        val, clean, note, lit = DYNAMIC, True, "", True
        if c in ("{", "["):
            if self.depth >= _MAX_DEPTH:
                self.skip_expr()
                return DYNAMIC, False, "nested too deep"
            self.depth += 1
            val, clean, note = self.obj() if c == "{" else self.arr()
            self.depth -= 1
        elif c in ("'", '"'):
            val = self.string()
        elif c == "`":
            txt, interp = self.template()
            val = DYNAMIC if interp else txt
        elif (m := _NUM.match(self.s, self.i, self.n)):
            self.i = m.end(); val = _num(m.group(0))
        elif (m := _KW.match(self.s, self.i, self.n)):
            self.i = m.end(); val = {"true": True, "false": False}.get(m.group(0))
        else:
            lit = False
        if lit:
            self.ws()
            if self.peek() in ("", ",", "}", "]", ")"):
                return val, clean, note
        self.i = start                                # `"a" + b`, `x ? 1 : 2`, `[1].map(f)`, a call, a variable …
        self.skip_expr()
        return DYNAMIC, True, ""

    def string(self) -> str:
        q = self.s[self.i]
        self.i += 1
        out = []
        while self.i < self.n:
            c = self.s[self.i]
            if c == q:
                self.i += 1
                return "".join(out)
            if c in "\n\r":
                break
            if c == "\\" and self.i + 1 < self.n:
                self.i += 1
                e = self.s[self.i]
                simple = {"n": "\n", "t": "\t", "r": "\r", "b": "\b", "f": "\f", "v": "\v", "0": "\0"}
                if e in _EOL:                         # a line continuation adds nothing
                    self.i += 2 if self.s.startswith("\r\n", self.i) else 1
                elif e in simple:
                    out.append(simple[e]); self.i += 1
                elif e == "x" and re.match(r"[0-9a-fA-F]{2}", self.s[self.i + 1:self.i + 3]):
                    out.append(chr(int(self.s[self.i + 1:self.i + 3], 16))); self.i += 3
                elif e == "u" and self.s[self.i + 1:self.i + 2] == "{":
                    m = _CODE_POINT.match(self.s, self.i + 1)
                    if m and int(m.group(1), 16) <= 0x10FFFF:
                        out.append(chr(int(m.group(1), 16))); self.i = m.end()
                    else:
                        self.bad_escape = True
                        out.append(e); self.i += 1
                elif e == "u" and re.match(r"[0-9a-fA-F]{4}", self.s[self.i + 1:self.i + 5]):
                    out.append(chr(int(self.s[self.i + 1:self.i + 5], 16))); self.i += 5
                else:
                    out.append(e); self.i += 1
                continue
            out.append(c); self.i += 1
        return "".join(out)                           # unterminated: what was read

    def template(self) -> tuple[str, bool]:
        """→ (text, has ${…}); self.i past the closing backtick."""
        end = self.m.find("`", self.i + 1, self.n)    # what stands between is blank in the masked text
        end = self.n if end < 0 else end
        out, interp, k = [], False, self.i + 1
        while k < end:
            if self.s[k] == "\\" and k + 1 < end:
                out.append(self.s[k + 1]); k += 2
                continue
            interp = interp or self.s.startswith("${", k)
            out.append(self.s[k]); k += 1
        self.i = min(end + 1, self.n)
        return "".join(out), interp

    def skip_expr(self):
        """Past an expression: up to a `,` or a closing bracket outside its own brackets (not consumed)."""
        while self.i < self.n:
            c = self.m[self.i]
            if c in "([{":
                self.i = self.pairs.get(self.i, self.n)    # over the whole group; a bracket left open ends the read
            elif c in ")]},":
                return
            self.i += 1


def _num(txt: str):
    if len(txt) > _MAX_NUMBER:
        return DYNAMIC
    t = txt.lower()
    if t.startswith(("0x", "-0x")):
        return int(txt, 16)
    return float(txt) if any(ch in t for ch in ".e") else int(txt)


# --------------------------------------------------------------------------------------------------------- build
def cf_get(path: str, token: str):
    req = urllib.request.Request(CF_API + path, headers={"Authorization": "Bearer " + token, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            d = json.load(r)
    except urllib.error.HTTPError as e:
        raise SystemExit(f"connectors: Cloudflare {path}: HTTP {e.code}")
    except Exception as e:
        raise SystemExit(f"connectors: Cloudflare {path}: {type(e).__name__}")
    if not d.get("success"):
        errs = d.get("errors") or []
        raise SystemExit(f"connectors: Cloudflare {path}: " + (str(errs[0].get("message") or errs[0])[:160] if errs else "not successful"))
    return d.get("result")


def cli_connectors() -> tuple[dict[str, list[str]], str]:
    """{upstream host: [connector names, the primary first]} from `claude mcp list` (the CLI's own list, claude.ai connectors
    included), and why it could not be read ("" when it could). It runs in a fresh empty directory, never the caller's: a
    server local to the caller's folder with a claude.ai connector's URL would hide that connector (local config wins), so
    the primary name would depend on where the build ran. Of a host's names the `claude.ai ` one is the primary,
    then the order printed."""
    exe = shutil.which("claude") or os.path.expanduser("~/.local/bin/claude")
    if not os.path.exists(exe):
        return {}, "claude not found"
    try:
        with tempfile.TemporaryDirectory(prefix="stackshot-mcp-list-") as cwd:
            r = subprocess.run([exe, "mcp", "list"], capture_output=True, text=True, timeout=240, stdin=subprocess.DEVNULL,
                               cwd=cwd, env={**os.environ, "NO_COLOR": "1"})
    except Exception as e:
        return {}, f"claude mcp list: {type(e).__name__}"
    seen: dict[str, list[str]] = {}
    for ln in re.sub(r"\x1b\[[0-9;]*m", "", r.stdout).splitlines():
        m = re.match(r"^(\S.*?):\s+(https?://\S+)", ln.strip())
        if m and m.group(1) not in seen.setdefault(host_of(m.group(2)), []):
            seen[host_of(m.group(2))].append(m.group(1))
    out = {h: sorted(ns, key=lambda n: (not n.startswith("claude.ai "), ns.index(n))) for h, ns in seen.items()}
    return out, ("" if out else f"claude mcp list printed no connector (exit {r.returncode})")


def config_connectors(path: str | None = None) -> tuple[dict[str, set[str]], str]:
    """{upstream host: {server names}} of every MCP server with a URL (http, sse) in the CLI's config (~/.claude.json): the
    user scope's "mcpServers" and every project's; and why it could not be read ("" when it could). The source of aliases:
    a server configured again under a second name, in some folder, is still the same server."""
    try:
        with open(os.path.expanduser(path or CLAUDE_JSON), encoding="utf-8") as f:
            d = json.load(f)
    except FileNotFoundError:
        return {}, "~/.claude.json not found"
    except Exception as e:
        return {}, f"~/.claude.json: {type(e).__name__}"
    if not isinstance(d, dict):
        return {}, "~/.claude.json: not an object"
    projects = d.get("projects") if isinstance(d.get("projects"), dict) else {}
    tables = [d.get("mcpServers")] + [p.get("mcpServers") for _, p in sorted(projects.items()) if isinstance(p, dict)]
    out: dict[str, set[str]] = {}
    for t in tables:
        if not isinstance(t, dict):
            continue
        for name, v in t.items():
            url = v.get("url") if isinstance(v, dict) else None
            if isinstance(url, str) and url.strip() and host_of(url):
                out.setdefault(host_of(url), set()).add(str(name))
    return out, ""


def _names_for(host: str, old: dict, direct: dict, cfg: dict, cfg_err: str, cli_err: str = "") -> tuple[str | None, list[dict]]:
    """(primary, aliases) of one upstream host: the primary from the CLI list (else the previous catalog's), the aliases every
    other name the CLI list printed or ~/.claude.json holds. When either source could not be read, the previous catalog's
    aliases are kept as well, so a failed read never drops a name the hooks match on; the next full read settles them."""
    listed = direct.get(host) or []
    primary = listed[0] if listed else (old.get("connector") or None)
    more = set(listed)
    if cfg_err or cli_err:
        more |= {n for n, _ in names_of(old)[1:]}
    if not cfg_err:
        more |= cfg.get(host, set())
    more.discard(primary)
    return primary, [{"connector": n, "prefix": prefix_of(n)} for n in sorted(more)]


def build(quiet: bool = False) -> str:
    """Regenerate the catalog from the portal and the CLI; write it when it changed; commit it when configured. → the summary."""
    acct = _cfg.PORTAL_ACCOUNT_ID.value()
    if not acct:
        raise SystemExit("connectors: [portal] account_id is empty; nothing to build")
    with open(_cfg.path("portal", "token_file"), encoding="utf-8") as f:
        token = f.read().strip()
    sid = _cfg.PORTAL_SERVER_ID.value()
    portals = cf_get(f"/accounts/{acct}/access/ai-controls/mcp/portals", token) or []
    mine = [p for p in portals if isinstance(p, dict) and any(isinstance(s, dict) and s.get("id") == sid for s in p.get("servers") or [])]
    if not mine:
        raise SystemExit(f"connectors: no portal of account {acct[:4]}… carries the entry {sid!r}")
    direct, cli_err = cli_connectors()
    cfg, cfg_err = config_connectors()
    path = catalog_path()
    checkout = _checkout_of(path) if _cfg.PORTAL_CATALOG_COMMIT.value() else None
    # with catalog_commit the pushed catalog is the previous one: the checkout's copy waits for that checkout's next update
    old = (_published(*checkout) if checkout else None) or _read_catalog() or {}
    old_servers = old.get("servers") or {}
    servers: dict = {}
    for p in mine:
        for s in p.get("servers") or []:
            if not isinstance(s, dict) or not s.get("id"):
                continue
            host = host_of(s.get("hostname") or "")
            name, aliases = _names_for(host, old_servers.get(s["id"]) or {}, direct, cfg, cfg_err, cli_err)
            tools = {}
            for t in s.get("tools") or []:
                if isinstance(t, dict) and t.get("name"):
                    tools[str(t["name"])] = {"read_only": bool((t.get("annotations") or {}).get("readOnlyHint"))}
            servers[s["id"]] = {"name": s.get("name"), "url": s.get("hostname"), "auth": s.get("auth_type"),
                                "connector": name, "prefix": prefix_of(name) if name else "", "aliases": aliases, "tools": tools}
    p0 = mine[0]
    phost = host_of(p0.get("hostname") or "")
    pname, paliases = _names_for(phost, old.get("portal") or {}, direct, cfg, cfg_err, cli_err)
    cat = {
        "generated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "note": "generated by connectors.py build (stackshot); never edited by hand",
        "instance": sid,
        "sources": {"portal": "Cloudflare MCP portals API, portal " + ", ".join(str(p.get("id")) for p in mine),
                    "direct": "claude mcp list" if not cli_err else f"kept from the previous catalog ({cli_err})",
                    "aliases": "claude mcp list and ~/.claude.json" if not cfg_err else f"claude mcp list and the previous catalog ({cfg_err})"},
        "portal": {"id": p0.get("id"), "name": p0.get("name"), "url": p0.get("hostname"), "connector": pname,
                   "prefix": prefix_of(pname) if pname else "", "aliases": paliases},
        "servers": servers,
    }
    if checkout:
        state = commit(*checkout, cat, f"connectors: catalog regenerated by portal-sync ({len(servers)} servers)")
    elif _same(_read_json(path), cat):
        state = "unchanged"
    else:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        _write(path + ".tmp", cat)
        os.replace(path + ".tmp", path)
        state = "written; not in a git checkout" if _cfg.PORTAL_CATALOG_COMMIT.value() else "written"
    missing = [k for k, v in servers.items() if not v["connector"]]
    n_alias = sum(len(v["aliases"]) for v in servers.values()) + len(paliases)
    summary = (f"connectors: {len(servers)} servers (" + ", ".join(f"{k} {len(v['tools'])}" for k, v in sorted(servers.items())) + ")"
               + (f", no direct name for {', '.join(missing)}" if missing else "") + (f" [{cli_err}]" if cli_err else "")
               + (f", {n_alias} alias{'es' if n_alias != 1 else ''}" if n_alias else "") + (f" [{cfg_err}]" if cfg_err else "")
               + f", portal {pname!r} → {path} ({state})")
    if not quiet:
        print(summary)
    return summary


def _read_json(path: str):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def _write(path: str, cat: dict) -> None:
    with open(path, "w", encoding="utf-8") as f:
        f.write(json.dumps(cat, indent=1, sort_keys=True, ensure_ascii=False) + "\n")


def _same(had, cat: dict) -> bool:
    """Whether `had` says what `cat` says: the build time apart."""
    return isinstance(had, dict) and {k: v for k, v in had.items() if k != "generated"} == {k: v for k, v in cat.items() if k != "generated"}


def _git(where: str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", where, *args], capture_output=True, encoding="utf-8", errors="replace")


def _why(r: subprocess.CompletedProcess) -> str:
    return (r.stderr.strip() or r.stdout.strip())[:160]


def _checkout_of(path: str) -> tuple[str, str] | None:
    """(root, path within it) of the git checkout that holds `path`, whose folders need not exist yet; None outside one."""
    full = os.path.join(os.path.realpath(os.path.dirname(os.path.abspath(path))), os.path.basename(path))
    d = os.path.dirname(full)
    while not os.path.isdir(d) and d != os.path.dirname(d):
        d = os.path.dirname(d)
    top = _git(d, "rev-parse", "--show-toplevel")
    if top.returncode != 0:
        return None
    root = os.path.realpath(top.stdout.strip())
    return root, os.path.relpath(full, root)


def _fetch(root: str) -> tuple[str, str, str]:
    """(branch, its commit on origin as fetched now, why not). Only the remote-tracking ref of the checkout moves."""
    branch = _git(root, "symbolic-ref", "-q", "--short", "HEAD").stdout.strip()
    if not branch:
        return "", "", "the checkout is not on a branch"
    r = _git(root, "fetch", "-q", "origin", f"+refs/heads/{branch}:refs/remotes/origin/{branch}")
    if r.returncode != 0:
        return branch, "", "git fetch failed: " + _why(r)
    return branch, _git(root, "rev-parse", f"refs/remotes/origin/{branch}").stdout.strip(), ""


def _at(root: str, sha: str, rel: str) -> dict | None:
    """The catalog as commit `sha` holds it."""
    r = _git(root, "show", f"{sha}:{rel}")
    try:
        d = json.loads(r.stdout) if r.returncode == 0 else None
    except ValueError:
        return None
    return d if isinstance(d, dict) and isinstance(d.get("servers"), dict) else None


def _published(root: str, rel: str) -> dict | None:
    _, sha, err = _fetch(root)
    return None if err else _at(root, sha, rel)


@contextlib.contextmanager
def _worktree(root: str, sha: str):
    """A temporary worktree of `root` at `sha` → (its path, why it could not be made); removed on the way out."""
    with tempfile.TemporaryDirectory(prefix="stackshot-catalog-") as tmp:
        wt = os.path.join(tmp, "tree")
        try:
            r = _git(root, "-c", "core.hooksPath=/dev/null", "worktree", "add", "-q", "--detach", wt, sha)
            yield wt, "" if r.returncode == 0 else "git worktree add failed: " + _why(r)
        finally:
            _git(root, "worktree", "remove", "--force", wt)


def commit(root: str, rel: str, cat: dict, message: str) -> str:
    """Commit and push the catalog as `rel` of the checkout `root`, without touching that checkout's HEAD, index or files:
    the commit is made in a temporary worktree on the freshly fetched branch, and made again there when the branch moved
    before the push. → one short phrase."""
    tried, refused = "", ""
    for _ in range(PUSH_TRIES):
        branch, sha, err = _fetch(root)
        if err:
            return "not committed: " + err
        if _same(_at(root, sha, rel), cat):
            return "unchanged"
        if sha == tried:               # the branch did not move, so the same push would be refused again
            break
        tried = sha
        with _worktree(root, sha) as (wt, err):
            if err:
                return err
            os.makedirs(os.path.dirname(os.path.join(wt, rel)), exist_ok=True)
            _write(os.path.join(wt, rel), cat)
            r = _git(wt, "add", "--", rel)
            if r.returncode != 0:
                return "git add failed: " + _why(r)
            r = _git(wt, "commit", "-q", "-m", message)
            if r.returncode != 0:
                return "git commit failed: " + _why(r)
            r = _git(wt, "push", "-q", "origin", f"HEAD:refs/heads/{branch}")
            if r.returncode == 0:
                return "committed and pushed"
            refused = _why(r)
    return f"not pushed (the next build retries): {refused}"


# ----------------------------------------------------------------------------------------------------------- CLI
def main(argv: list[str] | None = None) -> int:
    a = sys.argv[1:] if argv is None else argv
    if a[:1] == ["build"]:
        build(quiet="--quiet" in a)
        return 0
    if a == ["resolve"]:
        ev = json.load(sys.stdin)
        res = resolve(ev.get("tool_name"), ev.get("tool_input"), ev.get("mcp_server"))
        print(json.dumps(res.to_json() if res else None, ensure_ascii=False, indent=1))
        return 0
    if a[:1] == ["prefix"] and len(a) == 2:
        cat = load_catalog() or {}
        pre = ((cat.get("servers") or {}).get(a[1]) or {}).get("prefix") or ((cat.get("portal") or {}).get("prefix") if a[1] == PORTAL else "")
        if not pre:
            return 1
        print(pre)
        return 0
    if a[:1] == ["prefixes"] and len(a) == 2:
        cat = load_catalog() or {}
        entry = (cat.get("servers") or {}).get(a[1]) or ((cat.get("portal") or {}) if a[1] == PORTAL else {})
        pres = [p for _, p in names_of(entry) if p]
        if not pres:
            return 1
        print("\n".join(dict.fromkeys(pres)))
        return 0
    if a == ["servers"]:
        cat = load_catalog() or {}
        for k in sorted(cat.get("servers") or {}):
            print(k)
        return 0 if cat else 1
    sys.exit("usage: connectors.py build [--quiet] | resolve < hook.json | prefix <server> | prefixes <server> | servers")


if __name__ == "__main__":
    sys.exit(main())
