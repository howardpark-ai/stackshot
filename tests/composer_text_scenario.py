"""Scenario test for the composer's text: an answer, comment or note box (form.hanswer on the home page, form.ianswer on the item page and in the brief's panel) draws no helper text.

The rule (said more than once): an instruction never sits in the composer, and never as a placeholder or a hover title. If it must be said at all it is behind a click-open "?" (ui/explain.py), whose popup is hidden until the click;
otherwise it is left out. What a composer may show: its buttons' labels (the arrow's is its aria-label), the click-open "?" trigger (a button with an aria-label and no text), the option cards of an ask (the answers, not instructions), the form's one
title (the bold line above it), and a field's name for a screen reader (a label not drawn: class avh, or an aria-label). Everything else visible in a form.hanswer / form.ianswer fails, by page, with the text:
  * a non-empty placeholder on a textarea or text input;
  * a title or data-hint attribute (a hover text) anywhere in the form;
  * an element whose class names a hint or help (ahint, hint, help, bhelp, ...) that is not hidden;
  * any visible text node outside the allowed parts above.
The scan is `scan(html)`; this suite runs it on the home page, three item pages (an ask with cards, a step, a comment box) and the brief's panel for the same three, and checks the scan itself on staged bad markup (each rule fails, naming the text),
so the check cannot pass by finding nothing. Fixture: the item page scenario's own (its head, up to the `BOX` line).

    tests/run-suite composer_text        -> exit 0 / 1"""
import html, os, re, sys
from html.parser import HTMLParser
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
_src = open(os.path.join(SCR, "item_page_scenario.py"), encoding="utf-8").read().split("\n")
_end = next(i for i, l in enumerate(_src) if l.startswith("BOX = "))
exec(compile("\n".join(_src[:_end + 1]), "item_page_fixture", "exec"))      # tmp, T, bd (the Board over the fixture store), BOX, check-less: the checks below are this file's own
bd, BOX = globals()["bd"], globals()["BOX"]                                 # the two the exec above made that this file reads, named for the reader
from stackshot.web.ui import brief as _brief

ran, fails = [], []
def check(name, ok, detail=None):
    ran.append(name)
    if not ok:
        fails.append(name); print(f"FAIL {name}" + (f": {detail}" if detail is not None else ""))

VOID = {"input", "br", "img", "meta", "link", "hr", "source", "wbr"}
SKIP = {"script", "style", "template", "svg"}
HELPCLS = re.compile(r"(?:^|[-_])(?:a?hint|help|bhelp|tip|hint-text)s?$|^a?hint$", re.I)


