"""wait_end.py: an open item whose next line waits in words for something nothing tells the item has happened, and what the server does about it.

A line of `next` that says "wait for item 812 to close", "once PR #7 is released", "when hp-box is back online" or "wait for the reply in <link>" is a wait, but the item stores none of it: no `after`, no event or anchor wait, no step proof. Nothing
then tells the item the wait ended, so it sits as work until somebody notices. The write guards refuse new lines of this shape; this module finds the legacy ones and the ones another session wrote, for the ten-minute filing pass
(audit_checks.wait_end_gaps reads the items with it, audit_run.wait_end_pass acts, service/wait_fixes._wait_end_fix writes).

The gaps (each a `Gap`, `kind` in KINDS), read from the mover's own open steps and the steps that name nobody (another session's step and the owner's are never read):

  item      the line defers on an open item (`<id_prefix()>#N`) the item's `after` does not name: fix `after`
  pr        the line waits for a pull request's merge or release: fix an event wait (`pr_merged` / `pr_released`) when the line is the item's only open step, a step proof when it is a pure wait step among other work
  box       the line waits for a machine of the fleet to come online: fix a `box_online` event wait
  url       the line waits for something in a link the anchors tool takes: fix an anchor wait (the link is added as an anchor scoped to the item)
  stored    the item stores a wait no watcher can end (watchers.can_end): fix only what is derivable (a backstop day, the one anchor the item has), else ask. Two more shapes of a waiting item are asked about
            under this kind, with the write that repairs them (Gap.fix) and never a fix of the server's: one with no wait_kind that nothing wakes (watchers.nothing_wakes: a bare ask_by, an end date nobody
            reads, no date at all), and one whose date passed OVERDUE_S ago while it still waits
  delivery  a step that delivers a pull request (`ship PR #7`) and carries no proof: fix its `step_proof` when delivery is the whole step
  event     the wait is for an event no event type reports (a scheduled job, an upstream release, a CI or deploy finishing, a service coming back): a message to the builder, never a fix

The same words are read in the status line of an own open step (`steps[i].tag`, the `work` text; `line_gaps(tag=True)`: item, pr, box and url only, never a proof), and in Korean as well as English. A status line that names a pull request with a waiting word in its sentence (either order, any comma clause: `_implicit_wait`) and no merge or release word is a pr gap for the merge (a CI or review wait); one that waits on CI, a review or a person with nothing to name has no gap, but `unread_wait_hint` gives the idle line a template. An item-level fix
is also made when the item's other open step only follows the same wait (`follows_only`). `idle_hint` gives the update call for the hourly idle line and the mover tell.

A gap the server cannot fix with certainty is a question to the mover (the `wait-end` finding), never a guess: an "or", several items, a bare `#n` the item is not anchored to, a machine or pull request that is not what the line seems to
say, an item with other work open. An item waits only wholly, so an item-level fix needs the line to be the item's only open step. An item that is held, already waits, or is moved by the owner is never fixed by its lines; a fix the mover sends back
(clear_after, clear_wait, step_proof=none) is recorded by token (server_fixes.WAIT_END) and the line is left alone. A waiting item that the owner, nobody or an outside party moves is read only for a wait nothing ends or a date that passed, as a question.

Pure functions of strings, dicts and the `Facts` a caller hands in: no server import, no clock read except `now` passed in."""
from __future__ import annotations

import datetime as dt
import hashlib
import re
from typing import Any, Callable, NamedTuple

from stackshot.anchors import anchors as _anc
from stackshot.core import config as _cfg
from stackshot.github import ghsync as _gh
from stackshot.waits import event_waits as _ew
from stackshot.model import model_guards as _mg
from stackshot.waits import server_fixes as _sf
from stackshot.model import step_proof as _sp
from stackshot.model import steps as _steps
from stackshot.waits import watchers as _watch
from stackshot.waits import waiting as _wt
from stackshot.core.text import one_line
from stackshot.core.nums import number_or_zero

ITEM, PR, BOX, URL, STORED, DELIVERY, EVENT = "item", "pr", "box", "url", "stored", "delivery", "event"
KINDS = (ITEM, PR, BOX, URL, STORED, DELIVERY, EVENT)
EVENT_MISSING = "event-missing"      # the category of the message to the builder
FIX_CAP = 10                         # fixes one pass makes at most (the rest wait for the next pass)
OVERDUE_S = 86400.0                  # a wait's date counts as passed only this long after it fell due: on the day itself the wake pass is about to take the item


class Facts(NamedTuple):
    """What the detector reads of the world, handed in by the caller (the server hands in the real ones; a scenario its own). `machines`: lower-case host or fleet name → fleet name; `online`: the fleet names (lower case) whose
    puller checked in lately; `own_repo` and `released`: this repository and the lower-case names of [released.repos]; `item_prs(gid)`: the "owner/repo#n" pull requests the item is anchored to; `item_anchors(gid)`: the URLs
    of the anchors scoped to the item; `anchor_url(url)`: whether the anchors tool takes the link; `old_off`: the old wake pass stands down for the items no watcher watches; `paused`: every wake is held ([model] pause)."""
    machines: dict = {}
    online: frozenset = frozenset()
    own_repo: str = ""
    released: frozenset = frozenset()
    item_prs: Callable[[str], Any] = lambda gid: ()
    item_anchors: Callable[[str], Any] = lambda gid: ()
    anchor_url: Callable[[str], bool] = lambda url: False
    old_off: bool = False
    paused: bool = False


class Gap(NamedTuple):
    """One line (or one stored wait) with nothing to end it. `plan` = {} for a question only, else what the server sets: {"op": after | event | anchor | proof | backstop | anchor_pick, ...}. `evidence` is the finding's words;
    `token` binds a fix (and a mover's no) to the line; `fix`, when given, is the finding's fix line (the write that repairs the item) in place of the category's general one."""
    kind: str
    pos: int
    line: str
    entity: str
    evidence: str
    plan: dict
    token: str
    cls: str = ""
    fix: str = ""


def _clip(text: Any, n: int = 80) -> str:
    t = one_line(text)
    return t if len(t) <= n else t[:n - 1].rstrip() + "…"


def line_hash(text: Any) -> str:
    """8 hex of the whole step (every non-blank line, marker and bold marks off): an edit to a continuation line is a new fact as much as an edit to the first. A token made from the first line alone
    (an earlier shape) simply no longer matches and goes stale: the line is read as new once."""
    body = "\n".join(_steps.key(ln) for ln in str(text or "").splitlines() if ln.strip())
    return hashlib.sha1(body.encode("utf-8")).hexdigest()[:8]


def token(kind: str, entity: str, text: Any) -> str:
    """`<kind>:<entity>|<8 hex of the step's text>`: a changed step or a changed entity is a new fact."""
    return f"{kind}:{entity}|{line_hash(text)}"


def kind_of_token(tok: str) -> str:
    return str(tok).split(":", 1)[0]


def sent_back(meta: dict[str, Any], kinds: "tuple[str, ...]") -> None:
    """The mover sends a wait the server set back (clear_after, clear_wait, step_proof "none"): each token of the given kinds that server_fixes marks for WAIT_END is unmarked and declined, so the
    server leaves that line alone until its words change."""
    for tok in _sf.mark_tokens(meta, _sf.WAIT_END):
        if kind_of_token(tok) in kinds:
            _sf.unmark(meta, _sf.WAIT_END, tok)
            _sf.decline(meta, _sf.WAIT_END, tok)


# ---------------------------------------------------------------------------------------------------------------- which lines are read
def own_steps(meta: dict[str, Any], mover: str, same: Callable[[str, str], bool]) -> list[tuple[int, str]]:
    """[(1-based position in the checklist, the step as written)] of the open steps the mover owns or that name nobody. Another session's step and the owner's are the openers' to word, never read here."""
    out: list[tuple[int, str]] = []
    cl = _steps.view(meta)
    for i in _steps.open_order(cl):
        s = cl[i]
        who = _steps.opener(s["text"])
        if who and not same(who, mover):
            continue
        if _steps.is_his(s["text"], unnamed_is_his=False):
            continue
        out.append((i + 1, s["text"]))
    return out


def other_after(view: list[dict[str, Any]], pos: int, mover: str, same: Callable[[str, str], bool]) -> bool:
    """Is an open step of another session (named, not the mover, not the owner's) lined after the step at stored number `pos` (its slot in `view`, the number printed)? After is the order of the lines of next
    (steps.open_order): an old open step an update lists again keeps a low slot, so a lower slot is not a line above. A step that is not open has no line: the slots after it count."""
    order = _steps.open_order(view)
    at = order.index(pos - 1) if pos - 1 in order else -1
    later = order[at + 1:] if at >= 0 else [n for n in order if n + 1 > pos]
    return any(_steps.opener(view[n]["text"]) and not same(_steps.opener(view[n]["text"]), mover) and not _steps.is_his(view[n]["text"], unnamed_is_his=False) for n in later)


