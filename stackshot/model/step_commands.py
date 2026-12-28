"""step_commands.py — the step of a your-step item as a numbered list with commands to copy, and the write guards that keep the commands in the step (a step says where a command runs, its shell commands default to PowerShell on a Windows machine with no ssh, they sit in a code block with a copy button
in the step rather than the description, and the steps are a numbered list, not bullets).

The step (metadata.step, states.py) is one line, or, when it has a numbered line (`1.` or `1)` at the start of a line) or a fenced block, a few lines kept as written. parse() reads it into the
parts the item page and the home row draw: plain lines, an ordered list whose items hold their commands, and a command block standing alone. A command is a backticked span with a space in it that reads as one (_is_span_command: a flag, a NAME=value, a path separator, a cmdlet or a known command name first; a label such as `Open Settings` or `read only`, and a lone word, stay inline) or a fenced ``` block; a value he is told to paste (a URL, an address, a path, a pasted token, or a name or message with spaces that he is told to paste, type or send, span_kind) is drawn the same way, with no place to run it, and a name to click (`sala gate` after "click the client named") stays inline; each box is drawn in a code block with a Copy button.

The step is a ONE-LINE SUMMARY of what he does, and what he runs
goes inside the "<owner>:" line of next of the step that runs it, which his Your step block draws in full with their copy boxes (render.step_nexts_html). A step that carries a command (a backticked span that looks like a shell command,
a `! ` line, a fenced block) is refused, and the refusal says to put the command inside the "<owner>:" line of next of the step that runs it. The check on those next lines (where a command runs, the ssh form) is another build's
(the builder's, model_guards): command_problem below, the check the step used to get, is the one it reuses (`where="next line"`). It also still judges a step stored with a command before this rule,
on a write that leaves the step alone (`problem`); a write that sets the step is judged by step_carries_command instead.

The write guards (`problem`) judge an item a write leaves in state your-step with the owner as the mover, in this order, and give one line that names the field and the fix. One more guard reaches
every item that is his to move (he is its mover, or its state is your-step or your-call, stored or derived, or its needs hold his decision, "Description becomes Background, never steps"): its description holds no numbered line (`1.`, `2)`)
and no `! ` line outside a fenced block (judged on what the write adds); an agent's own items keep their ordinary multi-step descriptions.
  1. description  a shell command in the description (a fenced block with one in it, or a backticked span that looks like a shell command: a known command word or a path, then arguments): it goes in step
  4. step         the step points elsewhere ("in the description", "see below", "see description"): the step says what he does, in one line
  3. step         a step stored with a command before an earlier change, on a write that leaves it alone: a command that is bash for the host (sala, systemctl, python3, ./x, ~/x, $(…) …) without `ssh -t <host> '<command>'`
  2. step         …or a command and no word that says where it runs: PowerShell or Windows (his machine, the default); "a terminal on the host" is not a place
  0. step / next  a `! ` line (or a backticked `! cmd`) is refused first, in a step and in a "<owner>:" line of next, whatever else it says: the board takes no pane form, the command is "In PowerShell:" `ssh -t <host> '<command>'` (or, with [steps] owner_shell = "sala-shell", as typed in sala's Shell)
  2b. step        a step a write SETS that carries a command: it goes in a "<owner>:" line of next, with the place it runs; the step is a one-line summary that says so
Where he runs a command is [steps] owner_shell (shell_mode): "powershell" (the rules above), "sala-shell" (a command is bash as typed in sala's Shell, which runs on [steps] bash_host, or `ssh <host> '<command>'` for another
machine: no place is asked for, and a PowerShell or Windows-only command outside ssh is refused: windows_only), or "" (no place asked). In sala's Shell a command that is no ssh hop runs on the bash_host, so its box says
"Runs on <bash_host>" and an ssh hop's says "<bash_host> \u2192 <target>" (runs_on); and a step whose text names another machine of the fleet (a whole word) while no command of it is an ssh hop to a machine
it names is refused, with the hop form to use (other_machine_problem): `claude auth login` under "on host-x" would sign in on the bash_host. The machines are those of the fleet's machine list (core/machine_names.py), never the bash host.
The other way to say it: `Type at <host>:` before the command (a command typed at that machine's own console) is accepted, and its box says "Type at <host>" with no shell link (runs_on `context`).
Pure functions of a text and an item: no server import, so the server, the renderer and the guard share one copy."""
from __future__ import annotations

import re
import textwrap
from dataclasses import dataclass, field
from typing import Any, Callable

from stackshot.core import members as _members
from stackshot.core import config as _cfg
from stackshot.core import machine_names as _machine_names
from stackshot.model import draft as _draft
from stackshot.model import josa as _josa
from stackshot.model.line_forms import FENCE_RX, NUM_RX, lines_of, structured
from stackshot.model import model as _model
from stackshot.model.item import is_completed, meta_of
from stackshot.core.text import one_line

SUB_RX = re.compile(r"^[ \t]*(?:[-*+\u2022]|\d{1,3}[.)])[ \t]+(\S.*)$")      # a bullet or a numbered line, the marker off in group 1: under an item (more indented than it) it is a sub-item
SHELL_TAGS = frozenset("sh bash shell powershell pwsh console".split())      # a fence in a description holds commands only when tagged so; an untagged one holds pasted output
SPAN_RX = re.compile(r"`([^`\n]+)`")


# ------------------------------------------------------------------------------------------------------------ reading a step
@dataclass
class Item:
    """One numbered line: its text (command spans still in it), the fenced blocks under it and its sub-items (the bullets or numbers indented under it, one level: a line under a sub-item reads as one of them)."""
    text: str
    fences: list[str] = field(default_factory=list)
    subs: list["Item"] = field(default_factory=list)

    def all(self) -> list["Item"]:
        """The item and its sub-items, in order: what a reader of every command or every word of the item walks."""
        return [self, *self.subs]


@dataclass
class Part:
    """kind "text": one plain line (text); "ol": a numbered list (items, first number in start); "cmd": a fenced block standing alone (text)."""
    kind: str
    text: str = ""
    items: list[Item] = field(default_factory=list)
    start: int = 1


def _fence_body(lines: list[str], i: int) -> tuple[str, int]:
    """(the block's text, the index after its closing fence) for the fence opened on lines[i]; an unclosed fence runs to the end."""
    m = FENCE_RX.match(lines[i])
    ch, n = m.group(1)[0], len(m.group(1))
    body: list[str] = []
    j = i + 1
    while j < len(lines):
        s = lines[j].strip()
        if s and set(s) == {ch} and len(s) >= n:
            return textwrap.dedent("\n".join(body)).strip("\n"), j + 1
        body.append(lines[j].rstrip())
        j += 1
    return textwrap.dedent("\n".join(body)).strip("\n"), j


def _indent(ln: str) -> int:
    return len(ln.expandtabs(4)) - len(ln.expandtabs(4).lstrip(" "))


def parse(text: Any) -> list[Part]:
    """The step as parts. A numbered line opens an item (consecutive ones make one list); a bullet or a numbered line indented under an item (more than the item's own line) is a sub-item of it, and a line
    under a sub-item that is neither goes on that sub-item's text; any other indented line after an item goes on its text; a fenced block right after an item belongs to it (to its last sub-item when it is indented
    under one), any other fenced block stands alone; a plain line that is not indented is a text part and ends the list. Blank lines are skipped."""
    lines = lines_of(text)
    parts: list[Part] = []
    cur: Item | None = None
    cur_at = 0                 # the indent of the numbered line that opened `cur`: a marker line indented more than that is under it
    i = 0
    while i < len(lines):
        ln = lines[i]
        if FENCE_RX.match(ln):
            at = _indent(ln)
            body, i = _fence_body(lines, i)
            if body.strip():
                if cur is not None:
                    (cur.subs[-1] if cur.subs and at > cur_at else cur).fences.append(body)
                else:
                    parts.append(Part("cmd", body))
            continue
        i += 1
        if not ln.strip():
            continue
        sub = SUB_RX.match(ln) if cur is not None and _indent(ln) > cur_at else None
        m = None if sub else NUM_RX.match(ln)
        if sub:
            cur.subs.append(Item(sub.group(1).strip()))
        elif m:
            cur = Item(m.group(2).strip())
            cur_at = _indent(ln)
            if parts and parts[-1].kind == "ol":
                parts[-1].items.append(cur)
            else:
                parts.append(Part("ol", items=[cur], start=int(m.group(1))))
        elif cur is not None and ln[:1] in (" ", "\t"):
            (cur.subs[-1] if cur.subs else cur).text += " " + ln.strip()
        else:
            parts.append(Part("text", ln.strip()))
            cur = None
    return parts


_SEP_ONLY = re.compile(r"^[\s,;:.&+/-]*(?:\b(?:and|then|or)\b[\s,;:.&+/-]*)*$", re.I)


_PS_VERBS = "Get Set New Remove Add Invoke ConvertTo ConvertFrom Select Where Start Stop Test Write Read Out Import Export Copy Move Clear Enable Disable Install Update Find Format Measure Sort Join Split Resolve Register Unregister Restart Wait Compare Show Hide Enter Exit Push Rename Reset Restore Suspend Resume Connect Disconnect Receive Grant Revoke Debug".split()
_PS_NAME_RX = re.compile(r"^(?:" + "|".join(_PS_VERBS) + r")-[A-Z][A-Za-z]+$")      # a cmdlet: a PowerShell verb, a dash, a noun (Get-Item, ConvertTo-SecureString); Sign-In and Pop-Up are no cmdlet
_PATH_TOK_RX = re.compile(r"^(?:/[^\s/]{2}|\.{1,2}/|~/|[A-Za-z]:[\\/]|\.\\)|\\")      # a path: a leading /, ./, ../, ~/, a drive letter, or a backslash in it; a lone `/` between words is none
_DOTTED_PATH_RX = re.compile(r"^[\w.-]+(?:/[\w.-]+)+$")                         # name/parts that include a dot or an extension (docs/readme.md); Windows 10/11 and and/or are not
_ASSIGN_RX = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=[^\s<>]")      # NAME=value with a real value: not `Description=`, not `FORCE=<six hex>`
_SUBCMD_TOOLS = frozenset("git docker npm python python3 pip pip3 uv kubectl systemctl".split())      # a capitalised one of these with one lowercase word after it (`Git status`) is a command; `Python 3.12` and `Docker Desktop` are not


_MAKE_NOT_TARGET = frozenset("a an the it its up sure sense room way this that them time progress changes use do amends friends".split())      # `make sure`, `make it`: English, not a target
_GO_SUBCOMMANDS = frozenset("build run test mod get vet fmt install generate clean list env version work tool".split())


def tool_subcommand(low: str, rest: list[str]) -> bool:
    """`make <target>` and `go <subcommand>`, in lowercase, with exactly one lowercase word after: a command (`make deploy`, `go build`); `make sure`, `go home` and `make it` are English. Both ways of reading
    a span (_is_span_command, looks_like_command) use this one rule."""
    if len(rest) != 1 or not (rest[0].isalpha() and rest[0].islower()):
        return False
    return (low == "make" and rest[0] not in _MAKE_NOT_TARGET) or (low == "go" and rest[0] in _GO_SUBCOMMANDS)


def _path_tok(t: str) -> bool:
    return bool(_PATH_TOK_RX.search(t)) or ("." in t and bool(_DOTTED_PATH_RX.match(t)) and not _VERSION_RX.match(t))


def _file_tok(t: str) -> bool:
    return bool(re.match(r"^[\w-]+\.[A-Za-z0-9]{1,5}$", t)) and not _VERSION_RX.match(t)      # script.py, data.csv: a file, not 3.12