class _Scan(HTMLParser):
    """Walks a page; inside each form.hanswer / form.ianswer collects what a person could read there that is not the allowed set."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack, self.form, self.bad, self.forms = [], None, [], 0
    def _flags(self, tag, a):
        cls = (a.get("class") or "").split()
        return {"tag": tag, "hidden": "hidden" in a or "avh" in cls or tag in SKIP, "button": tag == "button", "cards": "acards" in cls or "acard" in cls,
                "xp": "xp" in cls, "title": tag == "b" and bool(self.stack) and self.stack[-1]["tag"] == "form" and self.stack[-1] is self.form,
                "label_avh": tag == "label" and "avh" in cls}
    def handle_starttag(self, tag, attrs):
        a = dict(attrs); fl = self._flags(tag, a)
        if tag == "form" and self.form is None and {"hanswer", "ianswer"} & set((a.get("class") or "").split()):
            self.form = fl; self.forms += 1; fl["form"] = True
        elif self.form is not None:
            if tag in ("textarea", "input") and a.get("type", "text") in ("text", "") and (a.get("placeholder") or "").strip():
                self.bad.append(f"a placeholder: {a['placeholder']!r}")
            if (a.get("title") or "").strip() and not self._in_hidden(): self.bad.append(f"a hover title: {a['title']!r}")
            if (a.get("data-hint") or "").strip(): self.bad.append(f"a data-hint: {a['data-hint']!r}")
            if not fl["hidden"] and not self._in_hidden():
                for c in (a.get("class") or "").split():
                    if HELPCLS.search(c): self.bad.append(f"an element with the class {c!r}")
        if tag not in VOID: self.stack.append(fl)
    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID and self.stack and self.stack[-1]["tag"] == tag: self.stack.pop()
    def handle_endtag(self, tag):
        while self.stack:
            top = self.stack.pop()
            if top.get("form") and top is self.form: self.form = None
            if top["tag"] == tag: break
    def _in_hidden(self):
        return any(f["hidden"] or f["xp"] and f["tag"] != "span" for f in self.stack) or any(f["hidden"] for f in self.stack)
    def handle_data(self, data):
        if self.form is None or not data.strip(): return
        if any(f["hidden"] or f["button"] or f["cards"] or f["xp"] or f["title"] for f in self.stack): return
        self.bad.append(f"visible text: {data.strip()[:80]!r}")


def scan(page: str) -> tuple[int, list[str]]:
    """(the number of composers found, the offending texts) of one page."""
    s = _Scan(); s.feed(page); return s.forms, s.bad


# ---- the scan itself, on staged bad markup: each rule fails and names the text; the good form passes
GOOD = ('<form class="ianswer" data-cards method="post" action="/x"><b>Your answer</b><label class="avh" for="t">Note</label><div class="acards"><label class="acard"><input type="radio" name="choice" value="a">'
        '<span class="alab">Ship</span><span class="adesc">Ship it now</span></label></div><div class="abox"><textarea id="t" name="text" rows="1"></textarea><div class="abtns-send">'
        '<button type="submit" class="b main sendbtn" name="act" value="answer" aria-label="Send"><svg><path d="M1 1"/></svg></button></div></div>'
        '<span class="xp" data-xp="k"><button type="button" class="xp-b" aria-label="Help: Send">?</button><span class="xp-pop" id="xp-k" role="tooltip" hidden>Pick an option or write a note</span></span>'
        '<p class="isent warn aerr" role="alert" hidden>Nothing sent</p></form>')
check("scan: a clean composer (title, cards, a label not drawn, the arrow, a click-open ? and its hidden popup, a hidden error line) is found and passes", scan(GOOD) == (1, []), scan(GOOD))
STAGED = {
    "a placeholder": (GOOD.replace('rows="1"', 'rows="1" placeholder="Enter sends, Shift+Enter for a new line"'), "Enter sends"),
    "the old inline hint": (GOOD.replace('<p class="isent', '<span class="ahint">Pick an option or write a note</span><p class="isent', 1), "Pick an option or write a note"),
    "a visible label": (GOOD.replace('<label class="avh" for="t">Note</label>', '<label class="anote" for="t">Note (optional)</label>'), "Note (optional)"),
    "text beside the arrow": (GOOD.replace('<div class="abtns-send">', '<div class="abtns-send"><span>Tap to send</span>'), "Tap to send"),
    "a hover title": (GOOD.replace('aria-label="Send">', 'aria-label="Send" title="Ctrl+Enter">'), "Ctrl+Enter"),
    "a hint class that is hidden by script only": (GOOD.replace('<p class="isent', '<p class="hint">Write something</p><p class="isent', 1), "Write something"),
}
for what, (bad_page, word) in STAGED.items():
    n, bad = scan(bad_page)
    check(f"scan: {what} fails, and the failure names the text", n == 1 and bad and any(word in b for b in bad), (n, bad))

# ---- the real pages: the home page, three item pages, the brief's panel for the same three
PAGES = {
    "home page": bd.html(),
    "item page, an ask with cards": bd.item_html("a1", answer=BOX),
    "item page, a step": bd.item_html("a23", answer=BOX),
    "item page, a comment box": bd.item_html("a9", answer=dict(BOX, action="/items/a9/answer")),
    "panel, an ask with cards": _brief.page(bd, "a1", BOX),
    "panel, a step": _brief.page(bd, "a23", BOX),
    "panel, a comment box": _brief.page(bd, "a9", dict(BOX, action="/items/a9/answer")),
}
for name, page in PAGES.items():
    n, bad = scan(page)
    check(f"{name}: {n} composer(s) drawn, and no helper text in them (no placeholder, no hover title, no hint element, no visible text but the allowed)", n >= 1 and not bad, f"{name}: {n} composer(s); {bad[:6]}")
check("the home page draws many composers (decision and step rows), each scanned", scan(PAGES["home page"])[0] >= 5, scan(PAGES["home page"])[0])
check("the panel keeps its click-open ? for the pick, closed: the popup is hidden and the words are in it only", PAGES["panel, an ask with cards"].count("Pick an option or write a note") == 1 and re.search(r'xp-pop"[^>]*hidden[^>]*>Pick an option or write a note', PAGES["panel, an ask with cards"]) is not None, None)

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