def body_of(text: Any) -> str:
    """The step on one line without its opener: the words the patterns read."""
    lines = [ln.strip() for ln in str(text or "").splitlines() if ln.strip()]
    if not lines:
        return ""
    head = _steps.strip_opener(lines[0])
    return " ".join([head, *lines[1:]])


_WAITW = re.compile(r"\b(?:wait(?:s|ing|ed)?|await(?:s|ing|ed)?|until|till|once|when|after|pending|blocked)\b", re.I)
_WAIT_ON = re.compile(r"\b(?:wait(?:s|ing|ed)?\s+(?:for|on)|await(?:s|ing|ed)?|until|till|once|after|when|pending|blocked on)\b", re.I)
_WAIT_ON_TAG = re.compile(r"^\W*(?:[\w .-]{0,24}:\s*)?(?:(?:it|this|step\s*\d+)\s+)?(?:(?:is|are|currently|still)\s+)*(?:held(?:\s+(?:until|for|on))?|on\s+hold|hold(?:ing)?\s+(?:for|until|on)|follows|(?:fold|roll)s\s+into|blocked\s+by|depends\s+on|gated\s+(?:on|by))\b", re.I)      # a status line states a wait in fewer words ("held until", "follows ledger stage 3", "folds into the ledger"): read only there, and only as the STATE the line opens with (the present tense: not "following the approach of", "folded into", "follows the pattern of")
_PAST_BEFORE = re.compile(r"\b(?:rebased|rebasing|fixed|finished|deployed|built|tested|verified|implemented|updated|done|merged|closed)\b", re.I)      # a past word of the clause: before a bare "after" / "once" / "when" ("rebased after 812, verifying": it is past the id), or between a waiting word and the id; one of an earlier clause ("Fixed the parser, held until board 812 merges") is read by neither
_PAST_AFTER = re.compile(r"(?:(?:had|was|were|already)\s+)?(?:landed|merged|closed|changed|shipped|released|finished|completed|resolved|fixed|done|passed|updated|built|tested|verified|implemented|deployed|rebased|ended)\b", re.I)      # right after the id: "after 812 landed", "after item 812 changed the schema", "Done after board 812 merged": it happened ("until 812 is merged" and "(already in review)" do not start with one)
_HOW_WORK = re.compile(r"\b(?:pattern|approach|work|design|convention|example|style|format|way|method|model|rules?|spec|lead)\b", re.I)      # "follows the pattern of board N": how the work is done, not a wait
# Korean, as escapes (no Hangul in the source). The waiting word comes AFTER the thing waited on ("<ref> <after / until / when it closes>"), or names the wait before it ("on hold: <ref>").
_KO_WAIT = re.compile(r"\ub300\uae30|\uae30\ub2e4|\ubcf4\ub958|\ub9c9\ud600|\ub9c9\ud798|\ucc28\ub2e8|\uc120\ud589|\uc758\uc874|\ud6c4\uc18d|\ud6c4\ud589")      # wait, wait for, on hold, blocked (twice), blocked off, prerequisite, depends on, follow-up (twice)
_KO_AFTER_REF = re.compile(r"\ub418\uba74|\uc9c0\uba74|\ub05d\ub098\uba74|\ub2eb\ud788\uba74|\ub530\ub77c|\ud569\uccd0|" + _KO_WAIT.pattern)      # when it is, when it becomes, when it ends, when it closes, following, and the waiting words (and: merged into)
_KO_NO_WAIT = re.compile(r"\ud574\uc81c|\ubd88\ud544\uc694|\uc5c6|\ub05d\ub0ac|\ub05d\ub0a8|\ud480\ub838|\uc885\ub8cc|\uc54a|(?:(?<![\uac00-\ud7a3])|(?<=\ub300\uae30|\uae30\ub2e4|\ubcf4\ub958|\ub9c9\ud600|\ub9c9\ud798|\ucc28\ub2e8|\uc120\ud589|\uc758\uc874|\ud6c4\uc18d|\ud6c4\ud589))\uc548\s*\ud568(?![\uac00-\ud7a3])|\uc644\ub8cc|\ud588\uace0|\ud588\ub2e4|\ud588\uc2b5|\ub410|\ub418\uc5c8|\ud588\uc74c|\ub9c8\uccd0|\ub9c8\uccd4|\uc5b4\uc81c|\uc774\ubbf8|(?:\uac80\uc99d|\uc9c4\ud589|\uc791\uc5c5|\uad6c\ud604|\uc218\uc815|\ud14c\uc2a4\ud2b8|\ud655\uc778|\uc870\uc0ac|\uc791\uc131)\s*\uc911")      # lifted, not needed, none / without, ended (twice), freed, finished, not, "not doing" (the Korean for "not waiting for deploy" ends in it); done, did (four forms), became, finished (twice), yesterday, already; "<work> in progress" (verifying, working, building, fixing, testing, checking, researching, writing): a clause with one of them says the wait is over, none, past or only the way the work goes
_KO_ADJ = re.compile(r"^\s*[\uac00-\ud7a3]?\s*(?:\uc774\ud6c4|\ud6c4(?:\uc5d0|(?![\uac00-\ud7a3]))|\ub4a4|\uae4c\uc9c0)")      # a bare "after" / "until" counts only right after the id ("<id> after", "<id> until"): "<id> fix, then verify after" is not a wait on the id
_KO_CLAUSE_END = re.compile(r"[.;!?\n,]")
_ITEM_WORD = _gh.NamedRx(r"(?<![\w#/-])(?:item|<B>)\s*#?(\d+)\b", re.I)      # "item 100", "board 100": read as an item of this board on a status line only (a line of next that says "item 3 of the list" is prose)


def _past_before(seg: str, m: re.Match[str]) -> bool:
    """Does a past word make the waiting word `m` of `seg` no wait: one between it and the id, or (for a bare "after" / "once" / "when", which read as past or as future) one earlier in its own comma clause."""
    if _PAST_BEFORE.search(seg[m.end():]):
        return True
    return m.group(0).lower() in ("after", "once", "when") and bool(_PAST_BEFORE.search(seg[:m.start()].split(",")[-1]))


def _wait_before(plain: str, start: int, reach: int = 90, tag: bool = False, end: int = -1) -> bool:
    """Does a waiting word stand in the clause before `start` (not negated)? `tag`: a status line, which also reads "held until", "on hold", "follows" and "blocked by", and takes a past word (see `_past_before`,
    `_PAST_AFTER`) as the line telling what happened."""
    seg = plain[max(0, start - reach):start]
    seg = re.split(r"[.;!?\n]", seg)[-1]
    if end < 0:
        end = start + len(re.match(r"[^\s,;.]*(?:\s+\d+)?", plain[start:]).group(0))      # the id's end when the caller has none ("board 100", or the id with a hash)
    if tag and re.match(r"\s+", plain[end:end + 60]) and _PAST_AFTER.match(plain[end:end + 60].lstrip()):
        return False      # "after item 100 changed the schema": the id's own news, not a wait on it. Only a verb RIGHT after the id counts: after a comma, stop, dash or bracket it is a new clause ("Waiting for board 100, built the rest")
    for m in _WAIT_ON.finditer(seg):
        if not _mg._negated(seg, m.start()) and not (tag and _past_before(seg, m)):
            return True
    if tag:
        parts = seg.split(",")
        for i in range(len(parts)):      # a status line opens with its state, but may follow an earlier clause ("Deployed to staging, blocked by board 812")
            cand = ",".join(parts[i:])
            m = _WAIT_ON_TAG.match(cand)
            if m and not _HOW_WORK.search(cand[m.end():]) and not _HOW_WORK.search(_KO_CLAUSE_END.split(plain[start:start + 40])[0]) and not _PAST_BEFORE.search(cand[m.end():]):
                return True
    return bool(_KO_WAIT.search(seg)) and not _KO_NO_WAIT.search(seg)


def _wait_after(plain: str, start: int, reach: int = 40) -> bool:
    """Does a waiting word of Korean follow `start` in its clause (a comma, a stop or a line end ends it) with nothing in it that says the wait is over?"""
    seg = _KO_CLAUSE_END.split(plain[start:start + reach])[0]
    return bool(_KO_AFTER_REF.search(seg) or _KO_ADJ.match(seg)) and not _KO_NO_WAIT.search(seg)