def _reads_as_command(toks: list[str], fenced: bool = False, lenient: bool = False) -> bool:
    """The one rule that says whether the words (a prompt and an environment prefix already off) are a shell command or a label, for the span a row draws (_is_span_command) and for the step and description
    guards (looks_like_command), so the two cannot read one span two ways. A command: a flag (-x, --long, /x, $var, a ./ or ~/ path) or a `NAME=value` word after the first word; a path token (a leading
    /xx, ./, ../, ~/, a drive letter, a backslash, or name/parts with a dot such as docs/readme.md: not a bare `/` between words, and/or or Windows 10/11; not after an all-capital word such as GET, POST or FAIL); a cmdlet first word
    (a PowerShell verb, a dash, a noun: ConvertTo-SecureString; Sign-In and Pop-Up are not) or one that starts with $ or &; a known command name in lowercase; a capitalised known name with a flag, a file
    (script.py) or, for one of _SUBCMD_TOOLS, one lowercase word after it (`Git status`, not `Export data`, `Python 3.12` or `Docker Desktop`); a word that is also English (AMBIGUOUS: go, make, find,
    sort, ...) only with an argument-shaped token after it, or, in lowercase, make <target> and go <subcommand>. Anything else (Open Settings, read only, a value to check, a lone word in a sentence) is a
    label. `fenced`: a line of a fenced block, where a lone word counts. `lenient` (the home row's span, which has always drawn a lowercase tool of its own with a flag as a command, never the guards): a
    lowercase first word that no list knows still counts with a flag, an assignment or a path after it; the guards leave such a word to the checks of where the command runs."""
    if not toks:
        return False
    w, rest = toks[0], toks[1:]
    multi = bool(rest)
    low = w.lower()
    shaped = (lenient or w[:1].isupper() or low in COMMAND_WORDS or low in AMBIGUOUS or w.startswith(("./", "~/", "/", "../", ".\\")) or _PS_NAME_RX.match(w) or w.startswith(("$", "&")))
    if shaped and (flagshaped(rest) or any(_ASSIGN_RX.match(t) for t in rest)):
        return True
    if (multi or fenced) and (w.startswith(("./", "~/", "/", "../", ".\\")) or re.match(r"^[A-Za-z]:\\", w)):
        return True      # a path with arguments after it, or alone in a fenced block
    if shaped and multi and not w.isupper() and any(_path_tok(t) for t in (toks if lenient else rest)):
        return True      # a path token among the arguments (the home's span also reads a dotted first word, docs/x.py run, as one)
    if (multi or fenced) and (_PS_NAME_RX.match(w) or w.startswith(("$", "&"))):
        return True
    if low in AMBIGUOUS:
        return argshaped(rest) or (w == low and tool_subcommand(low, rest))
    if low in COMMAND_WORDS:
        if not w[:1].isupper():
            return multi or fenced
        return any(_file_tok(t) for t in rest) or (low in _SUBCMD_TOOLS and len(rest) == 1 and rest[0].isalpha() and rest[0].islower())
    return False


def _is_span_command(span: str) -> bool:
    """A backticked span is a command when it has a space in it and _reads_as_command (the one rule, shared with looks_like_command) says so, or it is a `! ` pane line. A label such as `Open Settings`,
    `Export data`, `Yes / No` or `read only`, a value to check, and a lone word stay inline."""
    if " " not in span.strip():
        return False
    s = _PROMPT.sub("", span.strip(), count=1).split()
    env_cmd = len(s) > len(_words(span)) > 0 and bool(_ENV_RX.match(s[0])) and "<" not in s[0]      # `FOO=bar run it`: an environment prefix with a real value, then the command
    return is_pane_line(span) or env_cmd or _reads_as_command(_words(span), lenient=True)


# What a backticked span in a step is, decided once for every place that draws or counts a step's boxes (split_spans, home.copyables, the Next list's cmd_step): a COMMAND (_is_span_command: the rule above, unchanged), a PASTE
# VALUE (URL-shaped, an e-mail address or an absolute or home path with no space in it, a token the same clause tells him to paste, enter, type or copy, or a text with spaces he is told to paste, type or send), a NAME (a command word, a label or a path that sits after a pick cue: click,
# tap, press, select, choose, open, named, called, labelled; no run, paste or type word in the clause) or plain TEXT. A command and a paste value are drawn in a copy box; a name and text stay inline code.
_URL_RX = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*://\S+$")
_EMAIL_RX = re.compile(r"^[^\s@/\\]+@[^\s@/\\]+\.[A-Za-z]{2,}$")
_ABS_PATH_RX = re.compile(r"^(?:/[^\s/]{2}\S*|~/\S+|[A-Za-z]:[\\/]\S+)$")
_PICK_RX = re.compile(r"(?<![A-Za-z])(?:click|clicks|clicking|tap|taps|tapping|press|presses|pressing|select|selects|selecting|choose|chooses|choosing|open|opens|opening|named|called|labell?ed)(?![A-Za-z])", re.I)
_PUT_RX = re.compile(r"(?<![A-Za-z])(?:paste|pastes|pasting|enter|enters|entering|type|types|typing|copy|copies|copying)(?![A-Za-z])", re.I)      # he puts the value somewhere, or takes it with him
_VALUE_LIKE_RX = re.compile(r"[0-9]|[-_.:@/#+=%~$]")      # a token that is no plain word: an id, a key, a name with a dash or a dot (`yes`, `default` and `Enter` are words he types, not values to copy)
_DO_RX = re.compile(r"(?<![A-Za-z])(?:run|runs|running|execute|executes|executing)(?![A-Za-z])", re.I)
# A text with spaces is a value by what the sentence does with it: he is told to paste, enter, type, copy or send it, or to name something with it. At most three words stand between the verb and the span, none of them one
# that makes the span the place it goes ("paste into PowerShell", "type at host-b:").
_HAND_RX = re.compile(r"(?<![A-Za-z])(?:paste|pastes|pasting|enter|enters|entering|type|types|typing|copy|copies|copying|send|sends|sending|name)(?![A-Za-z])(?:\s+in(?![A-Za-z]))?"
                      r"(?:\s+(?!(?:into|in|on|at|to|under|from|of|with|for|by|as)(?![A-Za-z]))[^\s`]+){0,3}\s*$", re.I)
_SHELL_NAMED_RX = re.compile(r"(?<![A-Za-z])(?:terminal|shell|console|powershell|command|pane|tmux)(?![A-Za-z])|(?<![A-Za-z])type\s+at\s", re.I)
_SENTENCE_END = re.compile(r"[.;!?](?=\s|$)|\n")
_UNLISTED_SHELL_RX = re.compile(r"(?<![A-Za-z])(?:command|tmux)(?![A-Za-z])|(?<![A-Za-z])type\s+at\s", re.I)      # with _term_rx: where a tool no list knows is handed to
_FIELD_RX = re.compile(r"(?<![A-Za-z])(?:name|field)(?![A-Za-z])", re.I)      # the sentence says it goes into a form
_PROGRAM_RX = re.compile(r"^[a-z][a-z0-9._+-]*$")      # a first word a program can be called (pm2, ollama): no capital, no other script
_PRODUCT_WORDS = frozenset("sala stackshot gbrain claude".split())      # command words that are also product names
_CLAUSE_STOP = re.compile(r"[.;:!?](?=\s|$)|,(?=\s)|(?<![A-Za-z])(?:and|then|but|or)(?![A-Za-z])", re.I)
_JOIN_ONLY = re.compile(r"\s*(?:,|&|\b(?:and|or)\b)?\s*", re.I)


def _clause(before: str) -> str:
    """The words of the clause that ends where a span begins (`before`: the line's text up to the span): back to the last sentence stop, comma or and / then / but / or, and no further back than the span before it. Two
    spans joined by a bare `and`, `or` or a comma share the clause ("paste `a` and `b`")."""
    t = before
    while True:
        last = None
        for last in SPAN_RX.finditer(t):
            pass
        if last is None:
            break
        if _JOIN_ONLY.fullmatch(t[last.end():]):
            t = t[:last.start()]
            continue
        t = t[last.end():]
        break
    return _CLAUSE_STOP.split(t)[-1]


class PasteValue(str):
    """The text of a box that holds a value he pastes, types or sends, never a command: its box names no place to run it (runs_on) and the guards do not count it (step_commands)."""


def boxed(span: str, kind: str) -> str:
    """The text of a span's box, as span_kind read it."""
    return PasteValue(span.strip()) if kind == "value" else span.strip()


def holds_spaced_value(boxes: list[str]) -> bool:
    """Is a value with a space among the boxes? Written out again as a fenced block it would read as a command, so whoever re-fences boxes leaves such a line where it is."""
    return any(isinstance(c, PasteValue) and " " in c for c in boxes)


def _shell_form(span: str) -> bool:
    """Is the span written as only a command line is: a `! ` pane line, a prompt or environment prefix, a first word that is a path, a cmdlet, `make <target>`, `go <subcommand>` or the name of a system or developer
    tool (`sudo`, `git`; not a product's own command line, whose name a name or a message can start with), a flag, a path or another argument-shaped word, a quote, a pipe or a redirect?"""
    s = span.strip()
    toks = s.split()
    if (toks[0] in COMMAND_WORDS and toks[0] not in _PRODUCT_WORDS) or is_pane_line(s) or _PROMPT.match(s) or _ENV_RX.match(toks[0]) or re.search(r"""['"|<>;$&]""", s):
        return True
    w, *rest = _words(s) or [""]
    return bool(_path_tok(w) or _PS_NAME_RX.match(w) or (w.islower() and tool_subcommand(w, rest)) or argshaped(rest))


def _around(before: str, after: str) -> str:
    """The words of the sentence around a span, its code spans aside."""
    return f"{_SENTENCE_END.split(SPAN_RX.sub(' ', before))[-1]} {_SENTENCE_END.split(SPAN_RX.sub(' ', after))[0]}"


def _shell_named(before: str, after: str) -> bool:
    """Does the sentence around a span name a shell or call the span a command?"""
    said = _around(before, after)
    return bool(_SHELL_NAMED_RX.search(said) or _term_rx().search(said))


def _is_program(span: str) -> bool:
    return bool(_PROGRAM_RX.match((_words(span) or [""])[0]))


def _handed_to_shell(span: str, before: str, after: str) -> bool:
    """A tool no list knows (`pm2 restart all`), handed to a line that names a shell: the line says what the word list cannot. A sentence that names a field or a name is filling a form."""
    said = _around(before, after)
    return _is_program(span) and bool(_term_rx().search(said) or _UNLISTED_SHELL_RX.search(said)) and not _FIELD_RX.search(said)


def _run_word_of_instance(before: str, after: str) -> bool:
    """Is the span asked to run in the instance's own words ([keywords.step_commands]): a run phrase in its sentence, or the verb that follows its object right after it?"""
    said = _SENTENCE_END.split(SPAN_RX.sub(" ", before))[-1]
    return bool(_run_commands_rx().search(said) or (_after_command_rx().match(after) and not _subject_rx().search(before)))


def asks_to_run(span: str, before: str, after: str) -> bool:
    """Does the line ask him to run this span: an English run word in its sentence, or, for a span that starts like a program, the instance's run words or a place phrase that opens the line ("In PowerShell:")?
    A pick word (click, open, …) in the span's own clause says no."""
    if _PICK_RX.search(_clause(before)):
        return False
    if _DO_RX.search(_SENTENCE_END.split(before)[-1]):
        return True
    return _is_program(span) and bool(_run_word_of_instance(before, after) or _place_rx().match(_lead_blank(before)))


