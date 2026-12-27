"""tests/_refusal_record.py: runs the refusal cases of one module on the real code and keeps what each gave, as lines (tests/refusal_golden_scenario.py)."""
from __future__ import annotations

import datetime
import re
import time
import traceback
from typing import Any, Callable

# a moment as a refusal words it: weekday, month, day, the year when it is another one, and the clock
MOMENT = re.compile(r"\b(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun) (?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) \d{1,2}(?:st|nd|rd|th)(?: 20\d\d)? \d\d:\d\d\b")
REFUSALS = re.compile(r"(Error|Refused|Refusal)$")      # the names of the product's own refusal classes
BROKEN = object()      # what a case that broke gives back


class Recorder:
    def __init__(self, tmp: str, zone_offset: float) -> None:
        self.tmp, self.offset = tmp, zone_offset
        self.cases: dict[str, list[str]] = {}      # case → the lines of its refusal or verdict
        self.failed: list[str] = []
        self.first = self.last = 199      # the last made-up item before this case, and the last so far

    def new_id(self) -> int:
        """The number of a new made-up item, one no other case has."""
        self.last += 1
        return self.last

    def day(self, n: int) -> str:
        return time.strftime("%Y-%m-%d", time.gmtime(time.time() + n * 86400 + self.offset))

    def _lines(self, text: str, near: bool = False) -> list[str]:
        text = text.replace(self.tmp, "<tmp>")
        for i in range(self.first + 1, self.last + 1):      # numbered within the case: a case added or taken out changes no other answer
            text = re.sub(rf"\ba{i}\b", f"<item {i - self.first}>", text)
        if near:      # only a case that says its text holds a date counted from today: a date written into a refusal stays as written
            today = datetime.date.fromisoformat(self.day(0))

            def rel(m: "re.Match[str]") -> str:
                n = (datetime.date.fromisoformat(m.group(0)) - today).days
                return f"<today{n:+d}>" if abs(n) <= 800 else m.group(0)

            text = re.sub(r"(?<!\d)20\d\d-\d\d-\d\d(?!\d)", rel, text)      # a date with a clock behind it ("...T09:00") too
            text = MOMENT.sub("<moment>", text)
            text = re.sub(r"\b\d+ days out\b", "<n> days out", text)      # counted from the clock's hour, not the date
        # an item reference (`<name>#<n>`) is written `<name item n>`: the made-up ones are not kept in the shape of real ones
        return re.sub(r"\b([A-Za-z][\w-]*)#(\d+)", r"<\1 item \2>", text).split("\n")

    def _run(self, name: str, fn: Callable[[], Any]) -> Any:
        """What `fn` gives back, or the refusal it raises as "<class>: <message>"; BROKEN when it raises anything else."""
        if name in self.cases or name in self.failed:
            raise SystemExit(f"two refusal cases are called {name}")
        self.first = self.last
        try:
            return fn()
        except BaseException as e:  # noqa: BLE001  — a refusal is raised; anything else is a broken case
            if any(k.__name__ == "ToolError" or k.__module__.startswith("stackshot.") and REFUSALS.search(k.__name__) for k in type(e).__mro__):
                return f"{type(e).__name__}: {e}"
            return self._fail(name, f"{type(e).__name__}: {e}\n{''.join(traceback.format_tb(e.__traceback__)[-3:])}")

    def _fail(self, name: str, why: str) -> Any:
        self.failed.append(name)
        print(f"FAIL case {name}: {why}")
        return BROKEN

    def case(self, name: str, fn: Callable[[], Any], near: bool = False) -> None:
        """Run `fn` (a call into the product code with made-up input) and keep the refusal it gives: the class and message of the one it raises, or the sentence(s) it returns."""
        out = self._run(name, fn)
        if out is BROKEN:
            return
        text = _said(out)
        if not text:
            self._fail(name, f"nothing was refused (got {out!r:.300})")
            return
        self.cases[name] = self._lines(text, near)

    def rule(self, rule: str, name: str, fn: Callable[[], Any], refused: bool) -> None:
        """Run the write guards on one made-up write (`fn` gives back what `check` does: its problems and the broad wait words) and keep the whole verdict: each problem's key and field, in order, or
        "accepted". The text is kept for the problems of `rule` alone: two changes to the words of two rules then edit different lines. `refused` is what the case is there to show: `rule` refuses this write, or no rule does."""
        full = f"{rule}: {name}"
        out = self._run(full, fn)
        if out is BROKEN:
            return
        if isinstance(out, str):
            self._fail(full, f"the guards raised instead of giving a verdict: {out}")
            return
        problems, broad = out
        keys = [p.key for p in problems]
        if (rule not in keys) if refused else keys:
            self._fail(full, f"wanted {'a refusal by ' + rule if refused else 'no refusal'}, got {[(p.key, p.text) for p in problems]}")
            return
        said = [f"{p.key}{f' ({p.field})' if p.field else ''}{f': {p.text}' if p.key == rule else ''}" for p in problems] or ["accepted"]
        self.cases[full] = self._lines("\n".join(said + ([f"broad words: {', '.join(broad)}"] if broad else [])))


def _said(out: Any) -> str:
    """The sentences in what a call gave back: a string, a fault list, or the guards' Problems."""
    if isinstance(out, str):
        return out
    if isinstance(out, (list, tuple)):
        return "\n".join(t for t in (_said(x) for x in out) if t)
    if hasattr(out, "text") and isinstance(out.text, str):
        return out.text
    return ""