def _item_refs(text: Any, tag: bool = False) -> list[tuple[str, list[str]]]:
    """[(line, [<id_prefix()>#N ...])] of the lines that wait on an open item in words: the deferrals model_guards reads (once, after, when, until ... board#N), a waiting word right before the id ("wait for board#N",
    "waiting on board#N", "pending board#N") or, in Korean, after it ("board#N <after / until>"), not negated. One entry per line, the ids in the order written. `tag`: a status line, which also names an item as "item N"
    and reads "held until", "follows" and "blocked by" as waiting words."""
    out: dict[str, list[str]] = {}
    for line, refs in _mg.deferral_refs(text):
        out.setdefault(line, []).extend(r for r in refs if r not in out.get(line, []))
    for raw in str(text or "").splitlines():
        line = " ".join(raw.split())
        if not line or line.startswith("("):
            continue
        plain = _mg._plain(line)
        found = [(m.start(), m.end(), m.group(1)) for m in _mg._BOARD_REF_RX.finditer(plain)]
        if tag:
            found += [(m.start(), m.end(), m.group(1)) for m in _ITEM_WORD.finditer(plain)]
        for start, end, n in sorted(found):
            ref = f"{_gh.id_prefix()}#{n}"      # as ghsync.index_by_forms keys an item on this board
            if (_wait_before(plain, start, tag=tag, end=end) or _wait_after(plain, end)) and ref not in out.get(line, []):
                out.setdefault(line, []).append(ref)
    return list(out.items())


# ---------------------------------------------------------------------------------------------------------------- pull requests
_REPO_REF = re.compile(r"(?<![\w/.-])([\w.-]+/[\w.-]+)#(\d+)\b")
_PR_URL = re.compile(r"https?://github\.com/([\w.-]+/[\w.-]+)/pull/(\d+)", re.I)
_BARE_PR = re.compile(r"(?:\b(?:PR|pull request)s?\s*#?(\d+)\b)|(?<![\w/#-])#(\d+)\b", re.I)      # a # after a word character or a hyphen is no bare PR: ab-#7 is a board id (a board name may end in a hyphen)
_EV_RELEASED = re.compile(r"\b(?:released?|live|ship(?:s|ped)?|deploy(?:s|ed)?|go(?:es)?\s+live)\b|\ub9b4\ub9ac\uc2a4|\ubc30\ud3ec|\ucd9c\uc2dc", re.I)      # the Korean: release, deploy, launch
_EV_MERGED = re.compile(r"\b(?:merged?|merges|lands?|landed)\b|\uba38\uc9c0|\ubcd1\ud569", re.I)      # the Korean: merge (loanword), merge (own word)
_RELEASE_NAME = re.compile(r"\b(?:release|deploy(?:ment)?|live)[\s-]+(?:fix|script|job|workflow|gate|check|queue|pipeline|change|pr|step|tool(?:ing)?|bug)\b", re.I)      # a release word that only names what is changed ("the merge of the deploy fix")
_WAIT_WORD = re.compile(r"\b(?:wait(?:s|ing)?|await(?:s|ing)?|pending)\b|\ub300\uae30|\uae30\ub2e4", re.I)      # the plain waiting words (wait, await, pending; Korean: wait, wait for): a status line that names a pull request with one and with no merge or release word waits for its merge
_PURE_WAIT = re.compile(
    r"wait(?:s|ing)?\s+(?:for|on|until)\s+(?:the\s+)?(?:(?:PR|pull request)\s*)?(?:#\d+|[\w.-]+/[\w.-]+#\d+|https?://github\.com/\S+?/pull/\d+)"
    r"(?:\s+(?:to\s+|is\s+|gets\s+|has\s+)?(?:be\s+|been\s+)?(?:merge|merged|release|released|land|landed|lands|live|ship|shipped|deployed|go live))?\s*\.?", re.I)


_SENTENCE_END = re.compile(r"[.;!?\n](?=\s|$)")      # a stop ends a sentence only before a space or the end: not the dots of a version, a host or a file name
_PR_REF_TEXT = re.compile(r"(?:(?:PR|pull request)s?\s*#?)?[^\s,;)]+", re.I)
_PR_TOPIC_AFTER = re.compile(r"\s+(?:notes?|description|body|thread|comments?|title|diff|discussion|labels?)\b", re.I)      # "the 5pm sync with PR 1247 notes": the pull request is the topic of what is waited for
_PR_TOPIC_BEFORE = re.compile(r"\b(?:with|about|regarding|re)\s+(?:the\s+)?$", re.I)
_WAIT_OVER = re.compile(r"\b(?:over|ended|cleared|lifted|no\s+longer)\b", re.I)


def _implicit_wait(plain: str, start: int) -> bool:
    """Does the sentence of the pull request that starts at `start` hold a wait word that waits for it (a status line that names no merge or release)? The wait word may come before or after it, in the same comma clause or another
    of the sentence, but not in another sentence. It is no wait when the clause of the wait word negates it, is past or says it is over, when the pull request is only the topic of what is waited for, or when the
    clause waits on a person and names no CI or review and not the pull request."""
    ends = [m.end() for m in _SENTENCE_END.finditer(plain[:start])]
    lo = ends[-1] if ends else 0
    m_end = _SENTENCE_END.search(plain, start)
    hi = m_end.start() if m_end else len(plain)
    ref_end = start + len(_PR_REF_TEXT.match(plain, start).group(0)) if _PR_REF_TEXT.match(plain, start) else start
    if re.match(r"\s+", plain[ref_end:ref_end + 60]) and _PAST_AFTER.match(plain[ref_end:ref_end + 60].lstrip()):
        return False      # "PR 1247 merged already": the pull request's own news, as for an item (`_wait_before`)
    if _PR_TOPIC_AFTER.match(plain[ref_end:hi]) or _PR_TOPIC_BEFORE.search(plain[lo:start]):
        return False
    pos = lo
    for clause in plain[lo:hi].split(","):
        c_lo, pos = pos, pos + len(clause) + 1
        for m in _WAIT_WORD.finditer(clause):
            if _mg._negated(clause, m.start()) or _KO_NO_WAIT.search(clause) or _PAST_BEFORE.search(clause[m.end():]) or _WAIT_OVER.search(clause):
                continue
            if _PERSON_WAIT.search(clause) and not _CI_REVIEW.search(clause) and not c_lo <= start < c_lo + len(clause):
                continue      # "<pull request> review passed, waiting for Kim's reply": the wait is on the person, not on the merge
            return True
    return False


def pr_refs(text: str) -> list[tuple[str, int, str]]:
    """The pull requests a line names → [(repo as written ("" for a bare #n), n, position-in-line start)], URL and `owner/repo#n` forms first, then a bare PR #n."""
    out: list[tuple[str, int, int]] = []
    cut = text
    for m in _PR_URL.finditer(text):
        out.append((m.group(1), int(m.group(2)), m.start()))
        cut = cut[:m.start()] + " " * (m.end() - m.start()) + cut[m.end():]
    for m in _REPO_REF.finditer(cut):
        out.append((m.group(1), int(m.group(2)), m.start()))
        cut = cut[:m.start()] + " " * (m.end() - m.start()) + cut[m.end():]
    for m in _BARE_PR.finditer(cut):
        out.append(("", int(m.group(1) or m.group(2)), m.start()))
    return out


def _pr_event(body: str) -> str:
    """The event the line waits for: pr_released / pr_merged, "" when it names none (or both: which one is the mover's to say)."""
    rel, mer = _EV_RELEASED.search(body), _EV_MERGED.search(body)
    if rel and mer:
        return ""
    return _sp.PR_RELEASED if rel else _sp.PR_MERGED if mer else ""


def stamped(meta: dict[str, Any], *fields: str) -> dict[str, float]:
    """The pull requests an item records under `fields` (merged_at, merged_seen, live_at, live_seen) → {key under the repository's current name: its time, 0 where the field keeps none}."""
    out: dict[str, float] = {}
    for field in fields:
        stored = meta.get(field)
        for k in stored if isinstance(stored, (dict, list)) else ():
            repo, _, n = str(k).rpartition("#")
            key = f"{_cfg.canon_repo(repo)}#{n}"
            out[key] = max(out.get(key, 0.0), number_or_zero(stored[k]) if isinstance(stored, dict) else 0.0)
    return out