def span_kind(span: str, before: str = "", after: str = "") -> str:
    """What a backticked span is: "command", "value", "name" or "text". `before` is the line's text up to the span (the clause it sits in is read from it), `after` the rest of the line. The rule for a span
    with a space, in this order: when the clause tells him to paste, enter, type, copy or send it (or name something with it) with no run or pick word, it is a command if it reads as one (_is_span_command)
    and is written as only a command line is (_shell_form) or its sentence names a shell or calls it a command, a command too if it starts like a program and the sentence names a shell and no form field
    (_handed_to_shell), and a value otherwise unless it starts like a program and the instance's run words ask to run it; else it is a command when it reads as one, except after a pick cue (a client
    NAME to click, `sala gate`) with no run, paste or type word in the clause and no flag, path, assignment or file name after its first word, which makes it a name; else it is text. A span with no space is a
    value when it is URL-shaped, an e-mail address or an absolute or home path (whatever the clause says), or the clause tells him to paste, enter, type or copy it and it is no plain word (an id or key: it
    has a digit or a dash, dot, slash and the like; `yes` and `default` stay inline); every other one is a name after a pick cue, else text."""
    s = span.strip()
    if not s:
        return "text"
    clause = _clause(before)
    putting = bool(_PUT_RX.search(clause))
    named = bool(_PICK_RX.search(clause)) and not putting and not _DO_RX.search(clause)
    if " " not in s:
        if _URL_RX.match(s) or _EMAIL_RX.match(s) or _ABS_PATH_RX.match(s) or (putting and _VALUE_LIKE_RX.search(s)):
            return "value"
        return "name" if named else "text"
    command = _is_span_command(s)
    handed = _clause(before.rstrip(" :"))      # "paste this name: `…`": the colon ends no clause here
    if _HAND_RX.search(handed) and not _DO_RX.search(handed) and not _PICK_RX.search(handed):
        if _handed_to_shell(s, before, after):
            return "command"
        if not (command and (_shell_form(s) or _shell_named(before, after))) and not (_is_program(s) and _run_word_of_instance(before, after)):
            return "value"
    if not command:
        return "text"
    if named and not is_pane_line(s) and not argshaped(_words(s)[1:]):
        return "name"
    return "command"


def _span_kinds(line: str) -> list[tuple[re.Match[str], str]]:
    return [(m, span_kind(m.group(1), line[:m.start()], line[m.end():])) for m in SPAN_RX.finditer(line)]


def split_spans(text: str, words: Callable[[str, int, int], str] | None = None, like: str = "") -> tuple[str, list[str]]:
    """(the line with each boxed span out of it, the boxed texts). A span is boxed by span_kind: a command (_is_span_command: a flag, an assignment, a path separator, a cmdlet or a known command name) or a paste value (a URL,
    an e-mail address, a path, a token he is told to paste or type); a label, a name to click or a lone word stays inline. The line says "the command below" / "the value below" ("command 1 below", "value 2 below" …) where a box was,
    except where the span ended the line after a colon (it is dropped: "In PowerShell:" then the block) and when nothing but boxes was on the line (no text at all).
    `words(kind, n, total)` says what the line holds where a box was (default box_words, English): a page passes its own so the line reads in the page's language; the stored text is never touched.
    `like`: the line that `text` translates: a span the two share is boxed as it is there, since the translated words do not carry the cues."""
    words = words or box_words
    known = {m.group(1): k for m, k in _span_kinds(like)}
    spans = [(m, k) for m, own in _span_kinds(text) if (k := known.get(m.group(1), own)) in ("command", "value")]
    if not spans:
        return text, []
    cmds = [boxed(m.group(1), k) for m, k in spans]
    out: list[str] = []
    bare: list[str] = []      # the same line with no box word in it: all that is left of a line that held nothing but boxes is joiners (_SEP_ONLY), in any language
    pos, placed = 0, ""      # the box word last put in: the particle after it is chosen to fit it, not the text it replaced
    for k, (m, kind) in enumerate(spans):
        out.append(_josa.fit(placed, text[pos:m.start()])); bare.append(text[pos:m.start()])
        placed = ""
        last = k == len(spans) - 1
        if last and text[m.end():].strip() == "" and re.search(r":\s*$", "".join(out)):
            pass                                              # "In PowerShell:" + the block: no placeholder after the colon
        else:
            placed = words(kind, k + 1, len(cmds))
            out.append(placed)
        pos = m.end()
    out.append(_josa.fit(placed, text[pos:])); bare.append(text[pos:])
    line = "".join(out)
    if _SEP_ONLY.match("".join(bare)):
        return "", cmds
    return " ".join(line.split()), cmds


def box_words(kind: str, n: int, total: int) -> str:
    """What a line says where a box was: "the command below" or "the value below" for the only box of the line, else "command 2 below" / "value 2 below" (n counts every box of the line, commands and values together)."""
    word = "value" if kind == "value" else "command"
    return f"the {word} below" if total == 1 else f"{word} {n} below"


def commands_of(text: Any) -> list[str]:
    """Every box of the step, in order: the spans that are commands or paste values (span_kind), and the fenced blocks (each whole). A legacy whole-step `! cmd` is one command."""
    t = str(text or "").strip()
    if not structured(t):
        return [t] if t.startswith("!") else split_spans(t)[1]
    out: list[str] = []
    for p in parse(t):
        if p.kind == "cmd":
            out.append(p.text)
        elif p.kind == "text":
            out += split_spans(p.text)[1]
        else:
            for it in p.items:
                for x in it.all():
                    out += split_spans(x.text)[1] + x.fences
    return out


def prose_of(text: Any) -> str:
    """The step's own words: fenced blocks and backticked spans taken out, so a command's words (a path with "windows" in it) say nothing about where it runs."""
    out: list[str] = []
    fence = ""
    for ln in lines_of(text):
        m = FENCE_RX.match(ln)
        if fence:
            if ln.strip() and set(ln.strip()) == {fence[0]} and len(ln.strip()) >= len(fence):
                fence = ""
            continue
        if m:
            fence = m.group(1)
            continue
        out.append(SPAN_RX.sub(" ", ln))
    return one_line(" ".join(out))


# ------------------------------------------------------------------------------------------------------------ what looks like a shell command
# Known command words (a span whose first word is one of them, with arguments, is a shell command), the programs Linux boxes and the fleet's tools run. Tested in tests/step_scenario.py.
COMMAND_WORDS = frozenset("""
cd ls cat grep egrep sed awk chmod chown mkdir rmdir rm cp mv ln touch tail tee echo printf export unset source sudo su
ssh scp sftp rsync sh bash zsh fish git gh uv uvx pip pip3 python python3 py node npm npx pnpm yarn bun deno cargo rustup cmake
docker docker-compose podman kubectl helm terraform
sala claude stackshot gbrain tmux systemctl journalctl loginctl timedatectl hostnamectl resolvectl apt apt-get aptitude dpkg snap flatpak crontab
kill pkill killall ps htop df du umount nohup setsid timeout xargs uniq wc tr diff patch
curl wget tar unzip zip gzip gunzip jq yq nc ncat ping dig nslookup traceroute openssl gpg tailscale ip ifconfig ss netstat lsof
winget choco scoop wsl ipconfig netsh taskkill tasklist powershell pwsh cmd
""".split())
# Words that are also English (a button or a menu says "Make a copy", "Sort by date", "Go to settings", "Find and replace", "top 5", "Free trial"): a command only when a flag, a path or another
# argument-shaped token follows (make -j4, go build ./..., find . -name x, sort -u f.txt, top -b), never on words alone.
AMBIGUOUS = frozenset("go make find sort top free cut more less head watch mount reg sc screen".split())
# bash for a Linux box such as the host, which a PowerShell prompt does not run (a cross-platform tool such as git, gh, uv, curl or tailscale is not on this list: it runs in PowerShell too)
LINUX_ONLY = frozenset("""
sudo su sala tmux screen systemctl journalctl loginctl timedatectl hostnamectl resolvectl apt apt-get aptitude dpkg snap flatpak crontab
sh bash zsh fish chmod chown grep egrep sed awk export unset source nohup setsid pkill killall df free mount umount xargs python3 pip3 ln tee less
""".split())
# PowerShell aliases of a Unix name: bash only when an argument is Unix-shaped (a flag, ~ or an absolute path)
UNIX_ALIASES = frozenset("ls cat cd rm cp mv mkdir rmdir echo kill ps sleep head tail touch find sort".split())      # (a flag makes it bash: `ls -la`; a ~/ path does not: `cd ~/Documents` is PowerShell too)
_ENV_RX = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=\S*$")
_CMDLET_RX = re.compile(r"^[A-Z][a-z]+-[A-Z][A-Za-z]+$")
_BASH_SYNTAX = re.compile(r"\$\(|/dev/null|\s2>&1|<<-?\s*['\"]?\w|\s\\$|(?:^|\s)/(?:home|etc|var|usr|opt|tmp|root)/")
_PROMPT = re.compile(r"^(?:\$|#|PS>|PS [^>]*>|>)\s+")


def _words(line: str) -> list[str]:
    s = _PROMPT.sub("", line.strip(), count=1)
    toks = s.split()
    while toks and _ENV_RX.match(toks[0]):
        toks.pop(0)
    return toks


def is_pane_line(cmd: str) -> bool:
    """A `! cmd` line: typed into a Claude Code pane, which runs it as a shell command there."""
    return bool(re.match(r"^!\s*\S", cmd.strip()))


_ARG_RX = re.compile(r"^(?:--?[A-Za-z][\w-]*(?:=\S*)?|[^\s=]*[/\\][^\s]*|[\w.-]+=\S*|[\w-]+\.[A-Za-z0-9]{1,5}|[$~.]\S*)$")
_VERSION_RX = re.compile(r"^v?\d+(?:\.\d+)+$")                           # 5.5, 3.12, v4.0: a version or a size, not a file
_TITLE_PAIR_RX = re.compile(r"^[A-Z][a-z]+(?:/[A-Z][a-z]+)+$")           # Date/Time: two capitalised words, not a path
_FLAG_RX = re.compile(r"^(?:--?[A-Za-z][\w-]*(?:=\S*)?|/[A-Za-z?][\w-]*|\$\S*|~/\S*|\./\S*)$")      # a flag: -x, --long, /x (the whole token), $var, a ~/ or ./ path


def argshaped(toks: list[str]) -> bool:
    """Does an argument follow that only a command line has: a flag (-x, --long), a path (with / or a backslash), key=value, a file with an extension, $var, ~ or . ? A plain word or a number does not."""
    return any(_ARG_RX.match(t) and not _VERSION_RX.match(t) and not _TITLE_PAIR_RX.match(t) for t in toks)


def flagshaped(toks: list[str]) -> bool:
    """Does a flag-shaped token follow: -x, --long, /x (the whole token), $var, a ~/ or ./ path? A word, a number, a file name or a path such as Date/Time does not."""
    return any(_FLAG_RX.match(t) for t in toks)


def _title_name(w: str) -> bool:
    """A first word that starts with an uppercase letter and is no cmdlet (Verb-Noun), path or drive letter: a label or a product name (`Export data`, `Docker Desktop`, `Su Kim`), not a command."""
    return w[:1].isupper() and not (_CMDLET_RX.match(w) or w.startswith(("$", "&")) or re.match(r"^[A-Za-z]:\\", w))


def _first_is_command(toks: list[str], fenced: bool) -> bool:
    return _reads_as_command(toks, fenced)


