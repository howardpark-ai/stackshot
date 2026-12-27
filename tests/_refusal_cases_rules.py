"""tests/_refusal_cases_rules.py: made-up writes for each rule of the write guards, `check` of stackshot/model/model_guards.py (tests/refusal_golden_scenario.py).

Each rule has writes it refuses and writes just inside its limits that no rule refuses. The golden file keeps the whole verdict of each: every problem in its order, or "accepted".
`tests/run-suite refusal_golden --mutants` (tests/_refusal_mutants.py) shows that these cases fail for a change to any one condition of the rules.

The clock stands still at NOW, so a limit in days is met exactly and the texts hold fixed dates."""
from __future__ import annotations

import contextlib
import datetime
import types
from unittest import mock

from _refusal_cases_model import ASK, REF, setting

RULES = ("alarm", "description", "filler", "next_windows", "paste_unboxed", "next_unnamed", "next_defers", "next_wait", "work_wait", "second_mover", "decision_hold", "mover_state", "owner_mover", "mover",
         "wait_input", "post_wake", "snooze", "no_end")
TODAY = datetime.date(2099, 3, 2)
PR = "https://github.com/example/repo/pull/1"
TEXTS = ("subject", "ask", "next", "goal", "wait_event", "description")
WAITS = ("needs", "hold", "wake", "after", "state", "mover", "then", "wait_kind", "wait_anchor", "wait_event", "ask_by", "cap_ok", "wait_basis", "waits", "wait_mode")


def day(n: int) -> str:
    return (TODAY + datetime.timedelta(days=n)).isoformat()


@contextlib.contextmanager
def patched(module, **names):
    """Names of a module replaced for one case."""
    with contextlib.ExitStack() as stack:
        for name, value in names.items():
            stack.enter_context(mock.patch.object(module, name, value))
        yield


def raising(*_a, **_k):
    raise RuntimeError("a made-up failure")


class Rules:
    """One rule's cases: `no` a write it refuses, `ok` a write no rule refuses."""

    def __init__(self, env, rule: str) -> None:
        self.env, self.rule = env, rule

    def _judge(self, name: str, refused: bool, kw, *, subject="a thing", desc=None, status="open", now=None, ctx=None, bare=False, settings=(), **meta) -> None:
        from stackshot.model import model_guards as mg
        from stackshot.waits import waiting
        meta = {"owner": self.env.U["home-front"], "project": "projects/alpha", "next": "home-front: do the thing", **meta}
        item = {"id": "7", "subject": subject, "description": self.env.DESC if desc is None else desc, "status": status, "metadata": meta}
        clock = waiting.wake_epoch(f"{TODAY.isoformat()}T12:00") if now is None else now

        def fn():
            with contextlib.ExitStack() as stack:
                for table, key, value in settings:
                    stack.enter_context(setting(table, key, value))
                stack.enter_context(mock.patch.object(mg, "time", types.SimpleNamespace(time=lambda: clock)))
                c = mg.Ctx() if bare else mg.Ctx(shown=lambda g: "board" + f"#{g}", label=lambda s: f"session {s}")
                if ctx:
                    ctx(c)
                return mg.check(item, c, **{"gid": "700", **(kw or {})})

        self.env.rule(self.rule, name, fn, refused)

    def no(self, name: str, kw=None, **fields) -> None:
        self._judge(name, True, kw, **fields)

    def ok(self, name: str, kw=None, **fields) -> None:
        self._judge(name, False, kw, **fields)

    def when_set(self, field: str, kw=None, **fields) -> None:
        """The rule reads this field when the write sets it, and leaves the item alone when the write sets another."""
        self.no(f"the write sets {field}", {**(kw or {}), "touched": {field}}, **fields)
        self.ok(f"the write leaves {field} alone", {**(kw or {}), "touched": {"links"}}, **fields)


def run(env) -> None:
    H = env.owner
    for group in (_alarm, _description, _filler, _owner_lines, _unnamed, _defers, _next_wait, _work_wait, _needs, _mover, _wait_input, _snooze, _no_end, _together, _sentences):
        try:
            group(env, H)
        except Exception as e:  # noqa: BLE001  — a group whose setup broke must not hide the others
            env.case(f"rules/group{group.__name__}", lambda: None)
            print(f"FAIL group {group.__name__}: {type(e).__name__}: {e}")


# ------------------------------------------------------------------------------------------------------------ the text rules
def _alarm(env, H) -> None:
    r = Rules(env, "alarm")
    r.when_set("subject", subject="Killed job restarted")
    r.when_set("ask", needs=["decision"], ask=ASK.replace("ship the thing", "kill the job"))
    r.when_set("next", next="home-front: find the leak")
    for word in ("leaks", "a breach", "the exposed key", "a quota", "credentials", "kill it", "killing it", "it kills time"):
        r.no(f"word: {word}", subject=f"Look at {word}")
    r.ok("the word in backticks", subject="Look at `kill -9` and `leak`", next="home-front: read `quota.py`")
    r.ok("a word that only starts alike", subject="The skill list and the leakage report")
    r.ok("the word in the goal", goal="find the leak")
    r.no("subject, ask and next at once", subject="Killed job", needs=["decision"], ask=ASK.replace("ship the thing", "raise the quota"), next="home-front: find the leak")