def awaited_prs(kind: str, anchor: Any, event: Any, own_repo: str = "") -> tuple[frozenset[str], str]:
    """What pull requests a stored anchor or event wait waits for → ({"owner/repo#n"}, pr_merged | pr_released); (frozenset(), "") when it names none that can be told apart. An event wait: the one its
    phrase names (a bare #n is `own_repo`'s). An anchor wait, only where its event words name a merge or a release: the pull request its anchor is (an issue is none); else every one the words name (a bare #n is the anchor's repository's)."""
    if kind == "event":
        try:
            spec = _ew.resolved(_ew.parse(event), own_repo, _cfg.canon_repo)
        except _ew.EventWaitError:
            return frozenset(), ""
        return (frozenset({spec.key}), spec.kind) if spec.kind in _ew.PR_KINDS else (frozenset(), "")
    if kind != "anchor":
        return frozenset(), ""
    words = str(event or "")
    if not (_EV_MERGED.search(words) or _EV_RELEASED.search(words)):
        return frozenset(), ""      # "a maintainer's reply": the wait is for no merge, whatever its anchor is
    what = _sp.PR_RELEASED if _EV_RELEASED.search(_RELEASE_NAME.sub(" ", words)) else _sp.PR_MERGED
    url = _anc.split_fragment(str(anchor or ""))[0]
    aid = _anc.anchor_id(url) or ""
    repo, _, n = aid.removeprefix("github:").partition("#") if aid.startswith("github:") else ("", "", "")
    issue = bool(n) and "/issues/" in url
    if n and not issue:
        return frozenset({f"{_cfg.canon_repo(repo)}#{int(n)}"}), what
    repo = repo.partition("@")[0]
    refs = [(r or repo, num) for r, num, _at in pr_refs(words) if not (issue and num == int(n) and _cfg.canon_repo(r or repo) == _cfg.canon_repo(repo))]
    if not refs or not all(r for r, _num in refs):
        return frozenset(), ""
    return frozenset(f"{_cfg.canon_repo(r)}#{num}" for r, num in refs), what


def _resolve_pr(repo: str, n: int, anchored: Any, facts: Facts) -> tuple[str, str]:
    """(the pull request as "owner/repo#n" with the repository lower-cased, why not). A bare #n counts only when the item is anchored to that pull request (the precedent: the step-proof words), else it is the mover's to name."""
    if repo:
        return f"{repo.lower()}#{n}", ""
    hits = sorted(k for k in anchored if k.rpartition("#")[2] == str(n))
    if len(hits) == 1:
        return hits[0].lower(), ""
    return "", f"a bare #{n} is not anchored to the item, so it may be any repository's: name it as owner/repo#{n}"


def _pr_kind_for(kind: str, key: str, facts: Facts) -> str:
    """A foreign repository's pull request is never released by this server's release path unless [released.repos] lists it: wait for its merge (the rule step_proof.proof_gaps uses)."""
    repo = key.rpartition("#")[0].lower()
    if kind == _sp.PR_RELEASED and facts.own_repo and repo != facts.own_repo.lower() and repo not in facts.released:
        return _sp.PR_MERGED
    return kind


# ---------------------------------------------------------------------------------------------------------------- the event classes no event type reports
_CLASSES = (
    ("a scheduled job's run", re.compile(r"\b(?:nightly|cron|scheduled)\b[^.;]{0,30}\b(?:run|job|batch)\b|\bnext\s+(?:nightly|scheduled)\s+(?:run|job)\b|\b(?:the\s+)?[\w.-]+\s+job\s+(?:runs|finishes|completes|has\s+run)\b", re.I)),
    ("an upstream release", re.compile(r"\b(?:upstream|vendor|library)\b[^.;]{0,40}\b(?:release[sd]?|ships?|publishes?|new\s+version)\b|\bnew\s+(?:version|release)\s+of\s+\S+", re.I)),
    ("a CI run or deploy finishing", re.compile(r"\b(?:CI|build|deploy(?:ment)?|pipeline)\s+(?:run\s+)?(?:is\s+|to\s+)?(?:finish\w*|complet\w*|green|done|passes?|succeed\w*)\b", re.I)),
    ("a service coming back healthy", re.compile(r"\b(?:service|server|endpoint|site|api)\s+(?:is\s+|to\s+)?(?:healthy|back\s+up|up\s+again|recovers?|recovered)\b", re.I)),
)


def event_class(body: str) -> str:
    """The class of event a line waits for that no event type reports ("" when none): a scheduled job's run, an upstream release, a CI run or deploy finishing, a service coming back."""
    for name, rx in _CLASSES:
        m = rx.search(body)
        if m and not _mg._negated(body, m.start()):
            return name
    return ""


# ---------------------------------------------------------------------------------------------------------------- boxes
_BOX_UP = re.compile(r"\b(?:online|back\s+up|comes?\s+back|is\s+up|reachable|powered\s+on|boots?|returns?)\b", re.I)
_BOX_NAME = re.compile(r"\b(?:wait(?:s|ing)?\s+(?:for|on)|until|till|once|when|after)\s+([A-Za-z][\w.-]{1,40})\s+(?:is\s+|to\s+|comes?\s+|gets?\s+)*(?:back\s+)?(?:online|up|reachable)\b", re.I)


def _boxes_in(body: str, facts: Facts) -> list[str]:
    seen: list[str] = []
    for name, fleet in facts.machines.items():
        if len(name) >= 3 and re.search(rf"(?<![\w.-]){re.escape(name)}(?![\w.-])", body, re.I) and fleet not in seen:
            seen.append(fleet)
    return seen


# ---------------------------------------------------------------------------------------------------------------- the gaps of one item
def _g(kind: str, pos: int, text: Any, entity: str, evidence: str, plan: dict, cls: str = "") -> Gap:
    return Gap(kind, pos, _clip(_steps.strip_opener(_steps.first_line(text)), 90), entity, evidence, plan, token(kind, entity or "-", text), cls)