def looks_like_command(span: str, fenced: bool = False) -> bool:
    """Does this backticked span (or a line of a fenced block, fenced=True: a lone word counts there) look like a shell command? A `! cmd` line does; so does a known command word, a cmdlet or a path
    followed by arguments. A lone word or a bare path in a sentence ("`git`", "`~/stackshot/render.py`") is a name, not a command."""
    s = span.strip()
    if not s:
        return False
    if is_pane_line(s):
        return True
    return _first_is_command(_words(s), fenced)


def _inside_lines(body: str) -> set[int]:
    """The indexes of the lines of a fenced block that start inside an open quote or a heredoc a command line began (`ssh host '` then the quoted lines): they are another program's text, not commands."""
    inside: set[int] = set()
    q, hd = "", ""
    for i, ln in enumerate(str(body or "").split("\n")):
        if q or hd:
            inside.add(i)
        if hd:
            if ln.strip() == hd:
                hd = ""
            continue
        if not q and ln.strip().startswith("#"):
            continue
        j, n = 0, len(ln)
        while j < n:
            c = ln[j]
            if q:
                if c == "\\" and q == '"':
                    j += 1
                elif c == q:
                    q = ""
            elif c == "\\":
                j += 1
            elif c in ("'", '"'):
                q = c
            j += 1
        if not q:
            m = re.search(r"<<-?\s*(['\"]?)(\w+)\1", ln)
            if m:
                hd = m.group(2)
    return inside


def fence_commands(body: str, bodies: bool = True) -> list[str]:
    """The command lines of a fenced block: the lines that start one (not blank, not a comment, not a continuation of the line above or an indented line). Once a bare `claude` line has
    started the REPL, the lines after it are typed into it, not run by the shell: they are skipped. `bodies=False` also leaves out the lines inside a quote or heredoc a command opened
    (`ssh host '`, the lines, `'`): what sala-shell mode judges as bash."""
    out: list[str] = []
    prev = ""
    skip = set() if bodies else _inside_lines(body)
    for i, ln in enumerate(str(body or "").split("\n")):
        s = ln.strip()
        cont = prev.endswith(("\\", "`", "|", "&&", ",")) or ln[:1] in (" ", "\t")
        prev = s
        if not s or s.startswith(("#", "//")) or cont or i in skip:
            continue
        out.append(s)
        if s == "claude":
            break
    return out


def bash_for_host(cmd: str) -> bool:
    """Is this command bash meant for the host (so it needs `ssh -t <host> '<command>'` from his PowerShell)? Not a `! ` line, not an ssh command, not a cmdlet; a Linux-only program, a
    absolute or ./ path, bash syntax, or a Unix alias with a flag. A ~/ path alone is not enough: `cd ~/Documents`, `cat ~/notes.txt` and `git -C ~/repo pull` are PowerShell too."""
    s = cmd.strip()
    if is_pane_line(s):
        return False
    toks = _words(s)
    if not toks:
        return False
    w = toks[0]
    if w.lower() == "ssh" or _CMDLET_RX.match(w) or w.startswith(("$", "&")) or re.match(r"^[A-Za-z]:\\", w):
        return False
    if _title_name(w) and not flagshaped(toks[1:]):
        return False
    if w.lower() in AMBIGUOUS and not argshaped(toks[1:]):
        return False
    if w.startswith(("./", "/", "../")) or w.lower() in LINUX_ONLY or _BASH_SYNTAX.search(s):
        return True
    return w.lower() in UNIX_ALIASES and any(re.match(r"^-[A-Za-z]+$", t) for t in toks[1:])


# ------------------------------------------------------------------------------------------------------------ does a text ask him to run something
# A text asks him to run a command when an imperative run cue comes before the command (run, type, typing, execute, enter; paste only when it names a terminal or shell: "paste this reply" is a
# paste of text; with [keywords.step_commands] run_commands, or after_command right after the command's closing backtick) or when a line opens with a place phrase ("In PowerShell:", "In a terminal …"). A text that only mentions a
# command ("decide whether `git push` …", "the fix is `systemctl …`") does not, and neither does one where someone else runs it ("say go and I will run …", "tell the session to run …", "the nightly run will do …").
_CUE_RX = re.compile(r"(?<![A-Za-z])(?:run|type|typing|execute|enter)(?![A-Za-z])", re.I)
_PASTE_RX = re.compile(r"(?<![A-Za-z])(?:paste|pastes|pasting)(?![A-Za-z])", re.I)
# The words of another language are the instance's own ([keywords.step_commands] in stackshot.toml, config.KEYWORDS): they add to the English ones below, and none is the English behavior.
def _term_rx() -> "re.Pattern[str]":
    return _cfg.kw_rx("sc.term", lambda a: r"(?<![A-Za-z])(?:terminal|power\s?shell|pwsh|shell|wsl|console|command\s+prompt)(?![A-Za-z])" + _cfg.kw_pipe(a), (("step_commands", "shell_names"),), re.I)


def _run_commands_rx() -> "re.Pattern[str]":
    return _cfg.kw_rx("sc.runcmd", lambda a: a or _cfg._NEVER, (("step_commands", "run_commands"),), re.I)


def _after_command_rx() -> "re.Pattern[str]":
    return re.compile(r"[ \t]*(?:" + (_cfg.kw_alt("step_commands", "after_command", r"[ \t]*") or _cfg._NEVER) + ")", re.I)


def _subject_rx() -> "re.Pattern[str]":
    return _cfg.kw_rx("sc.subj", lambda a: r"(?:" + (a or _cfg._NEVER) + r")\s*$", (("step_commands", "subject_markers"),), re.I)


def _place_head_rx(sala: bool) -> "re.Pattern[str]":
    pre = r"^\s*(?:in|on|from|inside|using)\s+(?:a\s+|an\s+|the\s+|your\s+|his\s+|my\s+)?" + (r"(?:sala(?:['\u2019]s)?\s+)?" if sala else "") + r"(?:windows\s+)?(?:power\s?shell|pwsh|wsl|terminal|shell|command\s+prompt)(?![A-Za-z])"
    return _cfg.kw_rx("sc.place" + ("s" if sala else ""), lambda a: pre + (r"|^\s*(?:" + a + ")" if a else ""), (("step_commands", "shell_names"),), re.I)


# …and the one sala-shell mode reads: "In sala's Shell:" is a place phrase there; with the default and the PowerShell setting that text is no place, as it never was.
_LEAD_RX = re.compile(r"^\s*(?:[-*+•]|\d{1,3}[.)])?\s*")
_NOT_HIS = frozenset("i we will to a an the next nightly".split())      # "I will run", "to run", "the run", "next run": someone else runs it, or it is a noun
_SENTENCE_STOP = re.compile(r"[.!?](?:\s|$)")
_TRAIL_STOP = ".!?;,"
_VALUE_STOP = frozenset("and then or so in on at to for when if but with while after before once until".split())      # a word after a flag that is not its value


def blank_code(text: Any) -> str:
    """The text with every fenced block (fence lines included) and every backticked span replaced by spaces, same length and same line breaks: what is left is the text's own words."""
    out: list[str] = []
    fence = ""
    for ln in lines_of(text):
        if fence:
            if ln.strip() and set(ln.strip()) == {fence[0]} and len(ln.strip()) >= len(fence):
                fence = ""
            out.append(" " * len(ln))
            continue
        m = FENCE_RX.match(ln)
        if m:
            fence = m.group(1)
            out.append(" " * len(ln))
            continue
        out.append(SPAN_RX.sub(lambda x: " " * len(x.group(0)), ln))
    return "\n".join(out)


def _place_rx() -> "re.Pattern[str]":
    return _place_head_rx(sala_shell())


def _lead_blank(line: str) -> str:
    """The line with its bold marks and list marker replaced by spaces (same length), so a place phrase after `1. `, `- ` or `**` is found."""
    s = line.replace("**", "  ")
    return " " * _LEAD_RX.match(s).end() + s[_LEAD_RX.match(s).end():]


def _cues(blank: str, roster: "set[str] | None" = None) -> list[tuple[int, int]]:
    """[(start, end)] of the imperative run cues in a text whose code is blanked: run, type, typing, execute, enter, and paste beside a terminal or shell, minus those where someone else runs it or the
    word is a noun: after I, we, will, 'll, to, an article, next, nightly or a session of the roster, or before "of"."""
    spots = [m.span() for m in _CUE_RX.finditer(blank)]
    if _term_rx().search(blank):
        spots += [m.span() for m in _PASTE_RX.finditer(blank)]
    out: list[tuple[int, int]] = []
    for a, b in sorted(spots):
        prev = re.search(r"([A-Za-z0-9_'’-]+)\W*$", blank[:a])
        w = prev.group(1).lower().replace("’", "'") if prev else ""
        if w in _NOT_HIS or w.endswith("'ll") or (roster and w in roster) or re.match(r"\s+of(?![A-Za-z])", blank[b:], re.I):
            continue
        out.append((a, b))
    return out


def _after_span(text: str) -> bool:
    """Does a configured run word ([keywords.step_commands] after_command: the verb that follows its object in some languages) follow a command's closing backtick directly, with no subject
    marker before the command ([keywords.step_commands] subject_markers: a session named as the subject runs it)? False with no such words."""
    for m in SPAN_RX.finditer(text):
        if _after_command_rx().match(text[m.end():]) and not _subject_rx().search(text[:m.start()]):
            return True
    return False


def run_cue(text: Any, roster: "set[str] | None" = None) -> int | None:
    """Where in the text the ask to run something begins (None: it asks nothing of the kind): the start of the first line that opens with a place phrase (after a list marker or bold), 0 for a configured cue
    (run_commands, after_command: in some languages the verb follows its object), else the position of the first imperative run cue in the text's own words (code spans and fences do not count; `roster`: session names, casefolded, who may be
    named before a cue)."""
    t = "\n".join(lines_of(text))
    blank = blank_code(t)
    found: list[int] = []
    off = 0
    for ln in blank.split("\n"):
        if _place_rx().match(_lead_blank(ln)):
            found.append(off)
            break
        off += len(ln) + 1
    if _run_commands_rx().search(blank) or _after_span(t):
        found.append(0)
    cues = _cues(blank, roster)
    if cues:
        found.append(cues[0][0])
    return min(found) if found else None


_BESIDE_RX = re.compile(r"(?<![\w-])(?:please|run|type|paste|enter|execute|copy|this|these|the|a|an|command|commands|line|then|and|in|on|at|terminal|shell|session|following|below|here|now)(?![\w-])", re.I)
_TYPE_AT_RX = re.compile(r"(?<![\w-])type\s+at\s+[\w.-]+\s*:", re.I)


def only_command(body: str) -> bool:
    """Is the text of a next line nothing but a command: a fenced block or a backticked span that is no paste value, and beside it no words but the ones that only say to run it ("run", "in a terminal:", a place
    phrase, the instance's run words)? Such a line says neither what to do nor what a good result looks like. A text with no code in it, or with a URL or path alone, is not one."""
    code = any(FENCE_RX.match(ln) for ln in lines_of(body)) or any(k != "value" for _m, k in _span_kinds(body))
    if not code:
        return False
    rest = "\n".join(_place_rx().sub(" ", _lead_blank(ln)) for ln in blank_code(body).split("\n"))
    for rx in (_TYPE_AT_RX, _run_commands_rx(), _after_command_rx() if _cfg.kw_alt("step_commands", "after_command", r"[ \t]*") else None, _BESIDE_RX):
        rest = rx.sub(" ", rest) if rx else rest
    return not re.search(r"[^\W\d_]", rest)


_BELOW_RX = re.compile(r"(?<![A-Za-z])(?:commands?\s+below|below\s+commands?|following\s+commands?)(?![A-Za-z])", re.I)