def _description(env, H) -> None:
    r = Rules(env, "description")
    r.when_set("description", desc="w" * 301)
    r.ok("a paragraph of 300 characters", desc="w" * 300)
    r.no("401 characters with no bullet", desc="w" * 200 + "\n\n" + "v" * 201)
    r.ok("400 characters with no bullet", desc="w" * 200 + "\n\n" + "v" * 200)
    r.ok("401 characters with a bullet", desc="w" * 200 + "\n\n- " + "v" * 201)
    r.no("a bullet of 301 characters", desc="- " + "w" * 301)
    r.no("a bullet that runs on, indented by spaces", desc="- " + "w" * 200 + "\n  " + "v" * 100)
    r.no("a bullet that runs on, indented by a tab", desc="- " + "w" * 200 + "\n\t" + "v" * 100)
    r.ok("a line under a bullet that is not indented", desc="- " + "w" * 200 + "\n" + "v" * 100)
    r.ok("two bullets", desc="- " + "w" * 200 + "\n- " + "v" * 200)
    r.no("two plain lines are one paragraph", desc="w" * 200 + "\n" + "v" * 100)
    r.ok("a blank line parts two paragraphs", desc="w" * 200 + "\n\n" + "v" * 150)
    r.ok("a quoted line parts two paragraphs", desc="w" * 200 + "\n> quoted\n" + "v" * 150)
    r.ok("only a long quote", desc="> " + "w" * 500)
    r.ok("only a fenced block", desc="```\n" + "w" * 500 + "\n```")
    r.ok("no description", desc="")
    r.ok("a link counts as its words", desc="- see [the page](https://example.com/" + "w" * 400 + ")\n- see https://example.com/" + "v" * 400)


def _filler(env, H) -> None:
    r = Rules(env, "filler")
    r.when_set("goal", goal="tbd")
    r.when_set("next", next="home-front: TBD")
    r.when_set("ask", needs=["decision"], ask="Decide: TBD · Recommend: yes · Stakes: none · By: no date")
    r.when_set("wait_event", wait_kind="relay", wait_event="TBC", ask_by=day(5))
    r.no("only punctuation", goal="?")
    r.no("to be determined", goal="(to be determined)")
    r.no("the second line of next", next="home-front: do the thing\n\nhome-front: tba")
    r.no("a next line with no name", next="TBD")
    r.no("a fenced block in next, which no other rule reads", next="home-front: do the thing\n```\nfix it\nwait for the vendor\n```")
    r.no("an ask that is one part", needs=["decision"], ask="...")
    r.ok("the word inside a sentence", goal="the tbd list is empty", next="home-front: settle the tbd rows\n\nhome-front: ship", needs=["decision"], ask=ASK.replace("ship the thing", "drop the tbd rows"))
    r.ok("a name with nothing after it", next="home-front: do the thing\nhome-front:")
    r.ok("a placeholder in the subject", subject="TBD")
    r.no("goal and next at once", goal="tbd", next="home-front: TBD")
    r.ok("the word as one part of a goal", goal="a thing that works · TBD")


def _owner_lines(env, H) -> None:
    run_it, box = "run `ls -la /srv/demo` in the terminal", "paste demo@example.com into the form"
    r = Rules(env, "next_windows")
    r.when_set("next", next=f"{H}: ! git pull")
    r.no("a command for the wrong machine", next=f"{H}: {run_it}")
    r.no("only the first such line is named", next=f"{H}: ! git pull\n{H}: ! git push")
    r.no("only the lines the write sets: one of them", {"windows_text": f"{H}: ! git push"}, next=f"{H}: press the button")
    r.ok("only the lines the write sets: none of them", {"windows_text": ""}, next=f"{H}: ! git pull")
    r.ok("a command he is not asked to run", next=f"{H}: approve `ls -la /srv/demo`")
    r.ok("a line of another session", next=f"home-front: {run_it}\nhome-front: ! git pull")
    r.no("you: names him", next="you: ! git pull")
    r.no("his name with a role", next=f"{H} (owner): ! git pull")
    r.no("his name and to", next=f"{H} to open it: {run_it}\nhome-front: go on")
    r.no("a line under his", next=f"{H}: do this\n  ! git pull")
    r.no("a line under his, indented by a tab", next=f"{H}: do this\n\t! git pull")
    r.no("a line under his, after a blank one", next=f"{H}: do this\n\n  ! git pull")
    r.no("a fenced block under his line", next=f"{H}: run this in the terminal\n```\nls -la /srv/demo\n```")
    r.ok("a fenced block under no line", {"windows_text": f"```\n! git pull\n```\n{H}: press the button"})
    r.ok("an indented line under no line", next=f"  ! git pull\n{H}: press the button")
    r.ok("another session's line under his ends it", next=f"{H}: press the button\n  home-front: ! git pull\n  ! git push")
    r.no("an outside party's line under his is his", next=f"{H}: press the button\n  Kim: a note\n  ! git push")
    r.no("his own name under his line, when a session has it too", next=f"{H}: press the button\n  {H}: note\n  ! git push", ctx=lambda c: setattr(c, "_roster", {H.casefold(), "home-front"}))
    kim = f"{H}: press the button\n  Kim: a note\n  ! git push"
    r.ok("a name the roster read earlier holds ends it", next=kim, ctx=lambda c: setattr(c, "_roster", {"kim"}))
    r.ok("a name only a running session has ends it", {"touched": {"next"}}, next=kim, ctx=lambda c: setattr(c, "_rows", {"t": {"name": "Kim"}, "u": "no row"}))
    r.no("a running session with no name ends nothing", {"touched": {"next"}}, next=kim.replace("Kim", "None"), ctx=lambda c: setattr(c, "_rows", {"t": {}}))
    r.ok("another session's line after his", next=f"{H}: press the button\nhome-front: look\n  ! git push")
    r.ok("the server's note in parentheses", next=f"({H}: ! git pull)\nhome-front: do the thing")

    r = Rules(env, "paste_unboxed")
    r.when_set("next", next=f"{H}: {box}")
    r.ok("the value in backticks", next=f"{H}: paste `demo@example.com` into the form")
    r.ok("a line of another session", next=f"home-front: {box}")
    r.no("only the first such line is named", next=f"{H}: {box}\n{H}: paste other@example.com into the form")
    r.ok("only the lines the write sets", {"windows_text": f"{H}: press the button"}, next=f"{H}: {box}")
    r.no("beside a command", next=f"{H}: ! git pull\n{H}: {box}")