def line_gaps(pos: int, text: str, sole: bool, ctx: "Ctx", tag: bool = False) -> Gap | None:
    """The gap of one step, or None. The first kind that fits wins: an item in prose, a pull request, a machine, a link, a delivery, an event no type reports. `tag`: `text` is the status line of step `pos`, not the step:
    read for an item, a pull request, a machine and a link only (a status line says where the work is, it delivers nothing and names no class of event), and worded as the status line."""
    where = f"the status line of step {pos}" if tag else f"next line {pos}"
    facts = ctx.facts
    body = body_of(text)
    plain = _mg._plain(body)
    if not body:
        return None
    # --- an item in prose
    for line, refs in _item_refs(text, tag):
        open_ids = []
        for r in refs:
            g = ctx.open_item(r)
            if g and g != ctx.gid and g not in ctx.after:
                open_ids.append((r, g))
        if not open_ids:
            continue
        entity = ", ".join(r for r, _g_ in open_ids)       # <id_prefix()>#N, the form the lines are read into: the token a fix and a send-back are bound to keeps it
        shown = ", ".join(_gh.as_shown(r) for r, _g_ in open_ids)      # the words name the items as the board shows them (<board name>#N once it has a name)
        ev = f"{where} ({_clip(body, 70)!r}) waits for {shown} and the item stores no `after`, so nothing tells it when {shown} closes"
        alternative = bool(re.search(r"\bor\b", _mg._plain(line), re.I))
        if len(open_ids) > 1 or alternative:
            return _g(ITEM, pos, text, entity, ev + (": the line has an alternative" if alternative else ": it names several items"), {})
        if not sole:
            return _g(ITEM, pos, text, entity, ev + "; other work is open on the item, so it cannot wait as a whole: split the wait into its own item or step", {})
        return _g(ITEM, pos, text, entity, ev, {"op": "after", "ids": [open_ids[0][1]], "shown": [_gh.as_shown(open_ids[0][0])]})
    # --- a pull request
    if tag and not (_EV_RELEASED.search(whole := one_line(text)) or _EV_MERGED.search(whole)) and _WAIT_WORD.search(whole):
        pbody, pplain, implicit = whole, _mg._plain(whole), True      # a status line that waits for a pull request and names no event: a CI or review wait, which ends when the pull request merges or closes. Read whole: an opener such as "waiting:" is the wait word, not a name
    else:
        pbody, pplain, implicit = body, plain, False
    refs = pr_refs(pbody)
    if refs:
        has_proof = _sp.has_proof(text, ctx.proofs, _steps.key)
        gated = bool(list(_sp.gates(pbody)))
        waiting = [r for r in refs if gated or _wait_before(pplain, r[2], tag=tag) or _wait_after(pplain, r[2] + len(re.match(r"\S*", pplain[r[2]:]).group(0))) or (tag and _implicit_wait(pplain, r[2]))]      # a status line also reads a wait word of its sentence, in any comma clause ("PR 1249 review passed, deploy wait")
        if implicit:
            waiting = [r for r in refs if _implicit_wait(pplain, r[2])]      # the wait word stands in the sentence of the pull request, before or after it, in any comma clause
        ev_kind = _pr_event(pbody) or (_sp.PR_MERGED if implicit else "")
        if waiting and not has_proof and (ev_kind or _EV_RELEASED.search(pbody) or _EV_MERGED.search(pbody)) and not _sp.delivers(pbody)[0]:
            repo, n, _p = waiting[0]
            key, why = _resolve_pr(repo, n, ctx.anchored(), facts)
            ref_s = f"{repo}#{n}" if repo else f"PR #{n}"
            ev = f"{where} ({_clip(pbody, 70)!r}) waits for {ref_s} and the item stores no event wait or step proof, so nothing tells it when that happens" + ("; the line names no merge or release, so it is read as waiting for the merge" if implicit else "")
            if len({(r[0].lower(), r[1]) for r in waiting}) > 1:
                return _g(PR, pos, text, ref_s, ev + ": it names several pull requests", {})
            if not ev_kind:
                return _g(PR, pos, text, ref_s, ev + ": it does not say whether the merge or the release ends the wait", {})
            if why:
                return _g(PR, pos, text, ref_s, ev + f": {why}", {})
            kind = _pr_kind_for(ev_kind, key, facts)
            phrase = f"{kind} {key}"
            if sole:
                return _g(PR, pos, text, key, ev, {"op": "event", "phrase": phrase, "kind": kind, "key": key})
            if _PURE_WAIT.fullmatch(pbody.strip()) and not tag:      # a status line says where the step is: a proof on the step would tick it done by the merge
                return _g(PR, pos, text, key, ev, {"op": "proof", "proof": phrase, "pos": pos})
            if tag:
                return _g(PR, pos, text, key, ev + "; other work is open on the item, so it cannot wait as a whole: split the wait into its own item or step", {})
            return _g(PR, pos, text, key, ev + "; other work is open on the item: give the step its proof, step_proof=[{\"step\": " + str(pos) + ", \"proof\": \"" + phrase + "\"}]", {})
    # --- a machine
    if _BOX_UP.search(body) and _WAITW.search(body):
        boxes = _boxes_in(body, facts)
        known = sorted({f for f in facts.machines.values()}, key=str.lower)
        ev0 = f"{where} ({_clip(body, 70)!r}) waits for a machine to come online and the item stores no event wait, so nothing tells it when that happens"
        if len(boxes) == 1:
            fleet = boxes[0]
            if fleet.lower() in facts.online:
                return _g(BOX, pos, text, fleet, f"{where} ({_clip(body, 70)!r}) waits for {fleet} to come online and {fleet} is online now: the wait has already ended", {})
            if sole:
                return _g(BOX, pos, text, fleet, ev0, {"op": "event", "phrase": f"{_ew.BOX_ONLINE} {fleet}", "kind": _ew.BOX_ONLINE, "key": fleet})
            return _g(BOX, pos, text, fleet, ev0 + "; other work is open on the item, so it cannot wait as a whole", {})
        if len(boxes) > 1:
            return _g(BOX, pos, text, "+".join(boxes), ev0 + ": it names several machines", {})
        m = _BOX_NAME.search(body)
        if m and m.group(1).lower() not in facts.machines and re.search(r"[-\d]", m.group(1)):
            return _g(BOX, pos, text, m.group(1), ev0 + f": {m.group(1)} is not a machine the server knows" + (f" (the machines are {', '.join(known)})" if known else ""), {})
    # --- a link
    for m in re.finditer(r"https?://[^\s<>)\]]+", body):
        url = m.group(0).rstrip(".,;:!?")
        if _PR_URL.match(url) or not _wait_before(plain, m.start(), tag=tag):
            continue
        base = _anc_split(url)
        if not facts.anchor_url(base):
            continue
        ev = f"{where} ({_clip(body, 70)!r}) waits for something in {_clip(base, 60)} and the item stores no anchor wait, so nothing tells it when that happens"
        if sole:
            return _g(URL, pos, text, base, ev, {"op": "anchor", "url": base, "event": _clip(body, 120)})
        return _g(URL, pos, text, base, ev + "; other work is open on the item, so it cannot wait as a whole", {})
    if tag:
        return None
    # --- a delivery step with no proof
    kind, ref = _sp.delivers(body)
    if kind and not _sp.has_proof(text, ctx.proofs, _steps.key) and not ctx.other_after(pos):
        gd = _delivery_gap(pos, text, body, kind, ref, ctx)
        if gd is not None:
            return gd
    # --- an event no event type reports
    cls = event_class(body)
    if cls and _mg.wait_lines(text)[0]:
        return Gap(EVENT, pos, _clip(body, 90), "", f"{where} ({_clip(body, 70)!r}) waits on {cls} and no event type tells the server when that happens", {}, token(EVENT, cls, text), cls)
    return None


def _anc_split(url: str) -> str:
    m = re.search(r"#mention=.*$", url)
    return url[:m.start()] if m else url


_DELIVERY_WHOLE = re.compile(r"(?:ship|deploy|land)\s+(?:(?:PR|pull request)\s*)?(?:#\d+|https?://github\.com/\S+?/pull/\d+)\s*\.?", re.I)


def _delivery_gap(pos: int, text: str, body: str, kind: str, ref: str, ctx: "Ctx") -> Gap | None:
    facts = ctx.facts
    m = re.match(r"https?://github\.com/([\w.-]+/[\w.-]+)/pull/(\d+)", ref)
    if m:
        key = f"{m.group(1).lower()}#{int(m.group(2))}"
        why = ""
    else:
        key, why = _resolve_pr("", int(ref.lstrip("#")), ctx.anchored(), facts)
        if why and facts.own_repo:
            key, why = f"{facts.own_repo.lower()}#{int(ref.lstrip('#'))}", ""      # a bare #n of a step is this repository's, as the explicit step_proof form reads it
    ev = f"step {pos} ({_clip(body, 70)!r}) delivers {ref} and carries no proof, so nothing ticks it when that happens"
    if why or not key:
        return _g(DELIVERY, pos, text, ref, ev + f": {why or 'name the pull request as owner/repo#n'}", {})
    kind = _pr_kind_for(kind, key, facts)
    proof = f"{kind} {key}"
    whole = bool(_DELIVERY_WHOLE.fullmatch(body.strip())) or bool(re.fullmatch(r"(?:release|merge)\s+(?:(?:PR|pull request)\s*)?(?:#\d+|\S+)\s*\.?", body.strip(), re.I))
    if whole:
        return _g(DELIVERY, pos, text, key, ev, {"op": "proof", "proof": proof, "pos": pos})
    return _g(DELIVERY, pos, text, key, ev + f": the step carries more than the delivery; split `{_sp.VERB.get(kind, 'merge')} {ref}` into a step of its own or give it step_proof=[{{\"step\": {pos}, \"proof\": \"{proof}\"}}]", {})


class Ctx(NamedTuple):
    """What one item's lines are read against."""
    gid: str
    facts: Facts
    open_item: Callable[[str], str]
    after: frozenset
    proofs: dict
    anchored: Callable[[], frozenset]      # the "owner/repo#n" pull requests the item is anchored to, read on first use (most lines never ask)
    other_after: Callable[[int], bool]