_RUN_WORD_RX = re.compile(r"(?<![\w-])(?:run|type|paste|enter|execute|then)(?![\w-])", re.I)


def says_below(text: str) -> bool:
    """Does the text say its command is below it ("run the command below")?"""
    return bool(_BELOW_RX.search(blank_code(text)))


def command_hosts(bodies: list[str]) -> dict[int, int]:
    """{index of a step that is a command alone: index of the step that runs it}, for steps drawn together, so a command is drawn inside a step and never as a step of its own. Only a line whose every backticked
    span and fence gets a box moves (only_command also counts `approve` or `make`, which get none and would vanish). The step that runs it is one before it with no command of its own that says "the command
    below" (in order) or else asks to run something (the nearest); failing that the step the last command went to, when that one says "below"; else the worded step before it; with none before, the first one
    after it that asks to run, else the first worded one. A line with a run word of its own ("Run `x`", "then: `x`") is the step that runs it, unless another step says the command is below. A command typed at
    a machine's own console (`Type at <host>:`) stays where it is: its box reads that place from its own line."""
    below = any(says_below(b) for b in bodies)
    alone = [i for i, b in enumerate(bodies) if only_command(b) and _all_boxed(b) and not holds_spaced_value(commands_of(b)) and not console_hosts(b) and (below or not _RUN_WORD_RX.search(blank_code(b)))]
    words = [i for i in range(len(bodies)) if i not in alone]
    if not alone or not words:
        return {}
    free = [i for i in words if not commands_of(bodies[i]) and (says_below(bodies[i]) or run_cue(bodies[i]) is not None)]
    out: dict[int, int] = {}
    last = None
    for a in alone:
        before = [i for i in free if i < a]
        if before:
            host = last = next((i for i in before if says_below(bodies[i])), before[-1])
            free.remove(host)
        elif last is not None and says_below(bodies[last]):
            host = last
        else:
            earlier = [i for i in words if i < a]
            host = earlier[-1] if earlier else (free or words)[0]
        out[a] = host
    return out


def _all_boxed(body: str) -> bool:
    """Is there something to draw a box for (commands_of), and does every backticked span of the text get one?"""
    return bool(commands_of(body)) and all(k in ("command", "value") for _m, k in _span_kinds(body))


def fence_lines(body: str) -> list[str]:
    """The commands of a step as the lines of fenced blocks, one block each."""
    return [ln for c in commands_of(body) for ln in ("```", *c.split("\n"), "```")]


def _trim_command(toks: list[str]) -> tuple[list[str], int]:
    """(the tokens of the command, the index of its first argument-shaped token or -1): from its first word to the last flag, path or quoted argument (and a flag's value), cut at a sentence stop."""
    last, first, q = 0, -1, ""
    for i, t in enumerate(toks):
        core = t
        stop = bool(core) and core[-1] in _TRAIL_STOP and not q
        if stop:
            core = core.rstrip(_TRAIL_STOP)
        anchor = False
        if i > 0:
            if q:
                anchor = True
                if core.endswith(q):
                    q = ""
            elif core[:1] in ("'", '"'):
                anchor = True
                if not (len(core) > 1 and core.endswith(core[0])):
                    q = core[0]
            elif core and _ARG_RX.match(core) and not _VERSION_RX.match(core) and not _TITLE_PAIR_RX.match(core):
                anchor = True
            elif core and toks[i - 1].startswith("-") and last == i - 1 and core.lower() not in _VALUE_STOP and re.match(r"^[\w.@:/-]+$", core):
                anchor = True
        if anchor:
            last = i
            if first < 0:
                first = i
        if stop:
            toks = toks[:i + 1]
            toks[i] = core
            break
    return toks[:last + 1], first


def _bare_candidates(text: Any, roster: "set[str] | None" = None) -> list[list[str]]:
    """The token lists where a bare command may begin: after a run cue, after a place phrase, and after a colon that ends the clause of either (within eight words, no sentence stop between). A cue
    or place colon that ends its line hands over to the next non-blank line, when that is plain text (a fenced block or a backticked command there is already in code)."""
    orig = lines_of(text)
    blank = blank_code(text).split("\n")
    out: list[list[str]] = []
    for idx, ln in enumerate(blank):
        lead = _lead_blank(ln)
        anchors = [b for _, b in _cues(ln, roster)]
        place = _place_rx().match(lead)
        if place:
            anchors.append(place.end())
        if not anchors:
            continue
        pts = list(anchors)
        for i in range(min(anchors), len(lead)):
            if lead[i] != ":":
                continue
            a = max(p for p in anchors if p <= i) if any(p <= i for p in anchors) else None
            seg = lead[a:i] if a is not None else ""
            if a is not None and len(seg.split()) <= 8 and not _SENTENCE_STOP.search(seg):
                pts.append(i + 1)
        for p in pts:
            toks = lead[p:].split()
            while toks and set(toks[0]) <= set(":*,"):
                toks.pop(0)
            if not toks:
                j = idx + 1
                while j < len(blank) and not orig[j].strip():
                    j += 1
                if j < len(blank):
                    toks = _lead_blank(blank[j]).split()
            if toks and toks[0] == "!":
                toks = toks[1:]
            if toks:
                out.append(toks)
    return out


def bare_command(text: Any, roster: "set[str] | None" = None) -> str:
    """A command written outside backticks and outside a fence after a run cue or a place phrase ("typing the token when asked: ssh -t <host> '…'"), "" when none, trimmed to the command itself: it
    starts with a known command word (COMMAND_WORDS), a cmdlet or a path (a `! ` before it is the pane form) and has a flag, path or quoted argument among its first four words. Prose after a cue ("run the
    cleanup when you're back", "Run this: git can't push") is not one, and neither is a bare command with none of those. The board draws a command only when it is in backticks or a fence, so a bare one has
    no Copy button."""
    for toks in _bare_candidates(text, roster):
        if len(toks) < 2:
            continue
        w = toks[0].strip("\"'")
        if not (w.lower() in COMMAND_WORDS or _CMDLET_RX.match(w) or w.startswith(("./", "~/", "/"))):
            continue
        cmd, first = _trim_command([w, *toks[1:]])
        if 1 <= first <= 4:
            return " ".join(cmd)
    return ""


# ------------------------------------------------------------------------------------------------------------ the guards
def _win_rx() -> "re.Pattern[str]":
    return _cfg.kw_rx("sc.win", lambda a, b: r"(?<![A-Za-z])(?:power\s?shell|pwsh|wsl|windows|win\s?(?:10|11))(?![A-Za-z])" + _cfg.kw_pipe(a) + _cfg.kw_pipe(b),
                      (("step_commands", "shell_names"), ("step_commands", "windows_words")), re.I)


# A step that sends him to another place for what he does. "below" alone is not here: his own commands sit below the step's text, and "the command below" is how the page says so.
# [keywords.step_commands] pointer_patterns adds the instance's own language (regular expressions).
def _points_rx() -> "re.Pattern[str]":
    return _cfg.kw_rx("sc.points", lambda a: (
        r"(?<![A-Za-z])(?:see|refer\s+to|as\s+described\s+in)\s+(?:the\s+|this\s+)?(?:item\s+)?(?:description|below|above)(?![A-Za-z])"
        r"|(?<![A-Za-z])(?:in|from)\s+the\s+(?:item\s+)?description(?![A-Za-z])"
        r"|(?<![A-Za-z])(?:described|listed|written|noted|given|detailed)\s+(?:in\s+the\s+description|below|above)(?![A-Za-z])"
        r"|(?<![A-Za-z])(?:steps|commands)\s+(?:are\s+)?(?:below|above)(?![A-Za-z])") + _cfg.kw_pipe(a), (("step_commands", "pointer_patterns"),), re.I)
def shell_mode() -> str:
    """Where the owner runs the commands of a board step ([steps] owner_shell): "powershell" (PowerShell on a Windows machine, the Linux host over ssh), "sala-shell" (sala's Shell, a terminal in the
    sala web UI that runs bash on the Linux host; another machine over ssh), or "" (the default: no place is asked for)."""
    return _cfg.owner_shell_mode()


def shell_rule() -> bool:
    """Does this instance's owner run board steps in PowerShell on a Windows machine ([steps] owner_shell = "powershell")? Then a step's command says where it runs and a command that is bash for
    the Linux host is written as `ssh -t <host> '<command>'`. Off (the default, and with "sala-shell"): no place is asked for."""
    return shell_mode() == "powershell"


def sala_shell() -> bool:
    """Does the owner run board steps in sala's Shell ([steps] owner_shell = "sala-shell")? Then a command is bash as typed there (it runs on [steps] bash_host), or `ssh <host> '<command>'` for another
    machine; no line saying where it runs is asked for, and a PowerShell or Windows-only command that is not inside ssh is refused."""
    return shell_mode() == "sala-shell"


def shell_name() -> str:
    """The instance's name for its sala Shell session ([steps] shell_name); "" = none named (the text then says "sala's Shell" alone)."""
    return _cfg.STEPS_SHELL_NAME.value()


def shell_place() -> str:
    """How the text names the place the owner types a command in sala-shell mode: "sala's Shell", with the session's name when [steps] shell_name gives one."""
    n = shell_name()
    return "sala's Shell" + (f" (the session `{n}`)" if n else "")


def bash_host() -> str:
    """The Linux host a bash command of a step is run on ([steps] bash_host): over ssh from the owner's PowerShell, or where sala's Shell runs; "" when none is named."""
    return _cfg.STEPS_BASH_HOST.value()


def bash_fix() -> str:
    return f"ssh -t {bash_host() or '<host>'} '<command>'"


def other_host_form() -> str:
    """A command for another machine in sala-shell mode, as typed in the Shell."""
    return "ssh <host> '<command>'"


# The ssh options whose value is the next word (`-p 22`, `-i key`), as the letters of a flag: `-p` and a bundle that ends in one (`-tp 22`, `-tl bob`) take the next word, `-p22` and `-oBatchMode=yes` carry
# their value glued on. Every other flag stands alone (`-t`, `-tt`).
_SSH_ARG_LETTERS = frozenset("BbcDEeFIiJLlmOopPQRSWw")
_HOST_RX = re.compile(r"[A-Za-z0-9_.\[\]:-]+")
_base = lambda w: re.split(r"[/\\]", w.lower())[-1]
# The failure mode of the label is NO label, and nothing decides where an ssh word sits in a command. A box whose text has an ssh-like word anywhere (every line, comments and quoted strings too, nothing parsed)
# names a machine only when its first command line starts with ssh itself and the host is read; every other such box names none, because what a wrapper, a script or a substitution logs in to cannot be told. A box
# with no ssh-like word keeps the default place, unless a line starts with a word that is not plain (`$CMD`, `ls${x}`, a quoted name), which may build an ssh command.
_SSH_WORD_RX = re.compile(r"(?<![\w.-])(?:ssh|ssh\.exe|autossh|mosh|slogin|plink|dbclient)(?![\w-])", re.I)
_SHELL_KEYWORDS = frozenset("if then do else elif while until ! { } time".split())
_ENV_PREFIX_RX = re.compile(r"""[A-Za-z_]\w*=(?:"[^"]*"|'[^']*'|[^\s"'])*\s+""")
_PLAIN_WORD_RX = re.compile(r"[A-Za-z0-9_./\\+@:-]+")