def _unnamed(env, H) -> None:
    r = Rules(env, "next_unnamed")
    r.when_set("next", next="fix the thing")
    r.no("a label", next="Status: the thing is half done")
    r.no("a label with no space", next="Status:done")
    for label in ("Note", "Notes", "Result", "Results", "Progress", "Update", "Updates", "Done", "Summary", "FYI", "Blocked", "Todo", "To do", "TBD", "N/a"):
        r.no(f"the label {label}", next=f"{label}: the thing is half done")
    r.no("a name with no space", next="home-front:fix the thing")
    r.no("only the first such line is named", next="fix the thing\nship the thing")
    r.no("a plain line under a named one", next="home-front: do the thing\nthen ship it")
    r.no("a bullet with no named line above", next="- a part")
    r.no("a bullet under a label", next="Status: half done\n- a part")
    r.ok("a bullet under a named line", next="home-front: do the thing\n- a part\n2. another part")
    r.no("a line of 91 characters is cut", next="w" * 91)
    r.no("a line of 90 characters is not", next="w" * 90)
    r.ok("an outside party", next="Kim: send the form")
    r.ok("a role after the name", next="**home-front (builder)**: do the thing")
    r.ok("only the lines the write sets", {"next_text": "home-front: do the thing"}, next="fix the thing")
    r.no("only the lines the write sets: one of them", {"next_text": "fix the thing"}, next="home-front: do the thing")
    r.ok("an indented line", next="home-front: do the thing\n  with care\n\tand time")
    r.ok("the server's note and a lone mark", next="home-front: do the thing\n(a note)\n- (a note)\n-")


def _defers(env, H) -> None:
    r = Rules(env, "next_defers")
    ids = {f"{REF}55": "55", f"{REF}56": "56", f"{REF}700": "700"}
    kw = {"named_open": lambda ref: ids.get(ref, "")}
    later = f"home-front: merge it after {REF}55 lands"
    r.when_set("next", kw, next=later)
    r.no("two items", kw, next=f"home-front: merge it after {REF}55 and {REF}56 land")
    r.no("two items, on a create", {**kw, "creating": True}, next=f"home-front: merge it after {REF}55 and {REF}56 land")
    r.no("one item, on a create", {**kw, "creating": True}, next=later)
    r.no("one item named twice", kw, next=f"home-front: merge it after {REF}55 lands, once {REF}55 is live")
    r.no("two lines", kw, next=f"{later}\nhome-front: ship once {REF}56 is live")
    r.no("on his call", kw, next=later, needs=["decision"], ask=ASK)
    r.no("on his call, written in capitals", kw, next=later, needs=["Decision"], ask=ASK)
    r.no("a line of 91 characters is cut", kw, next=later + " " + "w" * (90 - len(later)))
    r.no("a line of 90 characters is not", kw, next=later + " " + "w" * (89 - len(later)))
    r.ok("the item waits after it", kw, next=later, after=["55"], wake=day(5))
    r.no("the item waits after another", kw, next=later, after=["56"])
    r.no("one of two waited for", kw, next=f"home-front: merge it after {REF}55 and {REF}56 land", after=["56", ""])
    r.no("after holds no list", kw, next=later, after="55")
    r.ok("ids compared in their stored form", {**kw, "canon": lambda g: "g" + g.lstrip("g")}, next=later, after=["g55"], wake=day(5))
    r.ok("a closed or unknown item", kw, next=f"home-front: merge it after {REF}57 lands")
    r.ok("the item itself", kw, next=f"home-front: merge it after {REF}700 lands")
    r.ok("nothing says which items are open", next=later)
    r.ok("only the lines the write sets: none of them", {**kw, "defers_text": ""}, next=later)
    r.no("only the lines the write sets: one of them", {**kw, "defers_text": later}, next="home-front: do the thing")
    r.ok("a negation", kw, next=f"home-front: do not merge after {REF}55 lands")
    r.ok("a comma before the id", kw, next=f"home-front: after the review, {REF}55 comes")
    r.no("the id set off by commas", kw, next=f"home-front: once the review, {REF}55, is through")
    r.no("the id set off by brackets", kw, next=f"home-front: once the review ({REF}55) is through")
    r.ok("a comma before the id and none after", kw, next=f"home-front: once the review, {REF}55 is through")
    r.ok("a bracket after the id and none before", kw, next=f"home-front: once (or if {REF}55) it is through")
    r.no("eight words on", kw, next=f"home-front: ship once a b c d e f g {REF}55 is live")
    r.ok("nine words on", kw, next=f"home-front: ship once a b c d e f g h {REF}55 is live")
    r.ok("the sentence ends before the id", kw, next=f"home-front: ship once it is ready. See {REF}55")
    r.no("the sentence ends after the id", kw, next=f"home-front: ship once {REF}55 is ready. Then rest")
    r.ok("the id in backticks", kw, next=f"home-front: ship once `{REF}55` is live")
    r.ok("the server's note, a fenced block and a blank line", {**kw, "defers_text": f"home-front: do the thing\n\n(once {REF}55 is live)\n- (once {REF}55 is live)\n```\nonce {REF}55\n```"})
    after_id = (("keywords", "model_guards", {"defer_after_id": ["closes first"]}),)
    r.no("the instance's phrase after the id", kw, next=f"home-front: {REF}55 closes first and then this", settings=after_id)
    r.ok("no such phrase after the id", kw, next=f"home-front: {REF}55 comes and then this", settings=after_id)
    r.ok("no phrase configured", kw, next=f"home-front: {REF}55 closes first and then this")
    r.ok("the phrase after a comma", kw, next=f"home-front: see {REF}55, this closes first", settings=after_id)
    r.no("the phrase before a comma", kw, next=f"home-front: see {REF}55 closes first, then this", settings=after_id)
    r.no("the phrase within 30 characters", kw, next=f"home-front: {REF}55 {'w' * 16} closes first", settings=after_id)
    r.ok("the phrase past 30 characters", kw, next=f"home-front: {REF}55 {'w' * 17} closes first", settings=after_id)
    r.no("a line that also reads as a wait is refused once", kw, next=f"home-front: wait until {REF}55 lands")
    r.no("another line that reads as a wait", kw, next=f"home-front: wait until {REF}55 lands\nhome-front: wait for the vendor")