def stored_gap(meta: dict[str, Any], facts: Facts, gid: str, now: float) -> Gap | None:
    """The gap of a stored wait that no watcher can end (watchers.can_end False), with the derivable fix: a backstop day for an event or item wait, the one scoped anchor for an anchor wait; else a question."""
    kind = _watch.stored_kind(meta)
    if not kind or _watch.can_end(meta):
        return None
    phrase = str(meta.get("wait_event") or "").strip()
    if kind == "event":
        if _ew.problem(phrase):
            return Gap(STORED, 0, _clip(phrase, 90), kind, f"the item waits on an event ({_clip(phrase, 70)!r}) the server cannot read: {_clip(_ew.problem(phrase), 120)}", {}, token(STORED, "event", phrase))
        return Gap(STORED, 0, _clip(phrase, 90), kind, f"the item waits on {_ew.words(phrase)} and has no backstop day, so it comes back only if the event does", {"op": "backstop"}, token(STORED, "event-backstop", phrase))
    if kind == "item":
        return Gap(STORED, 0, "after", kind, "the item waits on other items but names none in `after` and has no backstop day, so nothing ends the wait", {}, token(STORED, "item", "after"))
    if kind == "anchor":
        scoped = list(facts.item_anchors(gid) or ())
        urls = [u for u in scoped if facts.anchor_url(u)]
        if len(urls) == 1:
            other = len(scoped) - 1      # scoped links the anchors tool does not take: named, so the pick is not read as the item's only anchor
            more = "" if not other else f"; {other} other scoped link{'s' if other > 1 else ''} the anchors tool does not take {'are' if other > 1 else 'is'} left out"
            return Gap(STORED, 0, "anchor", kind, f"the item waits on an anchor and names none in wait_anchor; it has one usable anchor scoped to it ({_clip(urls[0], 60)}){more}", {"op": "anchor_pick", "url": urls[0]}, token(STORED, "anchor", urls[0]))
        return Gap(STORED, 0, "anchor", kind, "the item waits on an anchor and names none in wait_anchor" + ("" if not urls else f" (it has {len(urls)} anchors scoped to it: say which)"), {}, token(STORED, "anchor", "none"))
    if kind == "relay":
        return Gap(STORED, 0, "relay", kind, "the item waits on news only the owner relays and has no until date, so nobody is asked", {}, token(STORED, "relay", "ask_by"))
    return Gap(STORED, 0, "time", kind, "the item waits on a time and has no until date, so nothing ends the wait", {}, token(STORED, "time", "wake"))


def _dates(meta: dict[str, Any]) -> list[tuple[str, str, float]]:
    """[(field, value, the moment it falls due)] of the dates a waiting item stores, in the order its readers take them: until, wake, ask_by, and a verifying item's end (the end of that day)."""
    end = meta.get("end") if meta.get("state") == "verifying" else ""
    out = []
    for key, value in (("until", _wt.stored_until(meta)), ("wake", meta.get("wake")), ("ask_by", meta.get("ask_by")), ("end", end)):
        v = str(value or "").strip()
        ep = (_wt.due_epoch(v) if key == "end" else _watch.day_epoch(v)) if v else None
        if ep is not None:
            out.append((key, v, ep))
    return out


def _unwoken_fix(meta: dict[str, Any], facts: Facts, gid: str) -> str:
    """The write that gives a waiting item something that ends it, by what it waits on: a link, news from outside, another item, a day. Short, and the date first: a held note clips the line."""
    external = "external" in [str(x).lower() for x in _wt.needs_of(meta)]
    stored = str(meta.get("wait_anchor") or "").strip()
    if stored and facts.anchor_url(stored):          # a link the anchors tool takes (the caller's shared accept test); any other link is no anchor to propose
        return f'update(until="YYYY-MM-DD", wait_kind="anchor", wait_event="<what it brings>", wait_anchor="{stored}")'
    urls = [u for u in (facts.item_anchors(gid) or ()) if facts.anchor_url(u)]
    if external and urls:
        return f'update(until="YYYY-MM-DD", wait_kind="anchor", wait_event="<what it brings>", wait_anchor="{urls[0] if len(urls) == 1 else "<link>"}")'
    if external:
        return f'update(until="YYYY-MM-DD", wait_kind="relay", wait_event="<the news>") if only {_cfg.owner()} can bring it, else a time or anchor wait'
    on_a_day = 'update(until="YYYY-MM-DD", wait_reason="<why that day>")'
    if meta.get("state") == "blocked" or _wt.after_of(meta):
        return f'update(after=["<board name>#N"]) naming the item it waits on, or {on_a_day}'
    return on_a_day


def unwoken_gap(meta: dict[str, Any], facts: Facts, gid: str, now: float) -> Gap:
    """The gap of a waiting item with no wait_kind that nothing wakes (watchers.nothing_wakes, which the caller has asked): the date it stores, if any, is one nothing reads."""
    dates = _dates(meta)
    if not dates:
        what, entity = "it stores no date and nothing else that ends the wait", "none"
    else:
        key, value, ep = dates[0]
        past = " (that day has passed)" if now - ep >= OVERDUE_S else ""
        why = "it stores no wait_kind, so no watcher and no wake pass reads its" if key == "ask_by" else "no watcher and no wake pass acts on its"
        what, entity = f"{why} {key} {value}{past}", f"{key} {value}"
    return Gap(STORED, 0, "wait", "none", f"nothing wakes this waiting item: {what}", {}, token(STORED, "unwoken", entity), fix=_unwoken_fix(meta, facts, gid))


def overdue_gap(meta: dict[str, Any], facts: Facts, now: float) -> Gap | None:
    """The gap of a waiting item whose date (the first it stores, `_dates`) passed OVERDUE_S ago: whatever was to take it that day did not. None while every wake is held (`facts.paused`)."""
    dates = _dates(meta)
    if facts.paused or not dates or now - dates[0][2] < OVERDUE_S:
        return None
    key, value, _ep = dates[0]
    return Gap(STORED, 0, "wait", "overdue", f"the item still waits although its {key} {value} passed more than a day ago: nothing woke it", {}, token(STORED, "overdue", f"{key} {value}"),
               fix='update(until="YYYY-MM-DD", next="<you>: <what you do that day>") for a new day, or clear_wait=true if the wait is over')


def event_gap_stored(meta: dict[str, Any]) -> Gap | None:
    """A stored event wait that no event type reports (event_waits.live False, today a job_run): it turns only on its backstop day. `job_ok <name>` is the live wait for a scheduled job."""
    if _watch.stored_kind(meta) != "event":
        return None
    phrase = str(meta.get("wait_event") or "").strip()
    if _ew.problem(phrase):
        return None
    try:
        spec = _ew.parse(phrase)
    except _ew.EventWaitError:
        return None
    if _ew.live(spec):
        return None
    cls = {_ew.JOB_RUN: "a scheduled job's run"}.get(spec.kind, spec.kind)
    day = _wt.stored_until(meta) or meta.get("ask_by") or meta.get("wake") or ""
    return Gap(EVENT, 0, _clip(phrase, 90), spec.kind, f"the item waits on {cls} ({_clip(phrase, 60)!r}) and no event type tells the server when it ends (job_run is not reported; wait on `job_ok <name>` to come back when a failing job's next run succeeds); it can only come back on its backstop {day}".rstrip(), {}, token(EVENT, spec.kind, phrase), cls)


def handled_hashes(meta: dict[str, Any]) -> frozenset:
    """The step hashes (line_hash) of the WAIT_END tokens the server fixed or the mover sent back, the stored-wait and event kinds left out: the one key by which a step counts as handled, in the gaps
    (item_gaps) and in the lines the generic wait finding leaves alone (audit_checks.handled_lines). The entity half of a token depends on what the facts say at the time (a bare #n resolves only while
    the item is anchored to the pull request, a machine only while the fleet view is readable), so the step's own text is what is matched."""
    toks = [*_sf.mark_tokens(meta, _sf.WAIT_END), *_sf.declined_tokens(meta, _sf.WAIT_END)]
    return frozenset(t.rpartition("|")[2] for t in toks if kind_of_token(t) not in (STORED, EVENT))