def _plain_word(w: str) -> bool:
    """Is a command's first word plain, so that it names the command it reads as? A backslash inside it may hide a name (`s\\sh`, `\\slogin`): only a drive path (`C:\\x\\ssh.exe`) or `.\\name` may have one."""
    if "\\" in w and not re.match(r"[A-Za-z]:\\", w) and not re.fullmatch(r"\.{1,2}\\[^\\]*", w):
        return False
    return bool(_PLAIN_WORD_RX.fullmatch(w))


def _is_ssh_cmd(w: str) -> bool:
    return _base(w) in ("ssh", "ssh.exe")


def _host_of(a: list[str]) -> tuple[str, bool]:
    """(the host of an ssh command from its words after `ssh`, whether ssh is not left as an interactive login: a word follows the host, or -f / -N). The host is the first word that is no option (nor an option's value),
    `user@` and a port left off; "" when it cannot be read: a query option, or a redirection or separator among the words up to the host (it would shift the host)."""
    i, bg = 0, False
    while i < len(a):
        t = a[i]
        if t == "--":
            i += 1
            break
        if not t.startswith("-") or t == "-":
            break
        i += 1
        if not t.startswith("--"):
            for k, ch in enumerate(t[1:], 2):
                if ch in "GVQ":          # -G prints the configuration, -V the version, -Q a query: no login
                    return "", False
                if ch == "o" and re.match(r"\s*hostname\s*[=\s]", t[k:] if k < len(t) else (a[i] if i < len(a) else ""), re.I):
                    return "", False         # -o HostName=x logs in to x, whatever the word after the options says
                if ch in "fN":           # -f goes to the background, -N runs no command: nothing is typed into it
                    bg = True
                if ch in _SSH_ARG_LETTERS:
                    if k >= len(t):          # the flag ends here: its value is the next word
                        i += 1
                    break
    host = a[i] if i < len(a) else ""
    if any(re.search(r"[<>;|&]", w) for w in a[:i]) or re.match(r"^\d*[<>&]", host):
        return "", False
    host = re.split(r"[;|&]", host)[0]
    m = re.match(r"^ssh://(?:[^@/]*@)?(\[[^\]]*\]|[^:/\s]+)(?::\d+)?(?:/.*)?$", host, re.I)
    host = m.group(1) if m else host.rsplit("@", 1)[-1]
    return (host, bg or len(a) > i + 1) if _HOST_RX.fullmatch(host) and not host.startswith("-") else ("", False)


_HEREDOC_RX = re.compile(r"""<<-?[ \t]*(?:'([^']*)'|"([^"]*)"|([^\s;&|<>()'"]+))""")


def _scan_line(line: str, state: str) -> tuple[str, str, bool, list[str], int]:
    """Walk one physical line of a command with its quotes and escapes: (its characters outside quotes and comments, the quote still open at its end or "", whether it ends in a backslash, the heredoc delimiters it opens,
    the index of its first separator `;` `|` `&` outside quotes, -1 when none)."""
    out, hd, i, n, cont, sep = [], [], 0, len(line), False, -1
    while i < n:
        c = line[i]
        if state:
            i += 2 if (c == "\\" and state == '"' and i + 1 < n) else 1
            if c == state:
                state = ""
            continue
        if c == "\\":
            cont = i + 1 >= n
            i += 2
            continue
        if c in "'\"":
            state = c
        elif c == "#" and (i == 0 or line[i - 1] in " \t"):
            break
        elif line.startswith("<<", i) and not line.startswith("<<<", i):
            m = _HEREDOC_RX.match(line, i)
            if m:
                hd.append(next(g for g in m.groups() if g is not None))
                i = m.end()
                continue
        else:
            out.append(c)
            if sep < 0 and c in ";|&":
                sep = i
        i += 1
    return "".join(out), state, cont, hd, sep


def _command_line_of(ln: str) -> bool:
    """Is this physical line of a box a command line (not blank, not a prose comment)?"""
    t = ln.strip()
    return bool(t) and not (t.startswith("#") and not looks_like_command(t, fenced=True))


def _first_word(line: str) -> "str | None":
    """The first word of a command line as written (after the prompt, VAR=value words and shell keywords), None when there is none."""
    t = _PROMPT.sub("", line.strip(), count=1)
    while t:
        m = _ENV_PREFIX_RX.match(t)
        if m:
            t = t[m.end():]
            continue
        w = re.split(r"[\s;&|]", t, maxsplit=1)[0]
        if w not in _SHELL_KEYWORDS:
            return w
        t = t[len(w):].lstrip()
    return None


def _indirect(text: str) -> bool:
    """Does a command line of the box start with a word that is not plain (`$CMD`, a backtick, `{`, `*`, a quote that builds the name)? Then it may build any command, ssh included."""
    for ln in str(text).splitlines():
        t = ln.strip()
        if not t or (t.startswith("#") and not looks_like_command(t, fenced=True)):
            continue
        w = _first_word(t)
        if w is not None and not _plain_word(w):
            return True
    return False


def _first_command(cmd: str) -> tuple[str, str]:
    """(the first line of a command box that holds a command, the lines after it): blank lines and prose comment lines are skipped; ("", "") for a box with none."""
    ls = str(cmd).splitlines()
    for n, ln in enumerate(ls):
        t = ln.strip()
        if t and not (t.startswith("#") and not looks_like_command(t, fenced=True)):
            return t, "\n".join(ls[n + 1:])
    return "", ""


def command_line(cmd: str) -> str:
    """The first line of a command box that holds a command: blank lines and comment lines are skipped. A line that starts with `#` is a comment unless the module reads it as a command (`# systemctl restart x`
    is a root prompt and a command: `looks_like_command`), so a comment is skipped only when it is prose; when unsure the line is kept. "" for a box with none."""
    return _first_command(cmd)[0]


_ENV_WORD_RX = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")


def _ssh_host(cmd: str) -> tuple[bool, str]:
    """(does the box run ssh, or may it, so that its place is not the default; the host it logs in to, "" when none can be read: no label).
    A box with an ssh-like word anywhere in its text (ssh, ssh.exe, autossh, mosh; comments and quoted strings count) names a machine only when its first command line starts with ssh itself (after VAR=value words,
    `exec` or `time`) and the host is read; later lines are not read. Any other box with one names none. A box without one is no ssh, unless a line starts with a word that is not plain."""
    text = str(cmd)
    s = _first_command(text)[0]
    if not s:
        return False, ""
    if not _SSH_WORD_RX.search(text):
        return _indirect(text), ""
    s = re.sub(r"^(?:\$|PS>|PS [^>]*>|>)\s+", "", s.strip(), count=1)          # a `# ` prompt is no ssh command
    w = _first_word(s)
    if s.startswith("#") or w is None or not _plain_word(w):
        return True, ""
    import shlex
    try:
        if any(len(x) > 20000 for x in s.split()):           # shlex is quadratic in a word's length
            raise ValueError
        lex = shlex.shlex(re.sub(r"\\(?=[A-Za-z0-9._])", "/", s), posix=True)          # a Windows path (C:\x\ssh.exe) is a path, not escapes
        lex.whitespace_split, lex.commenters = True, ""
        toks = list(lex)
    except ValueError:        # a quote that never closes: the words before it can still be read (`ssh h '` + lines of script)
        toks = []
        for t in s.split():
            if "'" in t or '"' in t:
                break
            toks.append(t)
    while toks and (_ENV_WORD_RX.match(toks[0]) or toks[0] in ("exec", "time")):
        toks.pop(0)
    if not toks or not _is_ssh_cmd(toks[0]):
        return True, ""
    host, follows = _host_of(toks[1:])
    if not host:
        return True, ""
    # Lines after the first command run locally, unless they are typed into an interactive `ssh h` (nothing follows the host) or are inside the ssh command: an open quote, a heredoc body, a continued line.
    after = _first_command(text)[1].split("\n")
    unq, state, cont, hds, sep = _scan_line(s, "")
    if sep >= 0:          # a chained command: what is on the later lines runs after it, and a second ssh in the chain logs in elsewhere
        return True, "" if _SSH_WORD_RX.search(s[sep:]) or any(map(_command_line_of, after)) else host
    if not (follows or state or cont or hds):
        return True, host
    k = 0
    while k < len(after):
        if state or cont:
            _, state, cont, more, sep = _scan_line(after[k], state)
            hds += more
            k += 1
            if sep >= 0 and _SSH_WORD_RX.search(after[k - 1][sep:]):          # `ssh h '` ... `' && ssh g`
                return True, ""
        elif hds:
            d = hds.pop(0)
            while k < len(after):
                k += 1
                if after[k - 1].strip() == d:
                    break
        else:
            break
    return True, "" if any(map(_command_line_of, after[k:])) else host


def ssh_target(cmd: str) -> str:
    """The machine an ssh command logs in to (`ssh h 'x'`, `ssh -t h x`, `ssh -p 22 user@h x`, `ssh ssh://user@h:2222 x` -> h), "" when the command is not ssh or no host can be read from it. A user@ and a port are left off."""
    s = command_line(cmd)
    return "" if not s or is_pane_line(s) else _ssh_host(cmd)[1]


def _lone_value(cmd: str, s: str) -> bool:
    """Is the box one word that is no command (a value to paste: a URL, an address, a path or an id), so that no shell place is named for it? A one-line box with no space whose word is value-shaped
    (span_kind's shapes) or is a plain word or id that is no command even in a fenced block (a word with a shell character in it, `{ls,x}`, stays a command)."""
    return "\n" not in str(cmd).strip() and " " not in s and bool(_URL_RX.match(s) or _EMAIL_RX.match(s) or _ABS_PATH_RX.match(s) or (re.fullmatch(r"[A-Za-z0-9._-]+", s) is not None and not looks_like_command(s, fenced=True)))


def runs_on(cmd: str, context: Any = "") -> tuple[str, bool]:
    """(the place a command box names, whether it is typed in the owner's sala Shell), for the box a command is drawn in, read from its first command line (blank lines and `#` comments skipped). With
    [steps] owner_shell = "sala-shell": "Runs on <bash_host>" for a command that is no ssh hop (empty when no bash_host is named); an ssh hop is typed in the Shell and runs on its target, so the label names both ends,
    "<bash_host> \u2192 <target>" ("Runs on <target>" when no bash_host is named); a `context` (the text around the command) that holds `Type at <host>:` makes it "Type at <host>" with no shell (console_hosts). With "powershell": "In PowerShell", and "Runs on <host>" for an ssh command.
    An ssh command whose host cannot be read names no place (the local shell is not where it runs). With none: ("", False): no place is named. A `! ` pane line, a bare link and a value to paste (a PasteValue, or a lone word that is no command) are no shell command: ("", False)."""
    mode = shell_mode()
    s = command_line(cmd)
    if isinstance(cmd, PasteValue) or not mode or not s or is_pane_line(s) or re.match(r"^https?://\S+$", s) or _lone_value(cmd, s):
        return "", False
    if mode == "sala-shell" and (at := console_hosts(context)):
        return f"Type at {at[0]}", False      # `Type at <host>:` in the text around the command: it is typed at that machine's own console, not in the Shell, so no shell link
    is_ssh, host = _ssh_host(cmd)
    if is_ssh:
        # In sala's Shell an ssh hop is typed on the bash_host and runs on the host it logs in to: the label names both ends ("host-a → host-x"); with no bash_host named it says "Runs on <host>".
        place = (f"{bash_host()} \u2192 {host}" if mode == "sala-shell" and bash_host() else f"Runs on {host}") if host else ""
    elif mode == "powershell":
        place = "In PowerShell"
    else:
        place = f"Runs on {bash_host()}" if bash_host() else ""
    return place, mode == "sala-shell"