def _next_wait(env, H) -> None:
    r = Rules(env, "next_wait")
    r.when_set("next", next="home-front: wait until the vendor replies")
    for name, line in (("waiting on", "waiting on the vendor"), ("waits for", "waits for the freeze"), ("until a request merges", "keep the branch until PR 12 merges"), ("after a release", "tag it after the release releases"),
                       ("blocked by", "blocked by the vendor"), ("until a date", "hold the branch until Mar 20th"), ("once it lands", "ship it once the fix lands"), ("on hold", "on hold")):
        r.no(f"words: {name}", next=f"home-front: {line}")
    r.no("only the first such line is named", next="home-front: wait for the vendor\nhome-front: wait on the bank")
    r.no("only the first pattern is named", next="home-front: blocked on the vendor, wait for the bank")
    r.no("a line of 91 characters is cut", next="home-front: wait for " + "w" * 70)
    r.no("a line of 90 characters is not", next="home-front: wait for " + "w" * 69)
    r.ok("the item waits", next="home-front: wait for the vendor", wait_kind="relay", wait_event="the vendor", ask_by=day(5))
    r.ok("a negation", next="home-front: no need to wait for the vendor")
    r.no("a negation five words before", next="home-front: not one two three four wait for the vendor")
    r.ok("a negation four words before", next="home-front: not one two three wait for the vendor")
    r.no("a negation in the clause before", next="home-front: no change needed, wait for the vendor")
    r.no("a second match with no negation", next="home-front: do not wait for the bank, wait for the vendor")
    r.ok("the words in backticks", next="home-front: run `wait for x`")
    r.ok("the server's note and a blank line", next="home-front: do the thing\n\n(wait for the vendor)\n- (wait for the vendor)")
    r.ok("the line made from his ask", next=f"home-front: do the thing\n{H}: which one to give until Dec 6th", owner_step=f"{H}: which one to give until Dec 6th")
    r.no("another line of his", next=f"home-front: do the thing\n{H}: which one to give until Dec 6th", owner_step=f"{H}: press the button")
    for name, aside in (("until a date", "the trial runs until Mar 20th"), ("once it lands", "live once the fix lands"), ("until a request merges", "kept until PR 12 merges"), ("after a release", "after the release releases")):
        r.ok(f"in brackets: {name}", next=f"home-front: close the trial ({aside})")
    r.no("in brackets: wait for", next="home-front: close the trial (wait for the vendor)")
    r.ok("in brackets inside brackets", next="home-front: close the trial (the old one (kept) runs until Mar 20th)")
    r.no("a negation in brackets before a date", next="home-front: hold it (no rush) until Mar 20th")
    r.ok("a negation in brackets before wait for", next="home-front: (no rush to) wait for the vendor")
    r.ok("broad words are noted", next="home-front: when it runs, look at it once, then after that until noon")
    r.ok("a broad word twice is noted once", next="home-front: look when it runs\nhome-front: stop when it ends")
    r.ok("a broad word after a negation", next="home-front: do not look when it runs")
    r.no("broad words beside a wait are not noted", next="home-front: look when it runs\nhome-front: wait for the vendor")
    words = (("keywords", "model_guards", {"wait_words": ["sit tight"]}),)
    r.no("the instance's own words", next="home-front: sit tight", settings=words)
    r.ok("the instance's own words, not configured", next="home-front: sit tight")
    r.ok("the item cannot be read", {"after_open": raising}, next="home-front: wait for the vendor", after=["55"], mover="home-lost")


