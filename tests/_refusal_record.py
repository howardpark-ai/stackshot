"""tests/_refusal_record.py: runs one refusal case on the real code and keeps what it gave: the text, the write guards' whole verdict, and the refusal sites it went through
(tests/refusal_golden_scenario.py)."""
from __future__ import annotations

import collections
import datetime
import re
import sys
import threading
import time
import traceback
from typing import Any, Callable

import _refusal_sites as _rs

ROOT = str(_rs.ROOT / "stackshot") + "/"
# a moment as a refusal words it: weekday, month, day, the year when it is another one, and the clock
MOMENT = re.compile(r"\b(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun) (?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) \d{1,2}(?:st|nd|rd|th)(?: 20\d\d)? \d\d:\d\d\b")


def public(text: str) -> str:
    """An item reference (`<name>#<n>`) written as `<name item n>`: the made-up ones are not kept in the shape of real ones."""
    return re.sub(r"\b([A-Za-z][\w-]*)#(\d+)", r"<\1 item \2>", text)


BROKEN = object()      # what a case that broke gives back


class Recorder:
    def __init__(self, tmp: str, zone_offset: float, trace: bool = True) -> None:
        self.tmp, self.offset, self.trace = tmp, zone_offset, trace
        self.sites = _rs.sites() if trace else []
        self.files: dict[str, set[int]] = {}
        for s in self.sites:
            self.files.setdefault(ROOT + s.path, set()).update(range(s.first, s.last + 1))
        self.texts: dict[str, str] = {}
        self.rules: dict[str, dict[str, Any]] = {}      # rule → case → the verdict of the write guards
        self.reached: dict[int, list[str]] = {}
        self.home: dict[str, str] = {}      # case → the module its text goes with in the golden files
        self.failed: list[str] = []
        self._hits: set[tuple[str, int]] = set()
        self._called = ""      # the module the running case called first

    def day(self, n: int) -> str:
        return time.strftime("%Y-%m-%d", time.gmtime(time.time() + n * 86400 + self.offset))

    def _trace(self, frame: Any, event: str, arg: Any) -> Any:
        file = frame.f_code.co_filename
        if not self._called and file.startswith(ROOT):
            self._called = file.removeprefix(ROOT)
        lines = self.files.get(file)
        if lines is None:
            return None

        def local(frame: Any, event: str, arg: Any) -> Any:
            if event == "line" and frame.f_lineno in lines:
                self._hits.add((frame.f_code.co_filename, frame.f_lineno))
            return local

        return local

    def _normal(self, text: str, near: bool) -> str:
        text = text.replace(self.tmp, "<tmp>")
        if near:      # only a case that says its text holds a date counted from today: a date written into a refusal stays as written
            today = datetime.date.fromisoformat(self.day(0))

            def rel(m: "re.Match[str]") -> str:
                n = (datetime.date.fromisoformat(m.group(0)) - today).days
                return f"<today{n:+d}>" if abs(n) <= 800 else m.group(0)

            text = re.sub(r"(?<!\d)20\d\d-\d\d-\d\d(?!\d)", rel, text)      # a date with a clock behind it ("...T09:00") too
            text = MOMENT.sub("<moment>", text)
            text = re.sub(r"\b\d+ days out\b", "<n> days out", text)      # counted from the clock's hour, not the date
        return public(text)

    def _run(self, name: str, fn: Callable[[], Any]) -> Any:
        """What `fn` gives back, or the message of the refusal it raises; BROKEN when it raises anything else."""
        self._hits, self._called = set(), ""
        old, old_thread = sys.gettrace(), threading.gettrace()
        if self.trace:
            sys.settrace(self._trace)
            threading.settrace(self._trace)
        try:
            return fn()
        except BaseException as e:  # noqa: BLE001  — a refusal is raised; anything else is a broken case
            if any(k.__name__ == "ToolError" or k.__module__.startswith("stackshot.") and _rs.REFUSALS.search(k.__name__) for k in type(e).__mro__):
                return str(e)
            return self._fail(name, f"{type(e).__name__}: {e}\n{''.join(traceback.format_tb(e.__traceback__)[-3:])}")
        finally:
            if self.trace:
                sys.settrace(old)
                threading.settrace(old_thread)

    def _fail(self, name: str, why: str) -> Any:
        self.failed.append(name)
        print(f"FAIL case {name}: {why}")
        return BROKEN

    def _reach(self, name: str, text: str) -> None:
        """Note the sites the case went through, and the module that words most of the text: the one the case called first where no site words it."""
        words: collections.Counter[str] = collections.Counter()
        for i, s in enumerate(self.sites):
            if self._went_through(s, text):
                self.reached.setdefault(i, []).append(name)
                words[s.path] += sum(len(c) for c in _chunks(s) if c in text)
        self.home[name] = min(words, key=lambda path: (-words[path], path)) if words else self._called

    def case(self, name: str, fn: Callable[[], Any], near: bool = False) -> None:
        """Run `fn` (a call into the product code with made-up input) and keep the refusal it gives: the message of the refusal it raises, or the sentence(s) it returns."""
        if name in self.texts or name in self.failed:
            raise SystemExit(f"two refusal cases are called {name}")
        out = self._run(name, fn)
        if out is BROKEN:
            return
        text = _said(out)
        if not text:
            self._fail(name, f"nothing was refused (got {out!r:.300})")
            return
        self.texts[name] = self._normal(text, near)
        self._reach(name, text)

    def rule(self, rule: str, name: str, fn: Callable[[], Any], refused: bool) -> None:
        """Run the write guards on one made-up write (`fn` gives back what `check` does: its problems and the broad wait words) and keep the whole verdict: each problem with its key and field, in order,
        or "accepted". `refused` is what the case is there to show: `rule` refuses this write, or no rule does."""
        cases = self.rules.setdefault(rule, {})
        full = f"{rule}: {name}"
        if name in cases or full in self.failed:
            raise SystemExit(f"two cases are called {full}")
        out = self._run(full, fn)
        if out is BROKEN:
            return
        problems, broad = out
        keys = [p.key for p in problems]
        if (rule not in keys) if refused else keys:
            self._fail(full, f"wanted {'a refusal by ' + rule if refused else 'no refusal'}, got {[(p.key, p.text) for p in problems]}")
            return
        said = [f"{p.key}{f' ({p.field})' if p.field else ''}: {p.text}" for p in problems]
        cases[name] = [self._normal(x, False) for x in said or ["accepted"]] + ([f"broad words: {', '.join(broad)}"] if broad else [])
        self._reach(full, "\n".join(said))

    def _went_through(self, s: "_rs.Site", text: str) -> bool:
        chunks = _chunks(s)
        said = not chunks or max(chunks, key=len) in text
        if s.scope == "<module>":
            return bool(chunks) and len(max(chunks, key=len)) >= 20 and said
        path = ROOT + s.path
        return said and any((path, n) in self._hits for n in range(s.first, s.last + 1))


def _chunks(s: "_rs.Site") -> list[str]:
    """The literal parts of a site's wording that are long enough to look for in a text."""
    return [c for c in re.split(r"[{}|]|\n", s.words) if len(c.strip()) >= 6]


def _said(out: Any) -> str:
    """The sentences in what a call gave back: a string, a fault list, or the guards' Problems."""
    if isinstance(out, str):
        return out
    if isinstance(out, (list, tuple)):
        return "\n".join(t for t in (_said(x) for x in out) if t)
    if hasattr(out, "text") and isinstance(out.text, str):
        return out.text
    return ""