_HOSTLIKE_RX = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
_CONSOLE_RX = re.compile(r"(?<![A-Za-z0-9_])Type at ([A-Za-z0-9][A-Za-z0-9._-]*?):(?![A-Za-z0-9])", re.I)      # `Type at <host>:` before a command: the one form that says it is typed at that machine's own console


def console_hosts(text: Any) -> list[str]:
    """The machines a text says a command is typed at the console of, in the one form `Type at <host>:` before the command (case does not matter), in the order written."""
    return _CONSOLE_RX.findall(str(text))


def fleet_machines() -> list[tuple[str, ...]]:
    """The machines of the fleet that a step's text may name, from the machine list a fleet manager posts (core/machine_names.py): one tuple of names (name, hostname) per machine that is not retired and is not the bash host
    ([steps] bash_host, which is never "another machine"). A name counts only when it reads as a host name with a hyphen, underscore, dot or digit in it (`host-a`, `box2`), so a plain word that may also be a machine's name
    (`main`) never matches the prose. [] when no list can be read."""
    me = bash_host().lower()
    out = []
    for names in _machine_names.groups():
        low = [n.lower() for n in names]
        if me and any(n == me or n.startswith(me + ".") or me.startswith(n + ".") for n in low):
            continue
        ok = tuple(n for n in names if len(n) >= 3 and _HOSTLIKE_RX.fullmatch(n) and re.search(r"[-_.0-9]", n))
        if ok:
            out.append(ok)
    return out


def names_machine(text: Any, name: str) -> bool:
    """Does the text name the machine as a whole word (`host-x`, `host-x.`, `host-x:/x`, `host-x` with a Korean particle glued on), not as a part of a longer name (`host-x-foo`, `host-x2`, `a-host-x`, `host-x.local`)? Case does not matter."""
    return bool(name) and re.search(r"(?<![A-Za-z0-9_.-])" + re.escape(name) + r"(?![A-Za-z0-9_-])(?!\.[A-Za-z0-9])", str(text), re.I) is not None


def _hops_to(cmd: str, name: str) -> bool:
    """Is the command an ssh hop to the machine (its ssh target is the name or a domain name of it), or does the command itself name it (scp, rsync: it addresses that machine)?"""
    t = ssh_target(cmd).lower()
    n = name.lower()
    return t == n or t.startswith(n + ".") or names_machine(cmd, name)


def other_machine_problem(step: Any, where: str, who: str, cmds: list[str]) -> str:
    """In sala's Shell: why a step that names a machine of the fleet other than the bash host, with no command that is an ssh hop to a machine it names and no `Type at <host>:` for one, is refused ("" = fine). The Shell
    runs a command on the bash host, so `claude auth login` under "on host-x" would sign in on the wrong machine. The machines are those of the fleet's machine list (fleet_machines; none listed: never refused); a
    name counts as a whole word of the prose; a step that names the bash host or no machine passes; one hop (or one console cue) for any machine it names is enough (a command inside the hop is that machine's: the lines of a quote
    or heredoc the ssh line opened are not judged). The line names both fixes: the ssh hop form, and `Type at <host>:` before a command typed at that machine's own console."""
    prose = prose_of(step)
    named = [n for names in fleet_machines() for n in names if names_machine(prose, n)]
    plain = [c for c in cmds if not is_pane_line(c)]
    if not named or not plain:
        return ""
    at = {h.lower() for h in console_hosts(prose)}
    if any(h.lower() in at or any(_hops_to(c, h) for c in plain) for h in named):
        return ""
    h, c = named[0], plain[0]
    form = f"ssh -t {h} '{c.strip().replace(chr(39), chr(39) + chr(92) + chr(39) + chr(39))}'"
    bh = bash_host() or "the Linux host"
    return (f"{where}: `{_clip(c)}` is typed in {shell_place()}, which is bash on {bh}, but the text names {h}; write it as `{form}` (the command in quotes is {h}'s), "
            f"or, if it is typed at {h}'s own console, write `Type at {h}:` before the command; or leave {h} out of the text if it runs on {bh}")


# What a sala Shell (bash) cannot run on its own: a PowerShell cmdlet, a call operator, a drive path, a Windows-only program. Inside `ssh <host> '…'` the command is the other machine's, so it passes.
WINDOWS_ONLY = frozenset("winget choco scoop wsl ipconfig netsh taskkill tasklist powershell pwsh cmd".split())


def windows_only(cmd: str) -> bool:
    """Is this command PowerShell or Windows-only, so bash does not run it (a cmdlet, `&`, a drive path, a program of WINDOWS_ONLY)? An ssh command is the other machine's and is not."""
    s = cmd.strip()
    if is_pane_line(s):
        return False
    toks = _words(s)
    if not toks:
        return False
    w = toks[0]
    if w.lower() == "ssh":
        return False
    return bool(_CMDLET_RX.match(w) or w.startswith(("&", ".\\")) or re.match(r"^[A-Za-z]:\\", w) or w.lower() in WINDOWS_ONLY)


_PANE_START_RX = re.compile(r"^!\s+\S")
# A `!` and a command word in the middle of a line: after a colon ("In PowerShell: ! sala x", "In the pane type: ! sala x") or after a run cue ("type ! sala x"). A `!` stuck to a
# word ("done!", "wow!") or to the next one ("!important") is prose and passes. A fenced `! grep` line and a line starting `! Note:` are false positives, accepted.
def _pane_inline_rx() -> "re.Pattern[str]":
    return _cfg.kw_rx("sc.pane", lambda a: r"(?:(?<![A-Za-z])(?:type|run|enter|execute|paste" + _cfg.kw_pipe(a) + r")\s+|:\s*)(!\s+[A-Za-z./~$_][^\s`]*(?:\s+[^\s`]+)*)", (("step_commands", "pane_cues"),), re.I)


def pane_commands(text: Any) -> list[str]:
    """The pane-form commands a text holds: a line that starts `! ` + a command (after a list marker), a backticked span that does, or a `! ` + command after a colon or a run cue in a line. A `!` that no command follows ("done!", a
    quoted "`! `") is none. The board takes no pane form: a command for the owner on it is `ssh <host> '<command>'` from the owner's Windows machine."""
    out: list[str] = []
    for ln in lines_of(text):
        s = _LEAD_RX.sub("", ln.strip()).replace("**", "").strip()
        if _PANE_START_RX.match(s):
            out.append(s)
        else:
            m = _pane_inline_rx().search(s)
            if m:
                out.append(m.group(1).strip())
        out += [m.group(1).strip() for m in SPAN_RX.finditer(ln) if _PANE_START_RX.match(m.group(1).strip())]
    return out


def _who(who: str = "") -> str:
    """The member a refusal of a step or a command names: `who` (the item's member, from the caller), else model.member_word (the first member's name on a board of one)."""
    return who or _model.member_word()


def _opener(who: str = "") -> str:
    """The name a `<name>:` line of next opens with in a refusal's advice: `who`, else `<member>` on a board of several, the first member's name on a board of one."""
    return who or ("<member>" if len(_members.members()) > 1 else _members.first_name())


def pane_problem(text: Any, where: str = "step", who: str = "") -> str:
    """Why a text is refused for a pane-form command ("" = it holds none). One line that names the field and the fix: the ssh form from his PowerShell."""
    cmds = pane_commands(text)
    if not cmds:
        return ""
    if sala_shell():
        return (f"{where}: a `! ` line (`{_clip(cmds[0])}`) is a command typed into a session's pane, and the board takes none; a command for {_who(who)} is written in backticks "
                f"(or a fenced block) as typed in {shell_place()} (`{other_host_form()}` for another machine), never as a `! ` line")
    if not shell_rule():
        return (f"{where}: a `! ` line (`{_clip(cmds[0])}`) is a command typed into a session's pane, and the board takes none; a command for {_who(who)} is written in backticks "
                "(or a fenced block), never as a `! ` line")
    return (f"{where}: a `! ` line (`{_clip(cmds[0])}`) is a command typed into a session's pane, and the board takes none; a command for {_who(who)} is written \"In PowerShell:\" "
            f"`{bash_fix()}` (the owner's Windows machine, the default; for another host `ssh <host> '<command>'`), never as a `! ` line")


# A value he is told to paste, enter or type must stand alone in backticks, so the board draws it in a copy box (span_kind). The guard reads the text outside code (blank_code), after the verb, to the end of its clause: a URL
# (scheme://), an e-mail address, an absolute or home path, or an id (8 or more letters and digits with both kinds in it, or a UUID) written bare. A value inside backticks, a word, a link's own address ([label](url)) and a
# verb that is a noun or someone else's ("press Enter", "I will paste", "the paste") are not judged.
_PUT_VERB_RX = re.compile(r"(?<![A-Za-z])(?:paste|pastes|pasting|enter|enters|entering|type|types|typing)(?![A-Za-z])", re.I)
_MD_LINK_RX = re.compile(r"\[[^\]]*\]\([^)]*\)")
_ID_RX = re.compile(r"^(?=[A-Za-z0-9]*\d)(?=[A-Za-z0-9]*[A-Za-z])[A-Za-z0-9]{8,}$|^[0-9A-Fa-f]{8}(?:-[0-9A-Fa-f]{4}){3}-[0-9A-Fa-f]{12}$")
_NOT_PUT = frozenset("press hit pressing hitting the a an this that i we will next nightly".split())      # "press Enter", "the paste", "I will paste": no ask to put a value somewhere
_CLAUSE_WORDS = frozenset("and then but or".split())


def unboxed_value(text: Any) -> str:
    """The first value of a text that is written bare after a paste, enter or type verb ("" when none): a URL, an address, a path or an id outside backticks, in the verb's own clause (it ends at a word that closes a clause: and, then,
    but, or, or a word with a stop after it). Code spans, fenced blocks and a link's address are no part of the text read."""
    blank = _MD_LINK_RX.sub(lambda m: " " * len(m.group(0)), blank_code(text))
    for ln in blank.split("\n"):
        for cue in _PUT_VERB_RX.finditer(ln):
            prev = re.search(r"([A-Za-z0-9_'\u2019-]+)\W*$", ln[:cue.start()])
            w = prev.group(1).lower().replace("\u2019", "'") if prev else ""
            if w in _NOT_PUT or w.endswith("'ll"):
                continue
            for tok in ln[cue.end():].split():
                core = tok.rstrip(".,;:!?)")
                if tok.lower() in _CLAUSE_WORDS:
                    break
                if _URL_RX.match(core) or _EMAIL_RX.match(core) or _ABS_PATH_RX.match(core) or _ID_RX.match(core):
                    return core
                if core != tok:
                    break
    return ""


def paste_problem(text: Any, where: str = "next line", who: str = "") -> str:
    """Why a text is refused for a value he is told to paste, enter or type that is not alone in backticks ("" = fine): the board draws a backticked value in a copy box, and a bare one has none. One line that names the field,
    the value and the fix."""
    v = unboxed_value(text)
    if not v:
        return ""
    return (f"{where}: `{_clip(v)}` is a value {_who(who)} is told to paste, enter or type, and it is not alone in backticks; put the value alone in backticks so it shows as a copy box "
            "(a name to click is not a value: write it in bold or plain, without backticks)")


def points_elsewhere(step: Any) -> str:
    """The words of the step that send him to another place ("" when none): found in the step's own words, never inside a command."""
    m = _points_rx().search(prose_of(step))
    return m.group(0) if m else ""