def _work_wait(env, H) -> None:
    r = Rules(env, "work_wait")
    r.when_set("work", {"work_text": "waiting for the vendor to reply"})
    for name, line in (("overnight", "the copy runs overnight"), ("in the morning", "it ends in the morning"), ("tomorrow", "the copy ends tomorrow"), ("nightly", "the nightly copy"),
                       ("once the run", "reading the log once the run is over"), ("until a time", "reading until 09:00"), ("waiting on a day", "waited for the morning")):
        r.no(f"words: {name}", {"work_text": line})
    r.ok("work in hand", {"work_text": "running the copy"})
    r.ok("its own tests", {"work_text": "waiting for CI"})
    r.no("its own tests, at a time", {"work_text": "waiting for the 09:00 tests, which end in the morning"})
    r.ok("a negation", {"work_text": "not waiting for the vendor, no nightly copy"})
    r.ok("words in backticks, a fenced block and a blank line", {"work_text": "running `overnight.sh`\n\n```\novernight\n```"})
    r.no("the second line", {"work_text": "running the copy\n\nwaiting for the vendor"})
    r.no("only the first such line is named", {"work_text": "waiting for the bank\nwaiting for the vendor"})
    r.no("a line of 91 characters is cut", {"work_text": "waiting for " + "w" * 79})
    r.no("a line of 90 characters is not", {"work_text": "waiting for " + "w" * 78})
    r.ok("the item waits", {"work_text": "waiting for the vendor"}, wait_kind="relay", wait_event="the vendor", ask_by=day(5))
    r.ok("the item cannot be read", {"work_text": "waiting for the vendor", "after_open": raising}, after=["55"])
    words = (("keywords", "model_guards", {"overnight_words": ["until dawn"]}),)
    r.no("the instance's own words", {"work_text": "the copy runs until dawn"}, settings=words)
    r.no("the instance's own words leave the others", {"work_text": "the nightly copy"}, settings=words)
    r.ok("the instance's own words, not configured", {"work_text": "the copy runs until dawn"})


# ------------------------------------------------------------------------------------------------------------ the state rules: who moves the item
def _needs(env, H) -> None:
    r = Rules(env, "second_mover")
    r.when_set("needs", needs=["home-front", "home-stew"])
    r.ok("one session", needs=["home-front"])
    r.ok("a session and a background agent of the project", needs=["home-front", "team-back"])
    r.ok("only his call", needs=["decision"], ask=ASK)
    r.no("his call and a session", needs=["decision", "home-front"], ask=ASK)
    r.no("his call in capitals and a session", needs=["Decision", "home-front"], ask=ASK)
    r.no("his call and two sessions", needs=["decision", "home-front", "home-stew"], ask=ASK)
    r.ok("his call and a background agent of the project", needs=["decision", "team-back"], ask=ASK)
    r.no("a background agent of another project", needs=["home-front", "home-beta-bg"])
    r.ok("the instance allows more than one", {"one_mover": False}, needs=["home-front", "home-stew"])
    r.ok("the write names one", {"needs": ["home-front"]}, needs=["home-front", "home-stew"])
    r.no("the write names two", {"needs": ["home-front", "home-stew"]}, needs=["home-front"])
    r.no("the write names none", {"needs": ["decision", "home-front"]}, needs=[], ask=ASK)
    r.no("two sessions on a wait on an outside party", needs=["external", "home-front", "home-stew"], wait_kind="relay", wait_event="the vendor", ask_by=day(5))

    r = Rules(env, "decision_hold")
    r.when_set("hold", needs=["decision"], ask=ASK, hold=True)
    r.no("the write holds it", {"hold": True}, needs=["decision"], ask=ASK)
    r.ok("the write drops the hold", {"hold": False}, needs=["decision"], ask=ASK, hold=True)
    r.ok("his call, not held", needs=["decision"], ask=ASK)
    r.ok("held, not his call", needs=["home-front"], hold=True, wake=day(5), wait_basis={"wake": day(5), "text": "the trial ends"})

    r = Rules(env, "mover_state")
    r.when_set("mover", needs=["decision"], ask=ASK, mover="home-front")
    r.ok("he is the mover", needs=["decision"], ask=ASK, mover=H)
    r.ok("no mover is written", needs=["decision"], ask=ASK)
    r.no("on his step", state="your-step", step="press the button", mover="home-front")
    r.ok("an agent on work of its own", state="doing", mover="home-front")
    r.no("an agent, beside a wait field", needs=["decision"], ask=ASK, mover="home-front", ask_by=day(5))
    r.ok("a wait field on work in hand", state="doing", mover="home-front", ask_by=day(5))


