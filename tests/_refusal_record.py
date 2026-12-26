"""tests/_refusal_record.py: runs one refusal case on the real code and notes which refusal sites it went through (tests/refusal_golden_scenario.py)."""
from __future__ import annotations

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


class Recorder:
    def __init__(self, tmp: str, zone_offset: float) -> None:
        self.tmp, self.offset = tmp, zone_offset
        self.sites = _rs.sites()
        self.files: dict[str, set[int]] = {}
        for s in self.sites:
            self.files.setdefault(ROOT + s.path, set()).update(range(s.first, s.last + 1))
        self.texts: dict[str, str] = {}
        self.reached: dict[int, list[str]] = {}
        self.failed: list[str] = []
        self._hits: set[tuple[str, int]] = set()

    def day(self, n: int) -> str:
        return time.strftime("%Y-%m-%d", time.gmtime(time.time() + n * 86400 + self.offset))

    def _trace(self, frame: Any, event: str, arg: Any) -> Any:
        lines = self.files.get(frame.f_code.co_filename)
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

    def case(self, name: str, fn: Callable[[], Any], near: bool = False) -> None:
        """Run `fn` (a call into the product code with made-up input) and keep the refusal it gives: the message of the refusal it raises, or the sentence(s) it returns."""
        if name in self.texts or name in self.failed:
            raise SystemExit(f"two refusal cases are called {name}")
        self._hits = set()
        old, old_thread = sys.gettrace(), threading.gettrace()
        sys.settrace(self._trace)
        threading.settrace(self._trace)
        try:
            out = fn()
        except BaseException as e:  # noqa: BLE001  — a refusal is raised; anything else is a broken case
            if not any(k.__name__ in _rs.REFUSALS for k in type(e).__mro__):
                self.failed.append(name)
                print(f"FAIL case {name}: {type(e).__name__}: {e}\n{''.join(traceback.format_tb(e.__traceback__)[-3:])}")
                return
            out = str(e)
        finally:
            sys.settrace(old)
            threading.settrace(old_thread)
        text = _said(out)
        if not text:
            self.failed.append(name)
            print(f"FAIL case {name}: nothing was refused (got {out!r:.300})")
            return
        self.texts[name] = self._normal(text, near)
        for i, s in enumerate(self.sites):
            if self._went_through(s, text):
                self.reached.setdefault(i, []).append(name)

    def _went_through(self, s: "_rs.Site", text: str) -> bool:
        chunks = [c for c in re.split(r"[{}|]|\n", s.words) if len(c.strip()) >= 6]
        said = not chunks or max(chunks, key=len) in text
        if s.scope == "<module>":
            return bool(chunks) and len(max(chunks, key=len)) >= 20 and said
        path = ROOT + s.path
        return said and any((path, n) in self._hits for n in range(s.first, s.last + 1))


def _said(out: Any) -> str:
    """The sentences in what a call gave back: a string, a fault list, or the guards' Problems."""
    if isinstance(out, str):
        return out
    if isinstance(out, (list, tuple)):
        return "\n".join(t for t in (_said(x) for x in out) if t)
    if hasattr(out, "text") and isinstance(out.text, str):
        return out.text
    return ""