def item_gaps(gid: str, meta: dict[str, Any], mover: str, state: str, facts: Facts, open_item: Callable[[str], str], same: Callable[[str, str], bool], now: float,
              pending: Callable[[str], bool] = lambda tok: False, open_after: bool = False, no_session: bool = False) -> list[Gap]:
    """The gaps of one open item, in line order (a stored wait's first). `state`: "alive" (its lines are read) or "waiting" (its stored wait is read). `pending(token)` is true for a token the mover sent back or the server fixed: that gap is left out.
    Of a waiting item, `open_after` says an item in its `after` is still open, and `no_session` that the owner, nobody or an outside party moves it: then only a wait nothing ends or a date that passed is a gap, and it carries no plan (the server fixes nothing on it)."""
    gaps: list[Gap] = []
    if state == "waiting":
        unwoken = _watch.nothing_wakes(meta, open_after, lambda: facts.item_anchors(gid), facts.old_off)
        first = stored_gap(meta, facts, gid, now)
        if first is None and unwoken:
            first = unwoken_gap(meta, facts, gid, now)
        elif no_session and not unwoken:
            first = None
        if first is None:
            first = overdue_gap(meta, facts, now)
        if no_session and first is not None:
            first = first._replace(plan={})
        for g in (first, None if no_session else event_gap_stored(meta)):
            if g is not None and not pending(g.token):
                gaps.append(g)
        return gaps
    if state != "alive" or _watch.stored_kind(meta) or meta.get("hold") or _mg_after(meta):
        return gaps
    mine = own_steps(meta, mover, same)
    view = _steps.view(meta)
    order = _steps.open_order(view)
    all_open = [view[i] for i in order]
    by_pos = {i + 1: view[i] for i in order}      # the open steps by their stored number, walked in the order of their lines
    sole = len(all_open) == 1 and len(mine) == 1
    after = frozenset(str(x) for x in (meta.get("after") if isinstance(meta.get("after"), list) else []))
    proofs = meta.get("step_proof") if isinstance(meta.get("step_proof"), dict) else {}
    memo: list[frozenset] = []

    def anchored() -> frozenset:
        if not memo:
            memo.append(frozenset(str(k).lower() for k in (facts.item_prs(gid) or ())))
        return memo[0]

    ctx = Ctx(gid, facts, open_item, after, proofs, anchored, lambda pos: other_after(view, pos, mover, same))
    done = handled_hashes(meta)
    own_pos = {pos for pos, _t in mine}
    for pos, text in mine:
        if done and line_hash(text) in done:
            continue            # a step the server fixed or the mover sent back: read again with other facts it would be another entity, not another step
        for src, read in (("", text), ("tag", tag_text(by_pos[pos]))):
            if not read or (src and (done and line_hash(read) in done or _sp.has_proof(text, proofs, _steps.key))):
                continue
            try:
                g = line_gaps(pos, read, sole, ctx, bool(src))
                if g is not None and not g.plan and not sole and "other work is open" in g.evidence and follows_only(view, pos, own_pos, g.entity, bool(src)):
                    g = line_gaps(pos, read, True, ctx, bool(src))      # the other open steps only follow the same wait: the item can wait as a whole
            except Exception:  # noqa: BLE001  (a line the patterns cannot read is no gap)
                g = None
            if g is not None and src and g.plan:
                g = g._replace(plan={**g.plan, "src": "tag"})
            if g is not None and not pending(g.token):
                gaps.append(g)
            if g is not None:
                break           # the step's own words first; its status line only when they name no wait
    return gaps


def tag_text(step: dict[str, Any]) -> str:
    """The status line of an open step as words to read: "" when it has none or reads done."""
    t = _steps.tag_of(step)
    return "" if not t or str(t.get("state") or "").lower() == "done" else str(t.get("text") or "").strip()


_FOLLOW_LEAD = re.compile(r"^\s*(?:\(?\s*)?(?:then|afterwards?|after\s+that|follow[- ]?up|next|later)\b|^\s*(?:\uadf8\s*\ud6c4|\uc774\ud6c4|\ud6c4\uc18d|\ud6c4\ud589|\uadf8\s*\ub2e4\uc74c|\uc774\uc5b4\uc11c|\ub2e4\uc74c)", re.I)      # a step that opens as "then", "after that", "follow-up" (Korean: after that, afterwards, follow-up twice, then, next)


def follows_only(view: list[dict[str, Any]], pos: int, own: set[int], entity: str, tag: bool = False) -> bool:
    """Is every other open step of the item the mover's (or nobody's) and only the follow-up of the wait of step `pos` on `entity`? A step is a follow-up when it comes AFTER the waiting step in the item's lines (the
    steps run in order: what is lined after a step that waits cannot run before it ends), when it is a conditional ("if ..."), opens as "then" / "after that", or its own words or status line wait on the same item or
    pull request (its number written in them). Open work lined BEFORE the waiting step, another session's step, the owner's: not, the item cannot wait as a whole."""
    n = re.search(r"(\d+)\D*$", str(entity or ""))
    order = _steps.open_order(view)
    others = [i + 1 for i in order if i + 1 != pos]
    if not others or any(o not in own for o in others):
        return False
    at = order.index(pos - 1) if pos - 1 in order else -1
    later = {i + 1 for i in order[at + 1:]} if at >= 0 else set()
    num = re.compile(rf"(?<![\w.-]){n.group(1)}(?!\d)") if n else None
    for o in others:
        step = view[o - 1]
        body = body_of(step["text"])
        read = f"{body} {tag_text(step)}"
        waits = bool(_WAIT_ON.search(read) or _WAIT_ON_TAG.search(read) or _KO_WAIT.search(read) or _KO_AFTER_REF.search(read))
        if o in later or _mg.reads_as_follow_up(body) or _FOLLOW_LEAD.search(body) or (num and num.search(read) and waits):
            continue
        return False
    return True


def _mg_after(meta: dict[str, Any]) -> bool:
    a = meta.get("after")
    return bool(a) if isinstance(a, list) else bool(str(a or "").strip())


# ---------------------------------------------------------------------------------------------------------------- the words of a fix
def backstop_day(now: float, days: float, zone: Any) -> str:
    """The day (YYYY-MM-DD in the instance zone) an item comes back anyway when nothing else ended its wait: `days` after now."""
    return dt.datetime.fromtimestamp(now + days * 86400.0, zone).strftime("%Y-%m-%d")


def history(plan: dict[str, Any], gap_line: str, pos: int, back: str, mover: str) -> str:
    """The History line of a fix (stall.note keeps 240 characters): what the line was, what was set, where the item goes, and the way back."""
    quote = (f"the status line of step {pos}" if plan.get("src") == "tag" else f"next line {pos}") + f" ({_clip(gap_line, 40)!r})" if pos else "the stored wait"
    op = plan.get("op")
    if op == "after":
        return f"wait set: {quote} waited for an open item; after={plan.get('shown')}, back to {mover} when it closes or on {back}. clear_after=true sends it back and the server leaves that line alone"
    if op == "event":
        return f"wait set: {quote} waited for an event; wait_event={plan.get('phrase')}, back to {mover} when it happens or on {back}. clear_wait=true sends it back and the server leaves that line alone"
    if op == "anchor":
        return f"wait set: {quote} waited on a link; anchor wait on {_clip(plan.get('url'), 50)}, back to {mover} when it changes or on {back}. clear_wait=true sends it back and the server leaves that line alone"
    if op == "proof":
        return f"step {plan.get('pos')} now ticks when {plan.get('proof')} happens ({quote}). step_proof=none sends it back and the server leaves that step alone"
    if op == "backstop":
        return f"backstop set: the wait had no day to come back on; until={back}. clear_wait=true sends it back and the server leaves that wait alone"
    return f"wait completed: the anchor wait named none; wait_anchor={_clip(plan.get('url'), 50)} (the item's one usable scoped anchor; a scoped link the anchors tool does not take is left out). clear_wait=true sends it back and the server leaves that wait alone"


# ---------------------------------------------------------------------------------------------------------------- the fix as a call (the idle line and the tell to a mover carry it)
def fix_call(gap: Gap, back: str) -> str:
    """The update call that sets the wait a gap's plan stands for, as the mover would write it ("" for a gap with no plan: a question the mover answers). `back`: the backstop day the server would set
    (backstop_day), the one an event or anchor wait is written with."""
    plan = gap.plan or {}
    op = plan.get("op")
    if op == "after":
        return "update(after=" + _call_list(plan.get("shown")) + ")"
    if op == "event":
        return f'update(wait_kind="event", wait_event="{plan.get("phrase")}", until="{back}")'
    if op == "anchor":
        return f'update(wait_kind="anchor", wait_anchor="{plan.get("url")}", wait_event="{_clip(plan.get("event"), 60)}", until="{back}")'
    if op == "proof":
        return 'update(step_proof=[{"step": ' + str(plan.get("pos") or gap.pos) + ', "proof": "' + str(plan.get("proof")) + '"}])'
    return ""


def _call_list(items: Any) -> str:
    return "[" + ", ".join('"' + str(x) + '"' for x in (items or ())) + "]"