def _mover(env, H) -> None:
    r = Rules(env, "owner_mover")
    r.when_set("mover", mover=H)
    r.no("on a create", {"creating": True}, mover=H)
    r.no("on a create, with a date", {"creating": True, "date_given": True}, mover=H)
    r.no("the write gives a date", {"date_given": True}, mover=H)
    r.no("the item waits on a stored date", {"until_wait": True}, mover=H)
    r.no("the item stores a wake", mover=H, wake=day(5))
    r.no("his step with no step", state="your-step", mover=H)
    r.ok("his step", state="your-step", step="press the button", mover=H)
    r.ok("his call", needs=["decision"], ask=ASK, mover=H)
    r.ok("his call, by its state", state="your-call", ask=ASK, mover=H)
    r.no("a stored state of work in hand", state="doing", mover=H)
    r.ok("the item waits", mover=H, wait_kind="relay", wait_event="the vendor", ask_by=day(5))
    r.ok("the owner is no mover", mover="home-front")

    r = Rules(env, "mover")
    for field in WAITS:
        r.no(f"the write sets {field}", {"touched": {field}}, mover="home-lost")
    for field in TEXTS[:3] + ("description", "goal", "links"):
        r.ok(f"the write sets only {field}", {"touched": {field}}, mover="home-lost")
    r.no("gone", mover="home-lost")
    r.no("unknown", mover="home-nobody")
    r.no("no one", owner="", project="", next="")
    r.ok("a live session", mover="home-stew")
    r.ok("him, on his call", mover=H, needs=["decision"], ask=ASK)
    r.ok("a background agent of the project with no pane", project="projects/beta", mover="home-beta-bg")
    r.no("a background agent of another project with no pane", mover="home-beta-bg")
    r.no("no id is shown for a new item", {"gid": ""}, mover="home-lost")
    r.no("a reading with no shown form and no label", bare=True, mover="home-lost")
    r.ok("a closed item", status="completed", mover="home-lost", subject="Killed job")
    r.ok("the item cannot be read", {"after_open": raising}, mover="home-lost", after=["55"])

    # what the registry and the fleet say of a session
    def state(name, refused, who, *, resolve=lambda w: "id-1", row=lambda sid: None, rows=None, known=lambda: True, given=None):
        from stackshot.fleet import fleet, sessions_registry
        from stackshot.model import model_guards as mg

        def fn():
            with patched(mg, time=types.SimpleNamespace(time=lambda: 1000.0)):
                c = mg.Ctx(given)
            c._rows, c._roles = {} if rows is None else rows, {}
            with patched(sessions_registry, resolve=resolve, row=row, available=known, display_name=lambda w: None, names_of=lambda w: []), patched(fleet, present=lambda r, now: r.get("here") == now):
                why = c.mover_problem(who, "projects/alpha")
            return ([mg.Problem("mover", why)] if why else []), []

        env.rule("mover", f"session {name}", fn, refused)

    unknown = {"resolve": lambda w: None, "row": lambda sid: {"state": "live"}}
    state("live in the registry", False, "s", row=lambda sid: {"state": "live"})
    state("retired in the registry", True, "s", row=lambda sid: {"state": "retired"}, rows={"s": {"here": 1000.0}})
    state("with no row in the registry", False, "s", rows={"s": {"here": 1000.0}})
    state("in a registry that cannot be read", False, "s", resolve=raising, rows={"s": {"here": 1000.0}})
    state("running, by its id", False, "s", rows={"s": {"here": 1000.0}, "t": {}}, **unknown)
    state("running at the time given", False, "s", given=2000.0, rows={"s": {"here": 2000.0}}, **unknown)
    state("running, by its name", False, "s", rows={"t": {"name": "s", "here": 1000.0}, "u": "no row"}, **unknown)
    state("with one of two panes running", False, "s", rows={"s": {}, "t": {"name": "s", "here": 1000.0}}, **unknown)
    state("with its pane gone", True, "s", rows={"s": {}, "t": {"name": "other", "here": 1000.0}}, **unknown)
    state("in the cloud", False, "cse_e1", rows={"t": {}}, **unknown)
    state("nobody knows, with a fleet", True, "s", rows={"t": {}}, known=lambda: False, **unknown)
    state("nobody knows, with a registry", True, "s", **unknown)
    state("nobody can know", False, "s", known=lambda: False, **unknown)
    state("nobody can know, the registry fails", False, "s", known=raising, **unknown)
    state("with no name", True, " ")

    def background(name, refused, *, who="s", project="projects/alpha", roles=None, shown=lambda w: None, names=lambda w: [], hub=lambda p, reg: reg["hub"]):
        from stackshot.anchors import anchors
        from stackshot.fleet import sessions_registry
        from stackshot.model import model_guards as mg

        def fn():
            c = mg.Ctx(now=1000.0)
            c._rows, c._roles = {"t": {}}, {"s": {"role": "back", "project": "projects/alpha"}} if roles is None else roles
            with patched(sessions_registry, resolve=lambda w: None, available=lambda: True, display_name=shown, names_of=names), patched(anchors, hub_of=hub, registry=mock.Mock(side_effect=[{"hub": "a hub"}, RuntimeError])):      # the pages are read once
                why = [c.mover_problem(who, project) for _ in range(2)][-1]
            return ([mg.Problem("mover", why)] if why else []), []

        env.rule("mover", f"background agent {name}", fn, refused)

    background("by its name", False)
    background("by its shown name", False, who="id-1", shown=lambda w: "s")
    background("by one of its names", False, who="id-1", names=lambda w: ["s", ""])
    background("whose names cannot be read", False, shown=raising)
    background("of another hub", True, hub=lambda p, reg: p, roles={"s": {"role": "back", "project": "projects/beta"}})
    background("of a hub that cannot be read", True, hub=raising)
    background("on an item of no project", True, project="")
    background("that is the front", True, roles={"s": {"role": "front", "project": "projects/alpha"}})
    background("with a row of no name", True, who="id-1", roles={"": {"role": "back", "project": "projects/alpha"}})
    background("that no page lists", True, roles={"t": {"role": "back", "project": "projects/alpha"}})

    r = Rules(env, "post_wake")
    timed = {"wait_kind": "time", "until": day(5)}
    r.when_set("mover", mover="home-lost", **timed)
    r.no("no one", owner="", project="", next="", **timed)
    r.no("a wait with no stored kind", state="parked", until=day(5), mover="home-lost")
    r.ok("a live session", mover="home-stew", **timed)
    r.ok("him", mover=H, **timed)