def description_commands(description: Any) -> list[str]:
    """The shell commands a description holds: the command lines of a fenced block tagged sh, bash, shell, powershell, pwsh or console (an untagged fence holds pasted output, and is not
    read), and a backticked span (outside a fence) that looks like a shell command."""
    out: list[str] = []
    fence, shell, body = "", False, []
    for ln in lines_of(description):
        m = FENCE_RX.match(ln)
        if fence:
            if ln.strip() and set(ln.strip()) == {fence[0]} and len(ln.strip()) >= len(fence):
                fence = ""
                if shell:
                    out += [c for c in fence_commands("\n".join(body)) if looks_like_command(c, fenced=True)]
            else:
                body.append(ln)
            continue
        if m:
            fence, shell, body = m.group(1), m.group(2).lower() in SHELL_TAGS, []
            continue
        out += [s.group(1).strip() for s in SPAN_RX.finditer(ln) if looks_like_command(s.group(1))]
    if fence and shell:
        out += [c for c in fence_commands("\n".join(body)) if looks_like_command(c, fenced=True)]
    return out


def added_commands(description: Any, prior: Any) -> list[str]:
    """The commands the description holds that the prior description did not (compared as written, one for one): a write that fixes a typo beside an old command adds none."""
    old = [" ".join(c.split()) for c in description_commands(prior)]
    out: list[str] = []
    for c in description_commands(description):
        k = " ".join(c.split())
        if k in old:
            old.remove(k)
        else:
            out.append(c)
    return out


def _clip(s: str, n: int = 60) -> str:
    s = " ".join(s.split())
    return s if len(s) <= n else s[:n - 1].rstrip() + "…"


def step_commands(step: Any, bodies: bool = True) -> list[str]:
    """The commands of a step that look like shell commands, with every line of a fenced block (a fence is a command block whatever it holds): what the location and bash guards judge."""
    t = str(step or "").strip()
    out: list[str] = []
    if not structured(t):
        return [t] if t.startswith("!") and is_pane_line(t) else [c for c in commands_of(t) if not isinstance(c, PasteValue) and looks_like_command(c)]
    for p in parse(t):
        blocks: list[str] = []
        spans: list[str] = []
        if p.kind == "cmd":
            blocks.append(p.text)
        elif p.kind == "text":
            spans += split_spans(p.text)[1]
        else:
            for it in p.items:
                for x in it.all():
                    spans += split_spans(x.text)[1]
                    blocks += x.fences
        out += [c for c in spans if not isinstance(c, PasteValue) and looks_like_command(c)]
        for b in blocks:
            out += fence_commands(b, bodies)
    return out


def step_carries_command(step: Any, who: str = "") -> str:
    """Why a step is refused for holding a command ("" = it holds none). The step is a one-line summary of what he does; every command he runs goes inside the line of next, opening with his
    name, of the step that runs it, which his Your step block shows in full with a Copy button. One line that names the field, the command and the fix. A backticked label (a button, a menu) is not a command: bold or quotes."""
    pane = pane_problem(step, "step", who)
    if pane:
        return pane
    cmds = step_commands(step) or ([bare_command(step)] if bare_command(step) else [])      # a command in backticks or a fence, or one written bare after a run cue or a place phrase
    if not cmds:
        return ""
    return (f"step: it carries a command (`{_clip(cmds[0])}`); the step is a one-line summary of what {_who(who)} does and holds no command: put the command, with the place it runs, inside the "
            f"\"{_opener(who)}:\" line of next of the step that runs it (in backticks or a ``` block; his Your step block shows that line in full, with a Copy button) and let the step say what he does; "
            "a button or menu label is not a command: use bold or quotes, not backticks")


def command_problem(step: Any, where: str = "step", roster: "set[str] | None" = None, who: str = "") -> str:
    """Why the step's commands are refused ("" = fine): bash for the host, or no word that says where they run. One line. `where` is the field the text names in the refusal: "step", or
    "next line" for a next line that starts with the owner's name (model_guards): the same judgement, the same text. `roster`: the session names (casefolded) a run cue may follow without being his."""
    pane = pane_problem(step, where, who)
    if pane:
        return pane
    bare = bare_command(step, roster)
    if bare:
        return f"{where}: the command `{_clip(bare)}` is not in backticks; put the command in backticks (or a fenced block) so the board shows a copy box"
    cmds = step_commands(step)
    if not cmds:
        return ""
    host = bash_host() or "the Linux host"
    if sala_shell():
        for c in step_commands(step, bodies=False):      # the lines inside a quote or heredoc an ssh line opened are the other machine's
            if windows_only(c):
                return (f"{where}: `{_clip(c)}` is PowerShell or Windows, and {_who(who)}'s steps run in {shell_place()}, which is bash on {host}; write it as a bash command, "
                        f"or for another machine as `{other_host_form()}` (the command in quotes is that machine's); a button or menu label is not a command: use bold or quotes, not backticks")
        return other_machine_problem(step, where, who, step_commands(step, bodies=False))
    if not shell_rule():
        return ""
    for c in cmds:
        if bash_for_host(c):
            return (f"{where}: `{_clip(c)}` is bash for {host}, and {_who(who)}'s steps run in PowerShell on the owner's Windows machine; write it \"In PowerShell:\" `{bash_fix()}` (or, if this is a Windows path, say so); a button or menu label is not a command: use bold or quotes, not backticks")
    prose = prose_of(step)
    shell = [c for c in cmds if not is_pane_line(c)]
    if shell and not _win_rx().search(prose):
        start = "start with \"In PowerShell:\"" if where == "step" else f"write `{_opener(who)}: In PowerShell: …`"
        return (f"{where}: it has a command but does not say where it runs; {start} (the owner's Windows machine, the default for every shell command of the owner's; "
                f"for {host} write the command as `{bash_fix()}`), a terminal on {host} is not a place; a button or menu label is not a command: use bold or quotes, not backticks")
    return ""


OWNER_STATES = ("your-step", "your-call")      # the states that are his move: the item page draws his step or his ask for them
_LEAD = r"[ \t]*(?:[-*+\u2022][ \t]+)*"                  # an indent and any bullet markers a line may open with
_STEP_LINE_RX = re.compile(rf"^{_LEAD}\d{{1,3}}[.)][ \t]+(\S.*)$")      # `1. x`, `2) x`, `- 3. x`
_PANE_LINE_RX = re.compile(rf"^{_LEAD}!(?:[ \t]+\S.*)$")                # `! cmd`, `- ! cmd`


def owner_facing(item: dict[str, Any]) -> bool:
    """Is the open item his to move: the owner is its stored mover, or its state (stored, else derived from its fields) is one that is his move (your-step, your-call), or its needs hold his
    decision even with no state or mover stored? The item page shows such an item's step or ask first, and its description is the Background, never steps."""
    if is_completed(item):
        return False
    from stackshot.model import states as _states      # states imports this module, so it is read when called
    m = meta_of(item)
    s, _derived = _states.of(item)
    return s in OWNER_STATES or _members.is_member(_model.norm_who(m.get("mover"))) or "decision" in _states.kinds_of(m)


def _outside_fences(description: Any) -> list[str]:
    """The lines of a description that are not inside a fenced block (a fence holds pasted output or commands, judged elsewhere) and not a fence line."""
    out: list[str] = []
    fence = ""
    for ln in lines_of(description):
        if fence:
            if ln.strip() and set(ln.strip()) == {fence[0]} and len(ln.strip()) >= len(fence):
                fence = ""
            continue
        m = FENCE_RX.match(ln)
        if m:
            fence = m.group(1)
            continue
        out.append(ln)
    return out


def _unmatched(lines: list[str], rx: "re.Pattern[str]", prior: list[str] | None) -> list[str]:
    """The lines matching `rx` (their text after the marker, spaces collapsed) that `prior` did not hold, one for one; prior None = all of them."""
    mine = [" ".join(m.group(1).split()) if m.groups() else " ".join(ln.split()) for ln in lines if (m := rx.match(ln))]
    if prior is None:
        return mine
    old = [" ".join(m.group(1).split()) if m.groups() else " ".join(ln.split()) for ln in prior if (m := rx.match(ln))]
    out: list[str] = []
    for t in mine:
        if t in old:
            old.remove(t)
        else:
            out.append(t)
    return out


def description_steps(description: Any, prior: Any = None) -> tuple[list[str], list[str]]:
    """(the numbered lines, the `! ` lines) a description holds outside a fenced block; with `prior` (the description a write replaces) only those the prior did not hold (compared as written
    after the marker, one for one), so a typo fixed beside an old line adds none. A numbered line is `1.` or `2)` at a line's start, after any bullet marker."""
    cur = _outside_fences(description)
    old = None if prior is None else _outside_fences(prior)
    return _unmatched(cur, _STEP_LINE_RX, old), _unmatched(cur, _PANE_LINE_RX, old)


def problem(item: dict[str, Any], prior_description: Any = None, step_set: bool = False) -> str:
    """Why the item, as a write leaves it, is refused ("" = fine). Two judgements, one line each that names the field and the fix:
    - an item that is his to move (owner_facing: he is its mover, its state is your-step or your-call, stored or derived, or its needs hold his decision): its description is the item's background and holds no steps, so a numbered line (`1.`, `2)`)
      or a `! ` line in it is refused, pointing at step. Every other item keeps an agent's ordinary multi-step description (the narrowest form of "never steps");
    - an item in your-step with him as the mover: also a shell command in the description, a step that points elsewhere, or a step whose commands are bash for the host or do not say where they run.
    `prior_description` (a write that sets the description passes the one it replaces): only what the write adds or changes is judged, so a typo fixed beside an old command passes; None judges the
    whole description as stored (a write that leaves it alone, the report). `step_set` (the write sets the step): the step it sets carries no command, whatever the place it names; a step stored
    before that rule keeps the old judgement (a command needs a place, and bash for the host the ssh form) on the writes that leave it alone, until it is rewritten as a summary."""
    if not owner_facing(item):
        return ""
    who = _model.item_name(item.get("metadata"))
    numbered, bangs = description_steps(item.get("description"), prior_description)
    owner = _draft.owner_steps(item)
    cmds = []
    if owner:
        cmds = description_commands(item.get("description")) if prior_description is None else added_commands(item.get("description"), prior_description)
    if cmds:
        return (f"description: it holds a shell command (`{_clip(cmds[0])}`); a command {_who(who)} runs goes inside the \"{_opener(who)}:\" line of next of the step that runs it, in backticks or a fenced block "
                "(his Your step block draws it there with a Copy button), never in the description; if it is not a command he runs, drop the backticks or the fence")
    if numbered:
        return (f"description: it holds numbered steps (\"{_clip(numbered[0], 40)}\"); the description is the item's Background and never holds steps: what {_who(who)} does goes in \"{_opener(who)}:\" lines of next (his page draws them first, in Your step, under the state line) and step= is a one-line summary of them; "
                "if these are not steps for him, write them as `- ` bullets without numbers")
    if bangs:
        return (f"description: it holds a `! ` line (\"{_clip(bangs[0], 40)}\"), a command typed into a session's pane, and the board takes none; a command for {_who(who)} goes inside the \"{_opener(who)}:\" line of next of the step that runs it" + (f", written \"In PowerShell:\" `{bash_fix()}`" if shell_rule() else f", written as typed in {shell_place()} (`{other_host_form()}` for another machine)" if sala_shell() else "") + ", "
                "never in the description")
    if not owner:
        return ""
    step = (meta_of(item)).get("step")
    hit = points_elsewhere(step)
    if hit:
        return (f"step: it points elsewhere (\"{hit}\"); the step is a one-line summary of what {_who(who)} does and may name his Next line, but never the description or \"below\": "
                f"say what he does in the step, and put what he runs inside the \"{_opener(who)}:\" line of next of the step that runs it")
    return step_carries_command(step, who) if step_set else command_problem(step, who=who)