_MONTHS = {m: i + 1 for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"))}
_DATE_EN = re.compile(r"\b(?:until|till)\s+(?:the\s+)?(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})(?:st|nd|rd|th)?\b|\b(?:until|till)\s+(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b", re.I)
_DATE_ISO = re.compile(r"\b(?:until|till)\s+(\d{4})-(\d{2})-(\d{2})\b", re.I)
_DATE_KO = re.compile(r"(\d{1,2})\s*\uc6d4\s*(\d{1,2})\s*\uc77c\s*(?:\uae4c\uc9c0|\uc774\ud6c4|\ub418\uba74|\ub300\uae30|\ubcf4\ub958)")      # "<m> month <d> day" then until / after / when it is / wait / hold

_AFTER_LEAD = re.compile(r"(?:\b\d+\s*(?:business\s+)?(?:days?|weeks?)\s+after\b|\d+\s*(?:\uc77c|\uc8fc)\s*(?:\ub4a4|\ud6c4))[^.;!?\n()\[\]\uff08\uff09]{0,60}?[(\[\uff08]\s*([^()\[\]\uff08\uff09]{3,24}?)\s*[)\]\uff09]", re.I)      # "<N> days after <X> (<day>)", "<N> weeks after <X> [<day>]", Korean "<N> day(s) later <X> (<day>)": the wait word, some words, the day alone in brackets
_BRACKET_DAY = re.compile(r"(?:(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})(?:st|nd|rd|th)?|(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*|(\d{1,2})\s*\uc6d4\s*(\d{1,2})\s*\uc77c|(\d{1,2})/(\d{1,2})|(\d{4})-(\d{2})-(\d{2}))(?:\s+\d{1,2}:\d{2})?", re.I)


def _after_phrase_days(plain: str, today: dt.date) -> "list[tuple[int, int, int, bool]]":
    """The days of "<N> days after <X> (<day>)" in `plain` as (year, month, day, written without a year): the bracket must hold the day alone (an optional clock), so "(Dec 21 is the deadline)" and a day in the words are not read."""
    out: list[tuple[int, int, int, bool]] = []
    for m in _AFTER_LEAD.finditer(plain):
        d = _BRACKET_DAY.fullmatch(m.group(1))
        if not d:
            continue
        if d.group(1):
            out.append((today.year, _MONTHS[d.group(1)[:3].lower()], int(d.group(2)), True))
        elif d.group(4):
            out.append((today.year, _MONTHS[d.group(4)[:3].lower()], int(d.group(3)), True))
        elif d.group(5):
            out.append((today.year, int(d.group(5)), int(d.group(6)), True))
        elif d.group(7):
            out.append((today.year, int(d.group(7)), int(d.group(8)), True))
        else:
            out.append((int(d.group(9)), int(d.group(10)), int(d.group(11)), False))
    return out


def dated_wait(text: Any, now: float, zone: Any, cap_days: float) -> str:
    """The park a line of words states with a date still ahead ("until Dec 21", "<m> month <d> day until", "until 2026-12-21", "7 days after the change (Dec 21)") as the update call that sets it, "" when it names none. A date beyond the wait cap's days is a
    time wait with its basis; a nearer one a bare until with its reason. Only "until" / "till" (and the Korean forms), or a day alone in brackets after "<N> days after <X>" (Korean "<N> day(s) later", also "(12/21)"), state a park: "by Dec 20" is a deadline and "on Mar 3" a day it happened. A day without a year is of this year, or of the next when this year's went by over half a year ago; a day that is today or past is no wait."""
    plain = _mg._plain(str(text or ""))
    today = dt.datetime.fromtimestamp(now, zone).date()
    found: list[tuple[int, int, int, bool]] = []      # (year, month, day, written without a year)
    for m in _DATE_ISO.finditer(plain):
        found.append((int(m.group(1)), int(m.group(2)), int(m.group(3)), False))
    for m in _DATE_EN.finditer(plain):
        mon, day = (m.group(1), m.group(2)) if m.group(1) else (m.group(4), m.group(3))
        found.append((today.year, _MONTHS[mon[:3].lower()], int(day), True))
    for m in _DATE_KO.finditer(plain):
        found.append((today.year, int(m.group(1)), int(m.group(2)), True))
    found.extend(_after_phrase_days(plain, today))
    for y, mo, d, yearless in found:
        try:
            day = dt.date(y, mo, d)
            if yearless and (today - day).days > 183:
                day = dt.date(y + 1, mo, d)      # a day without a year that went by over half a year ago is the next one's ("until Jan 13" said in December); one that went by less is past
        except ValueError:
            continue
        if day <= today:
            continue
        iso = day.isoformat()
        if (day - today).days > cap_days:
            return f'update(until="{iso}", wait_kind="time", wait_basis="<what {iso} is>")'
        return f'update(until="{iso}", wait_reason="<why {iso}>")'
    return ""


_CI_REVIEW = re.compile(r"\b(?:CI|build|review(?:s|er|ers)?|checks?)\b|\uac80\uc218|\ub9ac\ubdf0|\ube4c\ub4dc", re.I)      # CI, build, review, checks; Korean: review (inspection), review (loanword), build
_PERSON_WAIT = re.compile(r"\b(?:confirm\w*|approv\w*|reply|replies|answer\w*|decision|decides?|sign-?off|feedback|go-?ahead)\b|\ud655\uc778|\uc2b9\uc778|\ub2f5\ubcc0|\ud68c\uc2e0|\uacb0\uc815|\ub2f5\uc7a5", re.I)      # a person's word: confirm, approve, reply, answer, decide, sign-off; Korean: confirm, approve, answer, reply, decide, reply (answer)
_NOT_PERSON = r"Docker|Kubernetes|Redis|Postgres|Nginx|Jenkins|Vercel|Netlify|Terraform|Ansible|Grafana|Kafka|Cloudflare|Tailscale|Caddy|Traefik|Celery|Sentry|Datadog"      # products and tools that read as a name ("wait Docker")
_WAIT_NAME = re.compile(rf"\bwaits?\s+(?!(?:{_NOT_PERSON})\b)[A-Z][a-z]+\b")      # "wait Kim's install", "waits Kim to install": a wait on a person named (case counts; "waiting for X" and "wait for it" are not read: a CI or a tool is named the same way; a product of `_NOT_PERSON` is no person)
_PR_NUM = re.compile(r"(?:\b(?:PR|pull request)s?\s*#?|(?<![\w/#-])#)(\d+)\b", re.I)


def unread_wait_hint(read: str) -> str:
    """The hint for a status line that waits in words no event can be named for (CI or review only, or a person's word): what to set instead of leaving the wait in prose, "" when the line states no such wait. A CI or review wait ends at the pull request's merge:
    set it as an event wait (the number the line names is kept in the hint, to be written as owner/repo#N); a wait on a person is that person's to answer: needs and mover to them. A past or negated wait, a clause that says it is over, and a line with no waiting word give none."""
    line = one_line(read)
    for clause in re.split(r"[.;!?\n,]", line):
        m = _WAIT_WORD.search(clause)
        if not m or _mg._negated(clause, m.start()) or _KO_NO_WAIT.search(clause):
            continue
        if _CI_REVIEW.search(clause):
            n = _PR_NUM.search(line)
            return f'update(wait_kind="event", wait_event="pr_merged <owner/repo>#{n.group(1) if n else "N"}", until="YYYY-MM-DD")'
        if _PERSON_WAIT.search(clause) or _WAIT_NAME.search(clause):
            return 'update(needs=["<person>"], mover="<person>")'
    return ""


def idle_hint(gid: str, meta: dict[str, Any], mover: str, facts: Facts, open_item: Callable[[str], str], same: Callable[[str, str], bool], now: float, zone: Any, cap_days: float) -> str:
    """What to write so the item stops reading as idle although it waits: the update call of the first gap of its words (a step's status line and its next lines: item_gaps), else the dated park of an own open step's
    words, else (a status line only) the call for a CI, review or person wait no event can be named for (`unread_wait_hint`). "" when no words of the item state a wait. Read-only."""
    try:
        for g in item_gaps(gid, meta, mover, "alive", facts, open_item, same, now):
            call = fix_call(g, backstop_day(now, cap_days, zone))
            if call:
                return call
        for _pos, text in own_steps(meta, mover, same):
            cl = _steps.view(meta)
            view = {i + 1: cl[i] for i in _steps.open_order(cl)}.get(_pos, {})
            for read in (body_of(text), tag_text(view)):
                call = dated_wait(read, now, zone, cap_days) if read else ""
                if call:
                    return call
            call = unread_wait_hint(tag_text(view))      # a status line that waits on CI, a review or a person: no event can be named, so the hint says what to set
            if call:
                return call
    except Exception:  # noqa: BLE001  (words the patterns cannot read give no hint)
        return ""
    return ""


def mover_message(rows: list[str]) -> str:
    """The one `fyi` message to a mover after the pass set waits on its items."""
    n = len(rows)
    return (f"The server set a wait on {n} item{'s' if n > 1 else ''} of yours whose next waited in words with nothing to tell the item when it ends: " + "; ".join(rows)
            + ". History has a line each. If a wait is wrong, clear_after=true, clear_wait=true or step_proof=none sends it back and the server leaves that line alone.")


def event_fix(gap: Gap, mover: str) -> str:
    """The fix text of the message to the builder for a wait on an event nothing reports."""
    return f"add an event type for {gap.cls} to event_waits.py, or tell {mover or 'its mover'} to wait on a time or a relay"