# ------------------------------------------------------------------------------------------------------------ the state rules: what the item waits on
def _wait_input(env, H) -> None:
    r = Rules(env, "wait_input")
    end = {"ask_by": day(5)}
    r.when_set("wait_kind", wait_kind="time")
    r.ok("time: with its date", wait_kind="time", until=day(5))
    r.ok("time: a recycle", wait_kind="time", recycle=True)
    r.no("time: a parked state", state="parked")
    r.no("anchor: neither the anchor nor the event", wait_kind="anchor", **end)
    r.no("anchor: no event", wait_kind="anchor", wait_anchor=PR, **end)
    r.no("anchor: no anchor", wait_kind="anchor", wait_event="the merge", **end)
    r.ok("anchor: both", wait_kind="anchor", wait_anchor=PR, wait_event="the merge", **end)
    r.ok("anchor: one scoped to the item", {"anchored": lambda i: True}, wait_kind="anchor", wait_event="the merge", **end)
    r.no("anchor: none scoped to the item", {"anchored": lambda i: False}, wait_kind="anchor", wait_event="the merge", **end)
    r.no("anchor: a state with no kind", {"anchored": lambda i: True}, state="outside", chase=day(5), until="")
    r.ok("anchor: a state with no kind, on a stored date", {"anchored": lambda i: False, "until_wait": True}, state="outside", wait_anchor=PR, wake=day(5))
    r.no("anchor: a kind, on a stored date", {"until_wait": True}, wait_kind="anchor", **end)
    r.no("item: none named", wait_kind="item", **end)
    r.no("item: a state with no kind", state="blocked", until="", wake=day(5))
    r.no("item: a state with no kind, on a stored date", {"until_wait": True}, state="blocked", wake=day(5))
    r.ok("item: one named", wait_kind="item", after=["55"], **end)
    r.no("event: no event the fleet reports", wait_kind="event", wait_event="whenever it happens", **end)
    r.ok("event: one the fleet reports", wait_kind="event", wait_event="recycle", **end)
    r.ok("list", wait_kind="list", until=day(9), wait_mode="all", waits=[{"kind": "relay", "event": "the vendor"}, {"kind": "item", "after": "55"}])
    r.no("relay: no party", wait_kind="relay", **end)
    r.ok("relay: a party", wait_kind="relay", wait_event="the vendor", **end)
    r.no("relay: a state with no kind", state="outside", ask_by=day(5))
    r.ok("relay: a state with no kind, on a stored date", {"until_wait": True}, state="outside", until=day(5))
    r.ok("relay: an item the server delivered", needs=["external"], check="delivered home-front m1", delivered={"by": "home-front"})
    r.no("relay: a delivery with no close kept", needs=["external"], check="delivered home-front m1", **end)
    r.no("relay: a close kept with another check", needs=["external"], check="pr_merged x", delivered={"by": "home-front"}, **end)


def _snooze(env, H) -> None:
    from stackshot.waits import waiting
    r = Rules(env, "snooze")
    cap = int(waiting.cap_days())
    given, noon = {"date_given": True}, waiting.wake_epoch(f"{TODAY.isoformat()}T00:00")

    def timed(n, **more):
        return {"wait_kind": "time", "until": day(n), **more}

    r.when_set("wait_kind", given, **timed(3))
    r.ok("a date stored earlier", **timed(3))
    r.ok("a date alone", given, until=day(3))
    r.no("a date and a hold in this write", {**given, "hold_given": True}, until=day(3))
    r.no("a hold with a wake", hold=True, wake=day(3))
    r.ok("a hold with a wake, on a stored date", {"until_wait": True}, hold=True, wake=day(3))
    r.ok("a wake on a wait of another kind", given, wait_kind="item", after=["55"], wake=day(3))
    r.ok("a wait on a time with no date", given, wait_kind="time", recycle=True)
    r.ok("a basis", given, **timed(3, wait_basis={"wake": day(3), "text": "the trial ends"}))
    r.no("a basis for another date", given, **timed(3, wait_basis={"wake": day(4), "text": "the trial ends"}))
    for name, quote in (("parks", "park it for now"), ("names a day", "look at it on Monday"), ("counts days", "look again in two days")):
        r.ok(f"his words: {name}", given, **timed(3, cap_ok={"wake": day(3), "quote": quote}))
    r.no("his words name no wait", given, **timed(3, cap_ok={"wake": day(3), "quote": "please look into it"}))
    r.no("his words are long", given, **timed(3, cap_ok={"wake": day(3), "quote": "w" * 81}))
    r.ok("his words: a park word of another language", given, **timed(3, cap_ok={"wake": day(3), "quote": "\ubcf4\ub958"}))
    r.no("his words name a number that is no date", given, **timed(3, cap_ok={"wake": day(3), "quote": "look into item 66 please"}))
    for word, quote in (("month_suffix", "3mo"), ("day_suffix", "4da"), ("week_suffix", "2wo"), ("hour_suffix", "5 ho"), ("weekday_suffix", "luneyo")):
        r.ok(f"his words in the instance's own language: {word}", given, settings=(("keywords", "dates", {word: [quote[-2:]]}),), **timed(3, cap_ok={"wake": day(3), "quote": quote}))
    r.no("his words are 80 characters", given, **timed(3, cap_ok={"wake": day(3), "quote": "w" * 80}))
    r.no("a date at the cap", given, now=noon, **timed(cap))
    r.no("a date past the cap", given, now=noon - 1, **timed(cap))
    r.no("a hold with a date under the cap", {**given, "hold_given": True}, **timed(3, hold=True))
    r.no("a stored time wait keeps its basis", {**given, "basis_kept": True}, **timed(3))
    r.no("a date that cannot be read", given, wait_kind="time", until="soon")
    r.no("no cap on this instance", given, settings=(("waiting", "cap_needs_owner", False),), **timed(400))
    r.no("a date 365 days out", given, now=noon, **timed(365))
    r.no("a date past 365 days", given, now=noon - 1, **timed(365))
    old, new = noon - cap * 86400.0, {"tag": "Acked-by", "checked": True, "ts": noon}
    for name, said in (("a step he did", {"kind": "acted", "tag": "Acked-by", "checked": True}), ("another tag", {"tag": "Noted", "checked": True, "ts": noon}), ("unchecked", {"tag": "Acked-by", "checked": False}),
                       ("unchecked, with why", {"tag": "Acked-by", "checked": False, "why": "no such message"}), ("at the cap", {**new, "ts": old}), ("older than the cap", {**new, "ts": old - 1}),
                       ("no time", {**new, "ts": "soon"}), ("for another date", new)):
        r.no(f"his words were sent and not recorded: {name}", {**given, "said_in": [said, "no entry"]}, now=noon, **timed(3))
    r.no("his words were sent, none readable", {**given, "said_in": ["no entry"]}, **timed(3))


def _no_end(env, H) -> None:
    r = Rules(env, "no_end")
    waits = {"anchor": {"wait_anchor": PR, "wait_event": "the merge"}, "item": {"after": ["55"]}, "relay": {"wait_event": "the vendor"}, "event": {"wait_event": "recycle"}}
    r.when_set("wait_kind", wait_kind="relay", **waits["relay"])
    for kind, fields in waits.items():
        r.no(f"{kind}: no date", wait_kind=kind, **fields)
        r.ok(f"{kind}: ask_by", wait_kind=kind, ask_by=day(5), **fields)
        r.ok(f"{kind}: until", wait_kind=kind, until=day(5), **fields)
    r.ok("item: a wake", wait_kind="item", wake=day(5), **waits["item"])
    r.no("relay: a wake", wait_kind="relay", wake=day(5), **waits["relay"])
    r.ok("relay: a wake this write gives", {"date_ends": True}, wait_kind="relay", wake=day(5), **waits["relay"])
    r.no("relay: no date this write gives", {"date_ends": True}, wait_kind="relay", **waits["relay"])
    old = {"state": "outside", "wait_event": "the vendor", "ask_by": day(5)}
    r.no("an old ask_by with no kind", **old)
    r.ok("an old ask_by with no kind, left alone", {"old_end_ok": True}, **old)
    r.ok("an old ask_by with no kind, and a wake this write gives", {"date_ends": True}, wake=day(6), **old)
    r.no("a state with no kind and only the old party and chase fields", state="outside", party="the vendor", chase=day(5))
    r.no("a state with no kind and no date", state="outside", wait_event="the vendor")
    r.no("an old ask_by with no kind, on an item", state="blocked", after=["55"], ask_by=day(5))
    r.ok("an old ask_by with no kind, on an item with a wake", state="blocked", after=["55"], ask_by=day(5), wake=day(6))
    r.ok("an item the server delivered", needs=["external"], check="delivered home-front m1", delivered={"by": "home-front"})
    r.ok("a time", wait_kind="time", recycle=True)
    r.ok("a list", wait_kind="list", until=day(9), wait_mode="any", waits=[{"kind": "relay", "event": "the vendor"}, {"kind": "item", "after": "55"}])


# ------------------------------------------------------------------------------------------------------------ several rules at once, and the sentences around them
def _together(env, H) -> None:
    kw = {"named_open": lambda ref: "55", "work_text": "waiting for the vendor", "date_given": True}
    alive = {"subject": "Killed job", "desc": "w" * 301, "goal": "tbd", "hold": True,
             "next": f"{H}: ! git pull\n{H}: paste demo@example.com into the form\nfix it\nhome-front: ship once {REF}55 is live\nhome-front: wait for the bank"}
    Rules(env, "alarm").no("every rule of an item in work, with an agent beside his call", kw, needs=["decision", "home-front", "home-lost"], ask=ASK, mover="home-lost", **alive)
    Rules(env, "alarm").no("every rule of an item in work, with him and no step", kw, needs=["home-front", "home-stew"], mover=H, **{**alive, "hold": False})
    Rules(env, "wait_input").no("every rule of a wait on another thing", kw, wait_kind="anchor", mover="home-lost", needs=["home-front", "home-stew"], subject="Killed job")
    Rules(env, "post_wake").no("every rule of a wait on a time", kw, wait_kind="time", until=day(3), mover="home-lost", needs=["home-front", "home-stew"], subject="Killed job")


def _sentences(env, H) -> None:
    from stackshot.model import model_guards as mg
    env.case("refusal/one-problem", lambda: mg.refusal([mg.Problem("a", "one thing is wrong.")]))
    env.case("refusal/two-problems", lambda: mg.refusal([mg.Problem("a", "one thing is wrong."), mg.Problem("b", "another is.")]))
    env.case("mover-problem/no-one", lambda: mg.Ctx().mover_problem("", ""))
    env.case("mover-problem/gone", lambda: mg.Ctx().mover_problem("home-lost", "projects/alpha"))
    env.case("mover-problem/unknown", lambda: mg.Ctx().mover_problem("home-nobody", "projects/alpha"))
    env.case("line-hint/label", lambda: mg.line_hint("Status: done"))
    env.case("line-hint/label-no-space", lambda: mg.line_hint("Status:done"))
    env.case("line-hint/no-space", lambda: mg.line_hint("home-front:do it"))
