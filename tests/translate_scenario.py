"""Scenario test for the item translator (service/translate.py, service/translate_spend.py): a scratch store, a fake model, no network, no boto3.

  1  placeholders: code, fences, link targets, URLs, item and PR ids, page and session names, file names and identifiers are never sent and come back unchanged
  2  each rejection rule: a line missing or repeated, a placeholder missing, repeated or moved, a digit lost, a line break or a code fence added, an answer cut off
  3  not sent: text already mostly Korean, text with hardly any Latin letters, test items
  4  the fields of an item that are translated, the brief by its labeled parts
  5  spend: no cap, a cap that is no number, a cap reached, a log that cannot be read or written: no call
  6  a model error leaves the item file and the cache as they were; three tries a string; a service that is down costs no try
  7  off: with no [translate] section nothing is called, nothing is written and no thread starts; a missing boto3 fails nothing
  8  the watcher: an item changed after it was switched on gets a cache file, item files byte-identical
  9  the backfill: open items, then closed, then earlier versions from the store's git; a second run calls nothing; no cap no call
  10  long unbroken text is cut quickly, and a field over the length limit is not matched at all
  11  a spend log that opens but cannot grow (a full disk): no call
  12  an item that raises does not hold up the items after it
  13  an error after a paid call counts as a try of that string, so it is paid for three times at most
  14  a backfill skips an item that raises, goes on, and says how many it skipped; a disk error ends it
  15  an answer that was paid for and cannot be saved is paid for three times at most
  16  an item file nested too deep to load does not hold up the items after it
  17  two runs at once under one cap make no call past it
  18  a page link of any length is kept as written
  19  an option label that repeats its letter ("A: ...") is translated as a screen shows it, without the letter
  20  an answer with an unnumbered line after a numbered one is joined, not thrown away; a multi-line string whose answer has the wrong line numbers is asked again one line a call
  21  a string out of tries is parked, retried by the watcher after 1 hour, 6 hours and 24 hours, then given up with one line on stderr
  23  the model's own words (`Wait, ... as an instruction`, `Let me translate`) never come with a translation: rejected unless the source has them, a try each, parked after three; a cached entry that has them counts as missing
  22  the register: a sentence that ends in a plain verb form (-da, -jwo, -hae and the like) is rejected and a polite one, a noun fragment or a label is taken; a plain answer then a polite one is stored after one failed try; a canvas page's text nodes are not held to it
  24  people's names: kept as written or given by the names file; a required spelling reaches the model and is checked in its answer; one item made again with --item
  27  the model is told what a string is (a title, a button, an option's line, a step): a title is never stored as a statement, a label is kept whatever its ending
  25  reference link labels: an open decision is held in English until they are translated, and the watcher picks up those of open items that nobody changed
  31  a finished answer is not thrown away (a mark written out, a name said twice, a particle written both ways), and a goal, a status, a completed title, a mark's kind and an option's other half reach the model
  33  an option's Korean keeps each session name once, with its particle: a bad answer is asked again once, then the English stays; a name's particle takes the form of its sound
  35  a line already stored is not sent again: the same line in two fields of one save, a field with one new line, lines moved about, a cache written before lines were stored; a field marked to be made again sends them all; an option and a field with a role of its own never take another's
  36  fewer answers are thrown away: a long think still fits, a line or mark repeated to no effect is taken, a retry is told what was wrong, and the newest stored line wins
  37  every supported language: Korean text gets its English after the Korean calls, into translations/en/, under the same cap and with no backfill; readers pick by language

    tests/run-suite translate  -> exit 0 / 1"""
import contextlib, hashlib, io, json, os, pathlib, re, resource, subprocess, sys, threading, time
from decimal import Decimal

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _env
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="translate-"); T = pathlib.Path(tmp)

toml = _instance.apply(_instance.base_toml())
_env.write(tmp, toml, rulebook=False, timezone=None, rules=False)
for d in ("store/a", "state", "secrets"): (T / d).mkdir(parents=True)

from stackshot.core import config as cfg                     # noqa: E402
from stackshot.service import translate as tr                # noqa: E402
from stackshot.service import translate_spend as spend       # noqa: E402

FAILS = []


def check(name, ok, got=None):
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else f"   got: {got!r}"))
    if not ok:
        FAILS.append(name)


KO = chr(0xBC88) + chr(0xC5ED)          # two Hangul syllables: what the fake model puts before every line it "translates"
LINE = re.compile(r"^(\d+)\| (.*)$")


def sent_lines(user):
    return [(int(m.group(1)), m.group(2)) for m in (LINE.match(x) for x in user.splitlines()) if m]


def good(user):
    return "\n".join(f"{n}| {KO} {text}" for n, text in sent_lines(user))


class Fake:
    """A model that answers with `answer(user)` and keeps what it was sent."""
    def __init__(self, answer=good, tokens=(100, 100), stop="end_turn", error=None):
        self.answer, self.tokens, self.stop, self.error, self.calls = answer, tokens, stop, error, []

    def __call__(self, system, user, max_tokens):
        self.calls.append((system, user))
        if self.error:
            raise self.error
        return tr.Reply(self.answer(user), self.tokens[0], self.tokens[1], self.stop)


# ---------------------------------------------------------------- 1  placeholders
KEPT = ["`make check --full`", "https://example.com/a/b?x=1&y=2", "../docs/install.md", "projects/demo/item-translation", "[[projects/demo/other-page]]",
        "tracker#12", "acme/widgets#12", "#77", "demo-stack-engineer", "translate.py", "stackshot.example.toml", "daily_cap_usd", "STACKSHOT_CONFIG", "getUserName",
        "--backfill", "9f3c2ab41d", "someone@example.com", "writes.save", "run()"]
for word in KEPT:
    src = f"Please check that {word} still works after the release."
    p = tr.prepare(src)
    sent = p.request()
    check(f"placeholder: {word} is not sent", word not in sent and "still works after the release" in sent, sent)
    out = p.restore(good(sent))
    check(f"placeholder: {word} comes back unchanged", out == f"{KO} {src.replace('Please check that', 'Please check that')}" and word in out, out)

src = "## Result\n\n- see [the long report](https://example.com/report.html) today\n  1. second level line here\n\n```sh\nrm -rf build   # not prose\n```\n- [ ] last box of the list"
p = tr.prepare(src)
sent = p.request()
check("placeholder: a link's text is sent and its target is not", "the long report" in sent and "example.com" not in sent, sent)
check("placeholder: a fenced block is not sent", "rm -rf" not in sent and "```" not in sent, sent)
check("structure: markdown prefixes are not sent", all(not t.startswith(("-", "#", "1.", "[ ]")) for _, t in sent_lines(sent)), sent)
out = p.restore(good(sent))
check("structure: headings, bullets, indents, blank lines and the fence stand where they did",
      out == f"## {KO} Result\n\n- {KO} see [the long report](https://example.com/report.html) today\n  1. {KO} second level line here\n\n```sh\nrm -rf build   # not prose\n```\n- [ ] {KO} last box of the list", out)
p = tr.prepare("- demo-stack-engineer: once tracker#12 closes, move the `queue` over")
sent = p.request()
check("label: a name or id that opens a line with a colon is not sent, so it cannot be dropped", sent_lines(sent)[0][1].startswith("once "), sent)
check("label: ... and stands where it did", p.restore(good(sent)) == f"- demo-stack-engineer: {KO} once tracker#12 closes, move the `queue` over", p.restore(good(sent)))
p = tr.prepare("Ask kim-agent whether the long job ended.", names=["kim-agent"])
check("placeholder: a session name the item carries is kept, one hyphen too", "kim-agent" not in p.request() and "kim-agent" in p.restore(good(p.request())), p.request())
p = tr.prepare("The text " + chr(0x27E6) + "1" + chr(0x27E7) + " was typed by a person, next to `code` here.")
check("placeholder: text that already looks like a placeholder survives", p.restore(good(p.request())).count(chr(0x27E6) + "1" + chr(0x27E7)) == 1, p.request())


# ---------------------------------------------------------------- 2  rejection rules
def rejected(src, answer):
    p = tr.prepare(src)
    try:
        p.restore(answer(sent_lines(p.request())))
    except tr.Rejected as e:
        return str(e)
    return ""


TWO = "- the first line has 28 rows in `a.py`\n- the second line sees https://example.com/x too"


def joined(rows):
    return "\n".join(f"{n}| {t}" for n, t in rows)


MARK = re.compile(chr(0x27E6) + r"\d+" + chr(0x27E7))
check("reject: a good answer is taken", rejected(TWO, joined) == "", rejected(TWO, joined))
for name, answer in (
    ("a line is missing", lambda r: joined(r[:1])),
    ("a line is repeated", lambda r: joined(r + [(r[0][0], r[0][1] + " again")])),
    ("a line number that was not sent", lambda r: joined(r + [(9, "extra")])),
    ("an empty line", lambda r: joined([r[0], (r[1][0], "")])),
    ("a placeholder is missing", lambda r: joined([(r[0][0], MARK.sub("", r[0][1])), r[1]])),
    ("a placeholder is repeated", lambda r: joined([(r[0][0], r[0][1] + " " + MARK.search(r[0][1]).group()), r[1]])),
    ("a placeholder moved to another line", lambda r: joined([(r[0][0], MARK.sub(MARK.search(r[1][1]).group(), r[0][1])), (r[1][0], MARK.sub(MARK.search(r[0][1]).group(), r[1][1]))])),
    ("a digit is lost", lambda r: joined([(r[0][0], r[0][1].replace("28", "2")), r[1]])),
    ("a preamble is added", lambda r: "Here is the translation:\n" + joined(r)),
    ("a code fence is added", lambda r: "```\n" + joined(r) + "\n```"),
    ("a fence inside a line", lambda r: joined([(r[0][0], "``` " + r[0][1]), r[1]])),
):
    check(f"reject: {name}", rejected(TWO, answer) != "", "taken")
check("reject: a link whose brackets were lost", rejected("see [the report](https://example.com/r) for the numbers", lambda r: joined([(1, r[0][1].replace("]", "] and "))])) != "", "taken")
check("reject: a digit written as a word", rejected("wait for 3 days before the retry", lambda r: joined([(1, "wait for three days")])) != "", "taken")
check("a digit added is no loss", rejected("wait for three days before the retry", lambda r: joined([(1, "3 days")])) == "")

# ---------------------------------------------------------------- 3  what is not sent
hangul = chr(0xAC00) + chr(0xB098) + chr(0xB2E4)
check("skip: text already Korean, its English only code, a file name and a product name", not tr.wants(hangul * 10 + " `a_call()` translate.py stackshot sala gbrain 74 tracker#12"))
MIXED = "\uC67C\uCABD \uBA54\uB274\uB97C mockup\uB300\uB85C \uB9CC\uB4E4\uAE4C\uC694"          # a Korean sentence with the English word mockup in it
check("send: Korean text with an English word of its own is not done", tr.wants(MIXED) and tr.wants(hangul * 10 + " the release note is done") and tr.canvas_wants(MIXED))
check("send: the same Korean text without that word, or with it as code, a file name or a name, is done",
      not tr.wants(MIXED.replace("mockup", "")) and not tr.wants(MIXED.replace("mockup", "`mockup`")) and not tr.wants(MIXED.replace("mockup", "mock_up.py")) and not tr.wants(MIXED.replace("mockup", "Stackshot")) and not tr.wants(MIXED.replace("mockup", "gbrain")))
check("canvas term: the instructions name the Korean term for canvas and mockup", "\uCE94\uBC84\uC2A4" in tr.SYSTEM and '"canvas" and "mockup"' in tr.SYSTEM)
check("send: mostly English with a Korean name", tr.wants("The release note for " + hangul[:2] + " is written and waits for the review today"))
check("skip: fewer than 12 Latin letters", not tr.wants("Yes, ship it"[:10]))
check("skip: only code and a link", not tr.wants("`a_very_long_code_span_here` https://example.com/very/long/path"))
check("send: an English title", tr.wants("A request stays visible from handoff"))
check("skip: nothing", not tr.wants("") and not tr.wants("   "))

# ---------------------------------------------------------------- 4  the fields
FULL = {"id": "1", "subject": "S the subject of the item", "description": "D the description of the item", "status": "open", "metadata": {
    "goal": "G the goal of this item", "next": "N the next line of work", "ask": "A the question being asked", "reason": "R the reason it was closed",
    "outcome_text": "O how the item ended up", "check": "C the check that proves it", "then": "T what happens after that", "wait_reason": "W what the wait is for",
    "draft": "F the text to paste somewhere", "brief": "Question: Q shall we ship it today\nRisk: K nothing much can break",
    "options": [{"label": "L ship it right away", "line": "I ship the thing as it is now", "recommended": True}],
    "steps": [{"text": "P write the migration script", "status": "done", "tag": {"text": "U review is running now"}}],
    "work": [{"text": "V an old status line of work"}], "answers": [{"kind": "comment", "text": "M please also check the phone"}, {"kind": "decision", "choice": "Ship"}],
    "mover": "demo-agent", "pr": "not translated"}}
got = tr.item_strings(FULL)
check("fields: every listed field once", sorted(s[0] for s in got) == sorted("SDGNAROCTWFQKLIPUVM"), got)
check("fields: the brief goes by its parts, without the labels", "Q shall we ship it today" in got and not any(s.startswith(("Question:", "Risk:")) for s in got), got)
check("fields: an item with odd shapes gives what it can", tr.item_strings({"subject": "Only a subject here", "metadata": {"steps": "no list", "options": [1], "answers": None, "brief": 7}}) == ["Only a subject here"])

# ---------------------------------------------------------------- items and config for the rest


def put(n, subject, status="open", **meta):
    path = T / "store/a" / f"{n}.json"
    path.write_text(json.dumps({"id": str(n), "subject": subject, "description": "", "status": status, "metadata": meta}, indent=1), encoding="utf-8")
    return path


def configure(**table):
    cfg.CFG = {k: v for k, v in cfg.CFG.items() if k != "translate"}
    if table:
        cfg.CFG["translate"] = table


def reset():
    import shutil
    for p in (T / "state").iterdir():
        shutil.rmtree(p) if p.is_dir() else p.unlink()
    for p in (T / "store/a").glob("*.json"):
        p.unlink()


def item_of(path):
    return json.loads(path.read_text(encoding="utf-8"))


def cache_of(gid):
    p = T / "state/translations/ko" / f"{gid}.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}


def translator(fake, cap=Decimal("1"), kind=spend.DAILY):
    return tr.Translator(fake, kind=kind, cap=lambda: cap, model_id="global.anthropic.claude-haiku-5-5")


def run(t, gid, path):
    try:
        t.item(gid, item_of(path))
    except tr.Stop as e:
        return str(e)
    return ""


# ---------------------------------------------------------------- 35  lines that are stored are not sent again
def labelled(user):
    """`good`, with a `Goal:` or an ask's labels left in front of the Korean, as a model writes them."""
    put = lambda t: " \u00b7 ".join(re.sub(r"^((?:Goal|Decide|Recommend|Stakes): )?", lambda m: f"{m.group(1) or ''}{KO} ", x) for x in t.split(" \u00b7 "))
    return "\n".join(f"{n}| {put(t)}" for n, t in sent_lines(user))


def bodies(fake):
    return [t for _, u in fake.calls for _, t in sent_lines(u)]


ONE, TWO_, NEW = "write the migration script for the store", "review the change before the release", "send the release note to the team"
GOAL = "every saved page opens again for its readers"
ASKED, ADVISED = "whether the old pages move this week", "move them after the release is checked"
item = {"id": "40", "subject": "Move the saved pages to the new store", "status": "open",
        "description": f"- Goal: {GOAL}\n- the pages live in the old store for now",
        "metadata": {"goal": GOAL, "next": f"demo-agent: {ONE}\ndemo-agent: {TWO_}", "ask": f"Decide: {ASKED} \u00b7 Recommend: {ADVISED}",
                     "steps": [{"text": f"demo-agent: {ONE}"}, {"text": f"demo-agent: {TWO_}"}]}}
reset()
fake = Fake(labelled)
translator(fake).item("a40", item)
have = cache_of("a40")["strings"]
check("lines: every string of the item has its Korean", all(tr.kept(have, x) for x in tr.item_strings(item)), [x for x in tr.item_strings(item) if not tr.kept(have, x)])
check("lines: one save calls once a field, not again for a step or an ask's part; the goal has its own call and instructions", len(fake.calls) == 5 and [u for s, u in fake.calls if tr.ROLES["goal"] in s] == [f"1| {GOAL}"], (len(fake.calls), bodies(fake)))
check("lines: a step's Korean is its line of next", tr.kept(have, f"demo-agent: {ONE}") == f"demo-agent: {KO} {ONE}" and tr.kept(have, GOAL) == f"{KO} {GOAL}" and tr.kept(have, ADVISED) == f"{KO} {ADVISED}", have)

item["metadata"]["next"] = f"demo-agent: {ONE}\ndemo-agent: {NEW}"
again = Fake(labelled)
translator(again).item("a40", item)
check("lines: a field with one new line sends that line alone", len(again.calls) == 1 and bodies(again) == [NEW], bodies(again))
check("lines: ... and is stored whole, its old line as it was", tr.kept(cache_of("a40")["strings"], item["metadata"]["next"]) == f"demo-agent: {KO} {ONE}\ndemo-agent: {KO} {NEW}", cache_of("a40"))

item["metadata"]["next"] = f"demo-agent: {NEW}\ndemo-agent: {TWO_}\ndemo-agent: {ONE}"
moved = Fake(labelled)
translator(moved, cap=Decimal("0")).item("a40", item)
check("lines: a field whose lines are all stored makes no call, the cap spent or not", not moved.calls and tr.kept(cache_of("a40")["strings"], item["metadata"]["next"]) == f"demo-agent: {KO} {NEW}\ndemo-agent: {KO} {TWO_}\ndemo-agent: {KO} {ONE}", (bodies(moved), cache_of("a40")))

reset()      # a cache written before lines were stored: whole strings only
(T / "state/translations/ko").mkdir(parents=True)
(T / "state/translations/ko/a41.json").write_text(json.dumps({"strings": {tr.key(f"demo-agent: {ONE}"): f"demo-agent: {KO} {ONE}"}, "tries": {}}), encoding="utf-8")
old = Fake()
translator(old)._source("a41", f"demo-agent: {ONE}\ndemo-agent: {TWO_}", [], role="step")
check("lines: an older cache's strings serve as lines", bodies(old) == [f"demo-agent: {TWO_}"], bodies(old))

whole = f"- {ONE}\n- {TWO_}"
reset()
translator(Fake())._source("a42", whole, [])
with tr._cache("a42") as c:
    c["redo"].append(tr.key(whole))
remade = Fake(lambda u: "\n".join(f"{n}| {KO}{KO} {t}" for n, t in sent_lines(u)))
translator(remade)._source("a42", whole, [])
later = Fake()
translator(later)._source("a42", f"* {ONE}", [])
check("lines: a field marked to be made again sends every line, and its lines take the new Korean", bodies(remade) == [ONE, TWO_] and not later.calls and tr.kept(cache_of("a42")["strings"], f"* {ONE}") == f"* {KO}{KO} {ONE}", (bodies(remade), cache_of("a42")))

# an option's label or line never takes a stored part or line: not from the ask's Recommend part of the same save, nor from a description line of an earlier one
PICK, DOES = "keep the old pages for now", "the old pages stay until the release is checked"
choice = {"id": "44", "subject": "Move the saved pages to the new store", "status": "open", "description": f"- {DOES}\n- the pages live in the old store for now",
          "metadata": {"needs": ["decision"], "ask": f"Decide: {ASKED} \u00b7 Recommend: {PICK}"}}
reset()
translator(Fake(labelled)).item("a44", choice)
choice["metadata"]["options"] = [{"label": PICK, "line": DOES}, {"label": ADVISED, "line": GOAL}]
opts = Fake(labelled)
translator(opts).item("a44", choice)
asked_as = {t: s for s, u in opts.calls for _, t in sent_lines(u)}
check("lines: an option's line is sent with the option's instructions, though the same text is stored as a description line", "is an option of a decision" in asked_as.get(DOES, "") and tr.ROLES["line"] in asked_as[DOES], sorted(asked_as))
reset()
same = {"id": "45", "subject": "Move the saved pages to the new store", "status": "open",
        "metadata": {"ask": f"Decide: {ASKED} \u00b7 Recommend: {PICK}", "options": [{"label": PICK, "line": DOES}]}}
once = Fake(labelled)
translator(once).item("a45", same)
check("lines: ... and in one save, the label the ask recommends is still sent as a label", [s for s, u in once.calls if u.splitlines()[0] == f"1| {PICK}" and tr.ROLES["choice"] in s and "is an option of a decision" in s] != [], bodies(once))

reset()
with tr._cache("a43") as c:
    c["strings"][tr.key(ONE)] = f"{KO} {ONE} \ud558\uc138\uc694"
unfit = Fake()
translator(unfit)._source("a43", f"- {ONE}\n- {TWO_}", [], role="goal")
check("lines: a stored line that does not fit the field's role is sent again", bodies(unfit) == [ONE, TWO_], bodies(unfit))

# ---------------------------------------------------------------- 2b  the register: a sentence for a reader is polite Korean, never plain (the Korean below is written as escapes)
STEP = "Do the test-email check on your two Google Cloud contacts and write back what you see"
HEAD = "\uB450 Google Cloud \uC5F0\uB77D\uCC98\uC5D0\uC11C test-email \uD655\uC778\uC744 \uD558\uACE0"
PLAIN_ANSWERS = {
    "write it back (-\uC918)": HEAD + " \uBCF8 \uB0B4\uC6A9\uC744 \uC801\uC5B4 \uC918",
    "tell me (-\uC918)": HEAD + " \uC5B4\uB5BB\uAC8C \uBCF4\uC774\uB294\uC9C0 \uC54C\uB824 \uC918",
    "do it (-\uD55C\uB2E4)": HEAD + " \uBCF8 \uB0B4\uC6A9\uC744 \uC801\uB294\uB2E4. \uC774\uC5B4\uC11C \uD655\uC778\uD55C\uB2E4",
    "a feeling (-\uB4E0\uB2E4)": HEAD + " \uBCF8 \uB0B4\uC6A9\uC744 \uC801\uC744 \uD544\uC694\uAC00 \uC788\uB2E4\uB294 \uC0DD\uAC01\uC774 \uB4E0\uB2E4",
    "a plain sentence among polite ones": "\uD655\uC778\uD574 \uBCF4\uC138\uC694. \uACB0\uACFC\uB97C \uC801\uC5B4 \uC918.\n\uADF8\uB2E4\uC74C \uC54C\uB824 \uC8FC\uC138\uC694",
    "plain after a link and a code span": "[\uBCF4\uACE0\uC11C](https://example.com/r)\uB97C `check()` \uB85C \uD655\uC778\uD55C\uB2E4",
    "-\uD574": HEAD + " \uBC14\uB85C \uD655\uC778\uD574",
    "-\uC5B4": HEAD + " \uB0B4\uC6A9\uC744 \uC77D\uC5B4",
    "-\uC9C0": HEAD + " \uBB50\uAC00 \uBCF4\uC774\uB294\uC9C0",
    "-\uAE4C": HEAD + " \uBB58 \uC801\uC744\uAE4C",
    "-\uB77C": HEAD + " \uC801\uC73C\uB77C",
    "-\uC57C": HEAD + " \uADF8\uAC8C \uB9DE\uB294\uC9C0 \uBCF4\uB294 \uAC70\uC57C",
    "a plain sentence next to the label word da": "\uC774\uAC83\uC744 \uC2E4\uD589\uD55C\uB2E4",
    "-boja": HEAD + " \uAC19\uC774 \uD655\uC778\uD574 \uBCF4\uC790",
    "-dwae": HEAD + " \uC774\uB300\uB85C \uD574\uB3C4 \uB3FC",
    "-dwae alone": "\uC548 \uB3FC",
    "-eottae": "\uC774\uAC74 \uC5B4\uB54C?",
    "-lge": "\uBC14\uB85C \uD574 \uC904\uAC8C",
    "-lge, another": "\uB0B4\uAC00 \uBCFC\uAC8C. \uACB0\uACFC\uB97C \uC801\uC744\uAC8C",
    "-a": "\uC774\uAC8C \uB9DE\uC544",
    "-a, a verb": "\uADF8\uAC74 \uC88B\uC544. \uC774\uBBF8 \uC54C\uC544",
}
POLITE_ANSWERS = {
    "-\uC138\uC694": HEAD + " \uBCF8 \uB0B4\uC6A9\uC744 \uC801\uC73C\uC138\uC694. \uC774\uC5B4\uC11C \uD074\uB9AD\uD558\uC138\uC694",
    "-\uC8FC\uC138\uC694": HEAD + " \uBCF8 \uB0B4\uC6A9\uC744 \uC801\uC5B4 \uC8FC\uC138\uC694",
    "-\uD569\uB2C8\uB2E4": HEAD + " \uBCF8 \uB0B4\uC6A9\uC744 \uC801\uC2B5\uB2C8\uB2E4. \uB2E4\uC74C \uB2E8\uACC4\uB85C \uC774\uB3D9\uD569\uB2C8\uB2E4",
    "-\uD574\uC694": HEAD + " \uBCF8 \uB0B4\uC6A9\uC744 \uC801\uC5B4\uC694. \uD655\uC778\uD574\uC694",
    "-\uB2C8\uAE4C / -\uB098\uC694": "\uBB34\uC5C7\uC774 \uBCF4\uC785\uB2C8\uAE4C? \uC5B4\uB5BB\uAC8C \uBCF4\uC774\uB098\uC694?",
    "-\uC2ED\uC2DC\uC624": "\uACB0\uACFC\uB97C \uC54C\uB824 \uC8FC\uC2ED\uC2DC\uC624",
    "a noun fragment": "Gmail \uB85C\uADF8\uC778 \uD398\uC774\uC9C0",
    "a noun fragment of two lines": "\uD14C\uC2A4\uD2B8 \uC774\uBA54\uC77C \uD655\uC778 \uACB0\uACFC\n\uD55C\uAD6D\uC5B4 \uBA54\uC2DC\uC9C0",
    "a label line": "\uACB0\uACFC:",
    "an English-only line": "Done",
    "a polite sentence that ends in code": "\uB2E4\uC74C\uC744 \uC2E4\uD589\uD558\uC138\uC694: `make check`",
    "a file name at the end": "\uB2E4\uC74C \uD30C\uC77C\uC744 \uC5F4\uC5B4 \uC8FC\uC138\uC694 translate.py",
    "until (deadline label)": "\uB9C8\uAC10: \uAE08\uC694\uC77C\uAE4C\uC9C0",
    "from ... until": "\uC6D4\uC694\uC77C\uBD80\uD130 \uAE08\uC694\uC77C\uAE4C\uC9C0",
    "than": "\uC608\uC0C1\uBCF4\uB2E4",
    "-lji": "\uBB34\uC5C7\uC744 \uBCD1\uD569\uD560\uC9C0",
    "-eulji": "\uC5B4\uB5BB\uAC8C \uACB0\uC815\uD560\uC9C0",
    "-hapsida": "\uAC19\uC774 \uD655\uC778\uD569\uC2DC\uB2E4",
    "-psida": "\uC774\uC81C \uAC11\uC2DC\uB2E4",
    "noun idea": "\uC88B\uC740 \uC544\uC774\uB514\uC5B4",
    "noun reviewer": "\uB2F4\uB2F9 \uB9AC\uBDF0\uC5B4",
    "noun storage": "\uC2A4\uD1A0\uB9AC\uC9C0",
    "noun package": "\uD328\uD0A4\uC9C0",
    "noun misunderstanding": "\uC624\uD574",
    "noun disaster": "\uC7AC\uD574",
    "noun location": "\uC18C\uC7AC\uC9C0",
    "noun sea": "\uBC14\uB2E4",
    "noun user": "\uC0AC\uC6A9\uC790",
    "noun person in charge": "\uB2F4\uB2F9\uC790",
    "-geyo": "\uBC14\uB85C \uD574 \uC904\uAC8C\uC694",
    "-nayo": "\uC774\uAC74 \uC5B4\uB5A4\uAC00\uC694? \uB9DE\uB098\uC694?",
    "-ayo": "\uC774\uAC8C \uB9DE\uC544\uC694",
    "-eoyo": "\uC774\uAC74 \uC5B4\uB54C\uC694?",
    "-haeyo": "\uBC14\uB85C \uD574\uC694",
    "-seyo": "\uC774\uAC74 \uD655\uC778\uD558\uC138\uC694",
    "-seumnida": "\uC774\uAC74 \uB9DE\uC2B5\uB2C8\uB2E4",
    "noun layer": "\uAE30\uBCF8 \uB808\uC774\uC5B4",
    "noun player": "\uD50C\uB808\uC774\uC5B4",
    "noun media": "\uBBF8\uB514\uC5B4",
    "an adverb": "\uBE60\uB974\uAC8C",
    "the interjection": "\uC544",
    "a label: both (a numeral and the word da)": "\uB458 \uB2E4",
    "a label: both (modu)": "\uB458 \uBAA8\uB450",
    "a label: both sides": "\uC591\uCABD \uBAA8\uB450",
}
for name, ans in PLAIN_ANSWERS.items():
    check(f"register: {name} is rejected", tr._plain(ans), ans)
for name, ans in POLITE_ANSWERS.items():
    check(f"register: {name} is taken", not tr._plain(ans), ans)
for name, ans in PLAIN_ANSWERS.items():
    check(f"register: restore rejects {name} as plain register", rejected(STEP, lambda r, a=ans: joined([(r[0][0], a)])) == "plain register", rejected(STEP, lambda r, a=ans: joined([(r[0][0], a)])))
for name, ans in POLITE_ANSWERS.items():
    check(f"register: restore takes {name}", rejected(STEP, lambda r, a=ans: joined([(r[0][0], a)])) == "", rejected(STEP, lambda r, a=ans: joined([(r[0][0], a)])))
MARKED = "Open `translate.py` and look at the column"
check("register: a mark (code) is set aside before the check", rejected(MARKED, lambda r: joined([(1, MARK.search(r[0][1]).group() + " \uB97C \uC5F4\uC5B4 \uCE7C\uB7FC\uC744 \uBCF8\uB2E4")])) == "plain register")
check("register: ... and a polite line with a mark passes", rejected(MARKED, lambda r: joined([(1, MARK.search(r[0][1]).group() + " \uB97C \uC5F4\uC5B4 \uCE7C\uB7FC\uC744 \uBCF4\uC138\uC694")])) == "")

# a reader's own words, quoted in the source, are kept in whatever register they were said
SAID = "\uBE4C\uB4DC \uC18D\uB3C4\uB97C \uBCF4\uACE0 \uC2F6\uC5B4."          # a plain (-eo) sentence, as a person says it
QUOTING = f'Dana asked on Monday: "{SAID}" before the meeting'
for name, quote in (("as the source has it", f'"{SAID}"'), ("without its period, in curly quotes", chr(0x201C) + SAID[:-1] + chr(0x201D))):
    answer = lambda r, q=quote: joined([(1, "\uC6D4\uC694\uC77C\uC5D0 " + q + " \uB77C\uACE0 \uBB3C\uC5C8\uC2B5\uB2C8\uB2E4")])
    tail = lambda r, q=quote: joined([(1, "\uC6D4\uC694\uC77C\uC758 \uC9C8\uBB38: " + q)])
    check(f"register: a quoted plain sentence of the source, {name}, is taken", rejected(QUOTING, answer) == "" and rejected(QUOTING, tail) == "", (rejected(QUOTING, answer), rejected(QUOTING, tail)))
check("register: ... a plain sentence around the quote is still rejected", rejected(QUOTING, lambda r: joined([(1, f'"{SAID}" \uB77C\uACE0 \uBB3C\uC5C8\uB2E4')])) == "plain register")
check("register: ... and so is a plain quote the source does not hold", rejected(QUOTING, lambda r: joined([(1, '\uC9C8\uBB38: "\uB2E4\uC2DC \uD574\uC918"')])) == "plain register")

# a model that answers plain and then polite: the first answer is a failed try, the second is stored
reset()
one = put(1, "", next=STEP)      # not the title: a title takes no request form
answers = [PLAIN_ANSWERS["write it back (-\uC918)"], POLITE_ANSWERS["-\uC138\uC694"]]
fake = Fake(answer=lambda u: joined([(n, answers.pop(0)) for n, _ in sent_lines(u)]))
t = translator(fake)
run(t, "a1", one)
check("register: the first answer, plain, is not stored and counts as a try", cache_of("a1")["strings"] == {} and cache_of("a1")["tries"] == {tr.key(STEP): 1} and t.failed == 1, cache_of("a1"))
run(t, "a1", one)
check("register: the second answer, polite, is stored, with one failed try counted", cache_of("a1")["strings"] == {tr.key(STEP): POLITE_ANSWERS["-\uC138\uC694"]} and t.failed == 1 and t.stored == 1 and len(fake.calls) == 2, (cache_of("a1"), t.failed, t.stored, len(fake.calls)))
# plain every time: three tries, then parked, nothing stored
reset()
one = put(1, STEP)
fake = Fake(answer=lambda u: joined([(n, PLAIN_ANSWERS["tell me (-\uC918)"]) for n, _ in sent_lines(u)]))
t = translator(fake)
for _ in range(5):
    run(t, "a1", one)
c = cache_of("a1")
check("register: plain every time: three tries, then parked, nothing stored", len(fake.calls) == 3 and c["strings"] == {} and tr.key(STEP) in c.get("parked", {}), (len(fake.calls), c))
# the prompt asks for it
check("register: the prompt asks for the polite register and forbids the plain one", "\uC874\uB313\uB9D0" in tr.SYSTEM and "\uBC18\uB9D0" in tr.SYSTEM and "one register throughout" not in tr.SYSTEM)
check("questions: the prompt asks for a question as a person would ask it, not word for word", "not word for word" in tr.SYSTEM and "a question" in tr.SYSTEM and "What keeps X apart from Y?" in tr.SYSTEM and "\uC5B4\uB514\uAE4C\uC9C0 \uBD84\uB9AC\uD560\uAE4C\uC694" in tr.SYSTEM)
# a canvas page's text nodes are not held to the register: the same plain answer is stored when it goes by `put`
reset()
batch = "Setup guide for the board\nOpen the report page"
fake = Fake(answer=lambda u: joined([(1, "\uBCF4\uB4DC \uC124\uC815 \uC548\uB0B4"), (2, "\uBCF4\uACE0\uC11C \uD398\uC774\uC9C0\uB97C \uC5F0\uB2E4")]))
t = translator(fake)
put_to = lambda c, a: c["strings"].update({"batch": a})
check("register: the text nodes of a canvas page are not held to it", t._source("canvas-1", batch, [], put_to) is True and cache_of("canvas-1")["strings"].get("batch", "").endswith("\uB2E4") and t.failed == 0, cache_of("canvas-1"))


# ---------------------------------------------------------------- 5  spend
reset()
one = put(1, "Write the release note for the new board", goal="People can read what changed")
LOG = T / "state/translate-spend.log"
for name, cap in (("no cap", None), ("a cap of zero", Decimal("0"))):
    fake = Fake(); why = run(translator(fake, cap=spend.cap_of(cap if cap is None else int(cap))), "a1", one)
    check(f"spend: {name}: no call", not fake.calls and why != "" and not cache_of("a1"), (fake.calls, why))
for bad in ("5", True, float("nan"), -1):
    configure(enabled=True, daily_cap_usd=bad)
    check(f"spend: daily_cap_usd = {bad!r} reads as no cap", tr.settings().daily_cap is None, tr.settings())
configure(enabled=True)
check("spend: no daily_cap_usd reads as no cap", tr.settings().daily_cap is None)
configure(enabled=True, daily_cap_usd=1)
check("spend: a number is the cap", tr.settings().daily_cap == Decimal("1"), tr.settings())

LOG.write_text("not a spend line\n", encoding="utf-8")
fake = Fake(); why = run(translator(fake), "a1", one)
check("spend: a log that cannot be parsed: no call", not fake.calls and "cannot be read" in why, why)
LOG.unlink(); LOG.mkdir()
fake = Fake(); why = run(translator(fake), "a1", one)
check("spend: a log that cannot be opened: no call", not fake.calls and why != "", why)
LOG.rmdir()
spend.record(LOG, spend.DAILY, Decimal("1"))
fake = Fake(); why = run(translator(fake), "a1", one)
check("spend: the cap reached: no call", not fake.calls and "reached" in why, why)
LOG.unlink()
spend.record(LOG, spend.DAILY, Decimal("5"), now=time.time() - 2 * 86400)
fake = Fake(); why = run(translator(fake), "a1", one)
check("spend: another day's spend does not count", len(fake.calls) == 2 and why == "", (len(fake.calls), why))
rows = [json.loads(x) for x in LOG.read_text(encoding="utf-8").splitlines()]
want = (100 * Decimal("0.10") + 100 * Decimal("0.50")) / 1_000_000
check("spend: each call is logged in dollars at the model's list price", [Decimal(r["usd"]) for r in rows[1:]] == [want, want], rows)
check("spend: a model with no price is charged at the dearest", spend.price("some.new-model", 1_000_000, 0) == spend.price("claude-fable-5-1", 1_000_000, 0) > spend.price("global.anthropic.claude-haiku-5-5", 1_000_000, 0))
reset()
one = put(1, "Write the release note for the new board", goal="People can read what changed")
fake = Fake(tokens=(1_000_000, 1_000_000))
why = run(translator(fake, cap=Decimal("0.5")), "a1", one)
check("spend: the call that reaches the cap is the last one", len(fake.calls) == 1 and "reached" in why, (len(fake.calls), why))

# ---------------------------------------------------------------- 6  errors
reset()
one = put(1, "Write the release note for the new board", goal="People can read what changed")
bytes_before = one.read_bytes()
run(translator(Fake()), "a1", one)
before = cache_of("a1")
check("cache: each string under the hash of its source", before["strings"] == {tr.key(s): f"{KO} {s}" for s in ("Write the release note for the new board", "People can read what changed")}, before)
put(1, "Write the release note for the new board", goal="People can read what changed", ask="Shall we publish the note today?")
bytes_before = one.read_bytes()
fake = Fake(error=RuntimeError("boom"))
why = run(translator(fake), "a1", one)
after = cache_of("a1")
check("error: a model error leaves the item file as it was", one.read_bytes() == bytes_before)
check("error: ... and the cache's translations as they were", after["strings"] == before["strings"] and why == "", (after, why))
for _ in range(4):
    run(translator(fake), "a1", one)
check("error: at most three tries a string", len(fake.calls) == 3, len(fake.calls))
put(1, "Write the release note for the new board", goal="People can read what changed", ask="Shall we publish the note tomorrow?")
fake = Fake(answer=lambda u: "no numbers at all")
for _ in range(5):
    run(translator(fake), "a1", one)
check("error: a rejected answer is tried three times and never stored", len(fake.calls) == 3 and cache_of("a1")["strings"] == before["strings"], len(fake.calls))
put(1, "Write the release note for the new board", goal="People can read what changed", ask="Shall we publish the note next week?")
fake = Fake(stop="max_tokens")
run(translator(fake), "a1", one)
check("reject: an answer cut off at the token limit is not stored", len(fake.calls) == 1 and cache_of("a1")["strings"] == before["strings"])
fake = Fake(error=tr.Unavailable("no credentials"))
whys = [run(translator(fake), "a1", one) for _ in range(5)]
tries = cache_of("a1")["tries"].get(tr.key("Shall we publish the note next week?"))
check("error: a service that is down stops the run and costs the string no try", all("no credentials" in w for w in whys) and tries == 1, (whys, tries))

# ---------------------------------------------------------------- 7  off
reset(); configure()
put(1, "Write the release note for the new board")
made = []
w = tr.Watcher(make_model=lambda s: made.append(s) or Fake())
w.run_once()
check("off: no [translate] section: no model, no file", not made and not list((T / "state").iterdir()), (made, list((T / "state").iterdir())))
check("off: ... and no thread", tr.start() == [] and not any(t.name == "translate" for t in threading.enumerate()))
for table in ({"enabled": False, "daily_cap_usd": 1}, {"enabled": "true", "daily_cap_usd": 1}, {"daily_cap_usd": 1}):
    configure(**table)
    check(f"off: {table} is off", tr.settings() is None and tr.start() == [])
configure(enabled=True)      # on, no cap
w = tr.Watcher(make_model=lambda s: made.append(s) or Fake())
w.run_once(); put(2, "Another item saved after the switch on"); w.run_once()
check("off: on with no cap builds no model and calls nothing", not made and not (T / "state/translations").exists(), made)

sys.modules["boto3"] = None      # `import boto3` raises ImportError from here on
configure(enabled=True, daily_cap_usd=1, region="us-east-1")
try:
    tr.bedrock_model(tr.settings())
    got = "built"
except tr.Unavailable as e:
    got = str(e)
check("boto3 missing: the model cannot be built, in words", "boto3" in got, got)
w = tr.Watcher()
w.run_once(); put(3, "A third item saved with the library missing"); pause = w.run_once()
check("boto3 missing: the watcher says so and waits, nothing raised, nothing cached", pause >= 60 and not (T / "state/translations").exists(), pause)
del sys.modules["boto3"]

# ---------------------------------------------------------------- 8  the watcher
reset(); configure(enabled=True, daily_cap_usd=1)
old = put(1, "An item nobody has touched since before the switch on")
os.utime(old, (time.time() - 3600, time.time() - 3600))
fake = Fake(lambda u: good(u) if hangul not in u else "\n".join(f"{n}| a Korean line in English" for n, _ in sent_lines(u)))
w = tr.Watcher(make_model=lambda s: fake)
w.run_once()
check("watcher: the first pass translates no old item (that is the backfill's)", not fake.calls)
new = put(2, "A new item saved after the switch on")
test_item = put(3, "A test item that a live check made here", test=True)
korean = put(4, hangul * 20)
sums = {p: p.read_bytes() for p in (old, new, test_item, korean)}
w.run_once()
check("watcher: the saved item gets a cache file", list(cache_of("a2").get("strings", {}).values()) == [f"{KO} A new item saved after the switch on"], cache_of("a2"))
check("watcher: a test item is not sent, a Korean one only for its English", len(fake.calls) == 2 and not cache_of("a3") and not cache_of("a4") and tr.cached("a4", tr.EN), len(fake.calls))
check("watcher: item files byte-identical", all(p.read_bytes() == b for p, b in sums.items()))
w.run_once()
check("watcher: nothing changed, nothing sent", len(fake.calls) == 2)
put(2, "A new item with its title rewritten")
w.run_once()
check("watcher: an edited string is translated again, the old one kept", len(fake.calls) == 3 and len(cache_of("a2")["strings"]) == 2, cache_of("a2"))
w2 = tr.Watcher(make_model=lambda s: fake)
w2.run_once()
check("watcher: after a restart cached text is not sent again", len(fake.calls) == 3, len(fake.calls))
put(5, "Saved while the server was down for a while")
tr.Watcher(make_model=lambda s: fake).run_once()
check("watcher: what was saved while it was down is picked up", len(fake.calls) == 4 and cache_of("a5") != {}, len(fake.calls))

# ---------------------------------------------------------------- 9  the backfill
reset()
git = lambda *a: subprocess.run(["git", "-C", str(T / "store"), "-c", "user.name=t", "-c", "user.email=t@example.com", *a], check=True, capture_output=True)
git("init", "-q")
put(1, "The closed item as it was first written", status="completed")
put(2, "The open item as it was first written")
git("add", "-A"); git("commit", "-qm", "one")
put(1, "The closed item as it reads today", status="completed")
put(2, "The open item as it reads today")
put(3, "A test item that never goes anywhere", test=True)
git("add", "-A"); git("commit", "-qm", "two")
sums = {p: p.read_bytes() for p in (T / "store/a").glob("*.json")}
titles = lambda f: [sent_lines(u)[0][1] for _, u in f.calls]
configure(enabled=True, daily_cap_usd=1)
fake = Fake()
rc = tr.main(["--backfill"], make_model=lambda s: fake)
check("backfill: with no --cap-usd it calls nothing", rc != 0 and not fake.calls, rc)
configure()
rc = tr.main(["--backfill", "--cap-usd", "10"], make_model=lambda s: fake)
check("backfill: with translation off it calls nothing", rc != 0 and not fake.calls, rc)
configure(enabled=True)
rc = tr.main(["--backfill", "--cap-usd", "10"], make_model=lambda s: fake)
check("backfill: open items, then closed, then earlier versions", rc == 0 and titles(fake) == [
    "The open item as it reads today", "The closed item as it reads today", "The open item as it was first written", "The closed item as it was first written"], titles(fake))
check("backfill: item files byte-identical", all(p.read_bytes() == b for p, b in sums.items()))
rc = tr.main(["--backfill", "--cap-usd", "10"], make_model=lambda s: fake)
check("backfill: a second run calls nothing", rc == 0 and len(fake.calls) == 4, len(fake.calls))
reset_cache = __import__("shutil").rmtree(T / "state/translations")
LOG.unlink()
dear = Fake(tokens=(1_000_000, 1_000_000))
rc = tr.main(["--backfill", "--cap-usd", "0.9"], make_model=lambda s: dear)
check("backfill: stops at its cap", rc != 0 and len(dear.calls) == 2, (rc, len(dear.calls)))
rc = tr.main(["--backfill", "--cap-usd", "0.9"], make_model=lambda s: dear)
check("backfill: its cap counts every earlier run", rc != 0 and len(dear.calls) == 2, len(dear.calls))
check("backfill: its spend is not the day's", spend.reason(LOG, spend.DAILY, Decimal("0.01")) == "", spend.reason(LOG, spend.DAILY, Decimal("0.01")))

# ---------------------------------------------------------------- 10  unusual text is cut quickly
def seconds(f, text):
    start = time.perf_counter()
    f(text)
    return time.perf_counter() - start


# the bounds are several times what a slow machine needs; matching that grows with the square of the length takes far longer
for name, f, text in (
    ("a dotted run", tr.prepare, "a." * 10_000),
    ("a run of letters", tr.prepare, "a" * 20_000),
    ("a hyphenated run", tr.prepare, "a-" * 10_000),
    ("a dotted run after an issue number", tr.prepare, "#1" + "a." * 10_000),
    ("a run of opening brackets", tr.prepare, "[" * 20_000),
    ("a run of backticks in a line of text", tr.prepare, "a " + "`" * 1_200),      # a line that opens with them is a fence and is not matched
    ("page link openings that never close", tr.prepare, "[[a" * 6_000),
    ("one page link that never closes", tr.prepare, "[[" + "a " * 9_000),
    ("a field over the length limit, letters", tr.wants, "a" * 100_000),
    ("a field over the length limit, link openings", tr.wants, "](" * 50_000),
    ("a field at the length limit, letters", tr.wants, "a" * 20_000),
    ("a field at the length limit, link openings", tr.wants, "](" * 10_000),
):
    took = seconds(f, text)
    check(f"speed: {name} ({f.__name__}) takes under 5 s", took < 5, f"{took:.1f} s")
long_name = "a." * 300
p = tr.prepare(f"Please open {long_name} before the release.")
check("speed: a very long unbroken run is kept as written, not sent", long_name not in p.request() and long_name in p.restore(good(p.request())), p.request()[:200])

# ---------------------------------------------------------------- 11  a spend log that opens but cannot grow
reset(); configure(enabled=True, daily_cap_usd=1)
one = put(1, "Write the release note for the new board")
for _ in range(100):                      # a log bigger than any other file this writes, so the size limit below stops only the log
    spend.record(LOG, spend.DAILY, Decimal("0.00001"))
was = LOG.read_bytes()
for name, room in (("no room at all", 0), ("room for part of a line", 10)):
    fake = Fake()
    limit = resource.getrlimit(resource.RLIMIT_FSIZE)
    resource.setrlimit(resource.RLIMIT_FSIZE, (len(was) + room, limit[1]))     # as on a full disk: the log opens, a write to it fails
    try:
        whys = [run(translator(fake), "a1", one) for _ in range(3)]
    finally:
        resource.setrlimit(resource.RLIMIT_FSIZE, limit)
    check(f"spend: a log with {name}: no call", not fake.calls and all("cannot be read or written" in w for w in whys), (len(fake.calls), whys))
    check(f"spend: a log with {name} is left as it was", LOG.read_bytes() == was, LOG.read_bytes()[len(was) - 80:])
    LOG.write_bytes(was)
fake = Fake()
why = run(translator(fake), "a1", one)
check("spend: with room again the call is made and logged", len(fake.calls) == 1 and why == "" and len(LOG.read_text(encoding="utf-8").splitlines()) == 101, (why, LOG.read_bytes()[len(was) - 80:]))

# ---------------------------------------------------------------- 12  one item that raises
reset(); configure(enabled=True, daily_cap_usd=1)
fake = Fake()
w = tr.Watcher(make_model=lambda s: fake)
w.run_once()
bad = put(1, "A title with half a character " + chr(0xD800) + " in the middle of it")
later = put(2, "A later item that is perfectly fine to translate")
os.utime(bad, (time.time() - 1, time.time() - 1))
try:
    pause = w.run_once()
    raised = ""
except Exception as e:  # noqa: BLE001
    raised = e.__class__.__name__
check("watcher: an item that raises does not end the pass", raised == "", raised)
check("watcher: ... and a later item is translated", cache_of("a2") != {} and len(fake.calls) == 1, (cache_of("a2"), len(fake.calls)))
check("watcher: ... and the one that raised is still due after a restart", float((T / "state/translations/ko/watch.since").read_text()) <= bad.stat().st_mtime)

# ---------------------------------------------------------------- 13  something raises after the call was paid for
def six_passes(fake):
    """The calls made over six passes of a watcher, every wait between them over."""
    reset(); configure(enabled=True, daily_cap_usd=1)
    w = tr.Watcher(make_model=lambda s: fake)
    w.run_once()
    put(1, "Write the release note for the new board")
    for _ in range(6):
        w.run_once()
        w.retry_at.clear()
    return w


def broken_restore(self, answer):
    raise RuntimeError("boom")


restore = tr.Prepared.restore
for name, answer, patched in (
    ("half a character in the answer", lambda u: good(u) + chr(0xD800), restore),
    ("a line number of 5,000 digits", lambda u: "1" * 5000 + "| text", restore),
    ("any other error in reading the answer", good, broken_restore),
):
    fake = Fake(answer=answer)
    tr.Prepared.restore = patched
    try:
        w = six_passes(fake)
    finally:
        tr.Prepared.restore = restore
    tries = cache_of("a1").get("tries", {})
    check(f"paid: {name}: three calls at most, then left alone", len(fake.calls) == 3 and list(tries.values()) == [3], (len(fake.calls), tries))
    put(1, "Write the release note for the old board")
    fake.answer = good
    w.run_once()
    check(f"paid: {name}: new text is sent again", len(fake.calls) == 4 and len(cache_of("a1")["strings"]) == 1, (len(fake.calls), cache_of("a1")))

# ---------------------------------------------------------------- 14  a backfill meets an item that raises
reset(); configure(enabled=True)
put(11, "A title with half a character " + chr(0xD800) + " in the middle of it")
put(12, "A later item that is perfectly fine to translate")


def backfill_run(fake):
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            rc = tr.main(["--backfill", "--cap-usd", "10"], make_model=lambda s: fake)
    except Exception as e:  # noqa: BLE001
        rc = e.__class__.__name__
    return rc, out.getvalue()


fake = Fake()
rc, out = backfill_run(fake)
check("backfill: an item that raises does not end the run", rc == 0 and cache_of("a12") != {}, (rc, cache_of("a12")))
check("backfill: ... and the end says how many were skipped", "1 items skipped" in out.strip().split("\n")[-1], out)
(T / "state/translations/ko/a12.json").unlink(missing_ok=True)
write = tr._write


def full_disk(path, value):
    raise OSError(28, "No space left on device")


tr._write = full_disk
try:
    rc, out = backfill_run(Fake())
finally:
    tr._write = write
check("backfill: a disk error still ends the run", rc == "OSError", (rc, out))

# ---------------------------------------------------------------- 15  a paid answer that cannot be saved
def full_for(gid):
    """A `_write` that fails for one item's cache file and works for every other."""
    def f(path, value):
        if path.name == f"{gid}.json":
            raise OSError(28, "No space left on device")
        write(path, value)
    return f


for name, answer in (("a good answer", good), ("a rejected answer", lambda u: "no numbers at all")):
    reset(); configure(enabled=True, daily_cap_usd=1)
    fake = Fake(answer=answer)
    w = tr.Watcher(make_model=lambda s: fake)
    w.run_once()
    one = put(1, "Write the release note for the new board")
    os.utime(one, (time.time() - 1, time.time() - 1))
    put(2, "A later item that is perfectly fine to translate")
    tr._write = full_for("a1")
    try:
        for _ in range(6):
            with contextlib.suppress(OSError):          # `loop` catches it and waits
                w.run_once()
            w.retry_at.clear()
    finally:
        tr._write = write
    paid = sum("release note" in u for _, u in fake.calls)
    check(f"paid: {name} that cannot be saved: three calls at most", paid == 3, paid)
    check(f"paid: {name} that cannot be saved: the items after it are then reached", any("later item" in u for _, u in fake.calls), len(fake.calls))
    check(f"paid: {name} that cannot be saved: the item is still due after a restart", float((T / "state/translations/ko/watch.since").read_text()) <= one.stat().st_mtime)

# ---------------------------------------------------------------- 16  an item file that cannot be loaded at all
DEEP = "[" * 200_000 + "]" * 200_000          # json raises RecursionError, which is no ValueError
reset(); configure(enabled=True, daily_cap_usd=1)
fake = Fake()
w = tr.Watcher(make_model=lambda s: fake)
w.run_once()
bad = T / "store/a/1.json"
bad.write_text(DEEP, encoding="utf-8")
os.utime(bad, (time.time() - 1, time.time() - 1))
put(2, "A later item that is perfectly fine to translate")
try:
    w.run_once()
    raised = ""
except Exception as e:  # noqa: BLE001
    raised = e.__class__.__name__
check("watcher: a file nested too deep to load does not end the pass", raised == "" and cache_of("a2") != {}, (raised, cache_of("a2")))
reset(); configure(enabled=True)
(T / "store/a/1.json").write_text(DEEP, encoding="utf-8")
put(2, "A later item that is perfectly fine to translate")
git("add", "-A"); git("commit", "-qm", "a file nested too deep")
rc, out = backfill_run(Fake())
check("backfill: a file nested too deep to load does not end the run", rc == 0 and cache_of("a2") != {}, (rc, cache_of("a2")))

# ---------------------------------------------------------------- 17  two runs at once under one cap
reset(); configure(enabled=True, daily_cap_usd=1)
one = put(1, "Write the release note for the new board")
two = put(2, "A second item that another run is working on")


def slow(user):
    time.sleep(0.5)
    return good(user)


fake = Fake(answer=slow, tokens=(1_000_000, 1_000_000))          # one call spends the whole cap
runs = [threading.Thread(target=run, args=(translator(fake, cap=Decimal("0.5"), kind=spend.BATCH), gid, path)) for gid, path in (("a1", one), ("a2", two))]
for t in runs:
    t.start()
for t in runs:
    t.join()
check("spend: two runs at once make no call past the cap", len(fake.calls) == 1, len(fake.calls))

# ---------------------------------------------------------------- 18  a long page link
link = "[[projects/demo/" + "a long page name " * 20 + "notes]]"
p = tr.prepare(f"Please read {link} before the release.")
check("placeholder: a page link over 200 characters is not sent", "long page name" not in p.request() and link in p.restore(good(p.request())), p.request()[:200])

# ---------------------------------------------------------------- 19  option labels that repeat their letter
from stackshot.web.ui import render_state                      # noqa: E402
reset(); configure(enabled=True, daily_cap_usd=1)
stored = ["A: Ship the release today", "B: Wait for the next review", "C: Drop the whole change"]
lettered = put(1, "Decide when the release goes out", options=[{"label": x, "line": f"This is what choice number {i} does", "recommended": i == 0} for i, x in enumerate(stored)])
run(translator(Fake()), "a1", lettered)
item = item_of(lettered)
shown = [o["label"] for o in render_state.options_of(item)]
have = cache_of("a1")["strings"]
check("options: each label as a screen shows it has its Korean", shown == [x[3:] for x in stored] and [have.get(tr.key(s)) for s in shown] == [f"{KO} {s}" for s in shown], (shown, sorted(have.values())))
check("options: the stored labels, which a pick posts, are untouched", [o["label"] for o in item["metadata"]["options"]] == stored, item["metadata"]["options"])

reset(); configure(enabled=True, daily_cap_usd=1)
brief_labels = ["A: Ship it", "B: Wait", "C: Drop it"]          # each under the 12 letters a field needs
lettered = put(1, "Decide when the release goes out", options=[{"label": x, "line": f"This is what choice number {i} does", "recommended": i == 0} for i, x in enumerate(brief_labels)])
run(translator(Fake()), "a1", lettered)
shown = [o["label"] for o in render_state.options_of(item_of(lettered))]
have = cache_of("a1")["strings"]
check("options: a short lettered label is translated as a screen shows it", shown == ["Ship it", "Wait", "Drop it"] and [have.get(tr.key(s)) for s in shown] == [f"{KO} {s}" for s in shown], (shown, sorted(have.values())))

# ---------------------------------------------------------------- 20  tolerant parsing, and one call a line
r = sent_lines(tr.prepare(TWO).request())
cont = f"{r[0][0]}| {KO} {r[0][1]}\n\uB354 \uB9CE\uC740 \uB2E8\uC5B4\n{r[1][0]}| {KO} {r[1][1]}"
try:
    out = tr.prepare(TWO).restore(cont).split("\n")
except tr.Rejected as e:
    out = [str(e)]
check("tolerant: an unnumbered line after a numbered one is joined onto it with a space", len(out) == 2 and out[0].endswith("\uB354 \uB9CE\uC740 \uB2E8\uC5B4") and out[0].startswith("- " + KO), out)
check("tolerant: a line before the first numbered one is still thrown away", rejected(TWO, lambda r: "Here is the translation:\n" + joined(r)) != "")
check("tolerant: a joined line still has to keep its placeholders", rejected(TWO, lambda r: f"{r[0][0]}| {r[0][1]}\n{MARK.search(r[0][1]).group()} again\n{r[1][0]}| {r[1][1]}") != "")
check("tolerant: a repeated number is still thrown away", rejected(TWO, lambda r: joined(r + r[:1]) + "\nmore") != "")
check("tolerant: a missing line is still thrown away", rejected(TWO, lambda r: r[0][1] and f"{r[0][0]}| {r[0][1]}\nmore words") != "")

THREE = "- the first line has 28 rows\n- the second line says hello there\n- the third line closes the list"


def drops_last(u):
    rows = sent_lines(u)
    return good(u) if len(rows) == 1 else "\n".join(f"{n}| {KO} {t}" for n, t in rows[:-1])


reset(); configure(enabled=True, daily_cap_usd=1)
three = put(1, THREE)
fake = Fake(answer=drops_last)
t = translator(fake)
run(t, "a1", three)
have = cache_of("a1")["strings"].get(tr.key(THREE))
want = "\n".join(f"- {KO} {x[2:]}" for x in THREE.split("\n"))
check("fallback: a multi-line answer with a line missing is asked again one line a call, and joined", have == want, have)
check("fallback: one call for the string and one for each of its lines", len(fake.calls) == 1 + 3 and [len(sent_lines(u)) for _, u in fake.calls[1:]] == [1, 1, 1], [len(sent_lines(u)) for _, u in fake.calls])
rows = [json.loads(x) for x in (T / "state/translate-spend.log").read_text(encoding="utf-8").splitlines()]
price = (100 * Decimal("0.10") + 100 * Decimal("0.50")) / 1_000_000
check("fallback: every extra call is in the translator's calls and usd, and in the spend log", t.calls == 4 and t.usd == 4 * price and len(rows) == 4, (t.calls, t.usd, len(rows)))

reset(); configure(enabled=True, daily_cap_usd=1)
three = put(1, THREE)
fake = Fake(answer=drops_last, tokens=(1_000_000, 1_000_000))
why = run(translator(fake, cap=Decimal("1.5")), "a1", three)
check("fallback: the cap holds between the calls of a fallback: it stops, stores nothing and costs no try", "reached" in why and cache_of("a1").get("strings", {}) == {} and not cache_of("a1").get("tries"), (why, cache_of("a1")))

reset(); configure(enabled=True, daily_cap_usd=1)
three = put(1, THREE)
fake = Fake(answer=lambda u: drops_last(u) if len(sent_lines(u)) > 1 else "1| no mark here at all 5")
run(translator(fake), "a1", three)
check("fallback: a line that fails there fails the string as one try, with no more calls", len(fake.calls) == 2 and cache_of("a1")["tries"].get(tr.key(THREE)) == 1, (len(fake.calls), cache_of("a1")))

reset(); configure(enabled=True, daily_cap_usd=1)
one_line = put(1, "Only the line with `code` in it here")
fake = Fake(answer=lambda u: "1| the mark is gone")
for _ in range(4):
    run(translator(fake), "a1", one_line)
check("fallback: a placeholder failure on a one-line string is as before: one call a try", len(fake.calls) == 3, len(fake.calls))
reset(); configure(enabled=True, daily_cap_usd=1)
three = put(1, THREE.replace("28 rows", "`a.py`"))
fake = Fake(answer=lambda u: "\n".join(f"{n}| {KO} gone" for n, _ in sent_lines(u)))
run(translator(fake), "a1", three)
check("fallback: a placeholder failure on a multi-line string does not start it", len(fake.calls) == 1, len(fake.calls))

# ---------------------------------------------------------------- 21  parked strings
import types
HOUR = 3600.0
CLOCK = [time.time()]
real_time = tr.time
tr.time = types.SimpleNamespace(time=lambda: CLOCK[0], sleep=real_time.sleep, perf_counter=real_time.perf_counter)
try:
    def advance(seconds):
        CLOCK[0] += seconds

    def pass_of(w):
        buf = io.StringIO()
        with contextlib.redirect_stderr(buf):
            w.run_once()
        return buf.getvalue()

    def put_now(n, subject):
        path = put(n, subject)
        os.utime(path, (CLOCK[0], CLOCK[0]))
        return path

    reset(); configure(enabled=True, daily_cap_usd=1)
    ASK = "Shall we publish the note today?"
    bad = Fake(answer=lambda u: "no numbers at all")
    w = tr.Watcher(make_model=lambda s: bad)
    pass_of(w)
    saved = put_now(1, ASK + " and then go home")
    log = ""
    for _ in range(3):
        advance(61)
        log += pass_of(w)
    kk = tr.key(ASK + " and then go home")
    park = cache_of("a1").get("parked", {}).get(kk)
    check("park: after three failed tries the string is parked for an hour", len(bad.calls) == 3 and park is not None and park["rounds"] == 1 and abs(park["retry_at"] - (CLOCK[0] + HOUR)) < 130, (len(bad.calls), park))
    calls = len(bad.calls)
    advance(HOUR - 600)
    pass_of(w); pass_of(w)
    check("park: no call before its time", len(bad.calls) == calls, len(bad.calls))
    advance(700)
    for _ in range(3):
        pass_of(w); advance(61)
    check("park: after an hour, a fresh round of three calls", len(bad.calls) == calls + 3, len(bad.calls))
    park = cache_of("a1")["parked"][kk]
    check("park: the second round parks it for six hours", park["rounds"] == 2 and abs(park["retry_at"] - (CLOCK[0] + 6 * HOUR)) < 400, park)
    # a restart in the middle of a wait keeps the wait
    w = tr.Watcher(make_model=lambda s: bad)
    advance(3 * HOUR); calls = len(bad.calls)
    pass_of(w); pass_of(w)
    check("park: a restarted watcher does not call before the time either", len(bad.calls) == calls, len(bad.calls))
    advance(3 * HOUR + 100)
    for _ in range(3):
        pass_of(w); advance(61)
    check("park: ... and calls when it comes, though the item file is old", len(bad.calls) == calls + 3, len(bad.calls))
    park = cache_of("a1")["parked"][kk]
    check("park: the third round parks it for 24 hours", park["rounds"] == 3 and abs(park["retry_at"] - (CLOCK[0] + 24 * HOUR)) < 400, park)
    # the cap holds when the time comes
    calls = len(bad.calls)
    advance(24 * HOUR + 100)
    spend.record(T / "state/translate-spend.log", spend.DAILY, Decimal("1"))
    msg = pass_of(w)
    check("park: a parked string due while the cap is reached makes no call, and waits", len(bad.calls) == calls and "reached" in msg, (len(bad.calls), msg))
    (T / "state/translate-spend.log").unlink()
    log = ""
    for _ in range(3):
        log += pass_of(w); advance(61)
    check("park: ... and goes on when the cap lets it", len(bad.calls) == calls + 3, len(bad.calls))
    check("park: after the fourth round it gives up, saying so once", log.count("translate: a1: gave up after 4 rounds") == 1 and ASK not in log, log)
    park = cache_of("a1")["parked"][kk]
    check("park: a given-up string has no time left", park["rounds"] == 4 and park["retry_at"] is None, park)
    calls = len(bad.calls)
    seen_log = ""
    for _ in range(4):
        advance(40 * HOUR); seen_log += pass_of(w)
    w3 = tr.Watcher(make_model=lambda s: bad); seen_log += pass_of(w3)
    check("park: after that nothing more is called, nor said", len(bad.calls) == calls and "gave up" not in seen_log, (len(bad.calls), seen_log))

    # stored later: the parking goes
    reset(); configure(enabled=True, daily_cap_usd=1)
    flaky = Fake(answer=lambda u: "no numbers at all")
    w = tr.Watcher(make_model=lambda s: flaky)
    pass_of(w); put_now(1, ASK + " and then go home")
    for _ in range(3):
        advance(61); pass_of(w)
    check("park: (setup) parked", "parked" in cache_of("a1"), cache_of("a1"))
    flaky.answer = good
    advance(HOUR + 100); pass_of(w)
    c = cache_of("a1")
    check("park: a string stored later clears its parking and its tries", c["strings"].get(kk) == f"{KO} {ASK} and then go home" and "parked" not in c and kk not in c["tries"], c)

    # a string stuck before this change: no parking in its file, tries at the limit
    reset(); configure(enabled=True, daily_cap_usd=1)
    put_now(1, ASK + " and then go home")
    (T / "state/translations/ko").mkdir(parents=True)
    (T / "state/translations/ko/a1.json").write_text(json.dumps({"strings": {}, "tries": {kk: 3}}), encoding="utf-8")
    good_model = Fake()
    w = tr.Watcher(make_model=lambda s: good_model)
    (T / "state/translations/ko/watch.since").write_text(str(CLOCK[0] + 5), encoding="utf-8")
    advance(10); pass_of(w)
    check("park: a string already out of tries before is retried by the watcher, though no one touched its item", len(good_model.calls) == 1 and kk in cache_of("a1")["strings"], (len(good_model.calls), cache_of("a1")))

    # cheap when nothing is parked
    reset(); configure(enabled=True, daily_cap_usd=1)
    put_now(1, ASK + " and then go home")
    scans = []
    real_read = tr._read
    tr._read = lambda path: scans.append(path) or real_read(path)
    try:
        w = tr.Watcher(make_model=lambda s: Fake())
        for _ in range(3):
            advance(5); pass_of(w)
        before = len(scans)
        for _ in range(5):
            advance(3); pass_of(w)
    finally:
        tr._read = real_read
    check("park: with nothing parked a pass reads no cache file", len(scans) == before and w.parked == {}, (len(scans), before, w.parked))
finally:
    tr.time = real_time

# ---------------------------------------------------------------- 23  the model's own words never come with the translation (the Korean below is written as escapes)
LSRC = "Check the login flow and tell the owner what you see"
LKO = "\uB85C\uADF8\uC778 \uD750\uB984\uC744 \uD655\uC778\uD558\uACE0 \uB2F4\uB2F9\uC790\uC5D0\uAC8C \uC54C\uB824 \uC8FC\uC138\uC694"
LEAKS = {
    "a note on the register after the title": LKO + ' Wait, "Check the login flow" as an instruction \u2014 polite register: "\uD655\uC778\uD558\uC138\uC694" is polite, fine.',
    "reasoning in the middle": LKO + ' ... Wait: I need to produce translation. Let me translate. "\uD655\uC778" = check',
    "a long English run with no marker word": LKO + " This sentence ends in the polite form so it is fine",
    "a marker word alone": "Hmm " + LKO,
    "a note about the register name": LKO + " (\uD574\uC694\uCCB4)",
}
for name, ans in LEAKS.items():
    check(f"leak: restore rejects {name}", rejected(LSRC, lambda r, a=ans: joined([(r[0][0], a)])) == "the model's own words came with the translation", rejected(LSRC, lambda r, a=ans: joined([(r[0][0], a)])))
QSRC = 'Rename "Open the queue view" to "Queue" in the Google Cloud Console settings and ask Wait Staff Inc'
QKO = '\uC124\uC815\uC5D0\uC11C "Open the queue view" \uB97C "Queue" \uB85C \uBC14\uAFB8\uACE0 Google Cloud Console \uC5D0\uC11C Wait Staff Inc \uC5D0 \uBB38\uC758\uD558\uC138\uC694'
check("leak: quoted English, a name and a product name that the source has are kept and taken", rejected(QSRC, lambda r: joined([(r[0][0], QKO)])) == "")
check("leak: a clean Korean answer is taken", rejected(LSRC, lambda r: joined([(r[0][0], LKO)])) == "")
check("leak: the check reads the source, not a word list: `Wait` the source has is the translation's own", rejected("Wait for the build, then ship", lambda r: joined([(r[0][0], "\uBE4C\uB4DC\uB97C Wait \uD55C \uB4A4 \uB9B4\uB9AC\uC2A4\uD558\uC138\uC694")])) == "")
check("leak: the prompt asks for the translation only", "Answer with the translation only" in tr.SYSTEM)
# a leak, then a clean answer: not stored, one try; then stored
reset()
one = put(1, "", next=LSRC)      # not the title: a title takes no request form
answers = [LEAKS["a note on the register after the title"], LKO]
fake = Fake(answer=lambda u: joined([(n, answers.pop(0)) for n, _ in sent_lines(u)]))
t = translator(fake)
run(t, "a1", one)
check("leak: the first answer, with commentary, is not stored and counts as a try", cache_of("a1")["strings"] == {} and cache_of("a1")["tries"] == {tr.key(LSRC): 1} and t.failed == 1, cache_of("a1"))
run(t, "a1", one)
check("leak: the second answer, clean, is stored", cache_of("a1")["strings"] == {tr.key(LSRC): LKO} and t.stored == 1 and len(fake.calls) == 2, cache_of("a1"))
# a leak every time: three tries, then parked, nothing stored (the English source is what shows)
reset()
one = put(1, LSRC)
fake = Fake(answer=lambda u: joined([(n, LEAKS["reasoning in the middle"]) for n, _ in sent_lines(u)]))
t = translator(fake)
for _ in range(5):
    run(t, "a1", one)
c = cache_of("a1")
check("leak: commentary every time: three tries, then parked, nothing stored", len(fake.calls) == 3 and c["strings"] == {} and tr.key(LSRC) in c.get("parked", {}), (len(fake.calls), c))
# a polluted entry already cached: it counts as missing, is made again on the next pass and shows as the English until then
reset()
one = put(1, LSRC)
d = T / "state/translations/ko"; d.mkdir(parents=True, exist_ok=True)
(d / "a1.json").write_text(json.dumps({"strings": {tr.key(LSRC): LEAKS["a note on the register after the title"]}, "tries": {}}, ensure_ascii=False), encoding="utf-8")
from stackshot.service import client_words as cw    # noqa: E402
WORDS = cw.Words("ko")
check("heal: a page shows the English, not a polluted entry", WORDS("a1", LSRC) == LSRC, WORDS("a1", LSRC))
fake = Fake()
t = translator(fake)
run(t, "a1", one)
check("heal: the polluted entry is asked for again and replaced", len(fake.calls) == 1 and cache_of("a1")["strings"][tr.key(LSRC)].endswith(LSRC) and cw.Words("ko")("a1", LSRC).endswith(LSRC), cache_of("a1"))
run(t, "a1", one)
check("heal: a clean entry is not asked for again", len(fake.calls) == 1, len(fake.calls))
(d / "a1.json").write_text(json.dumps({"strings": {tr.key(LSRC): LKO}, "tries": {}}, ensure_ascii=False), encoding="utf-8")
check("heal: a clean entry is given as it is", cw.Words("ko")("a1", LSRC) == LKO)

# ---------------------------------------------------------------- 24  people's names: kept as written, or the Korean form the names file gives, never a guess
ALEX_KO = chr(0xC54C) + chr(0xB809) + chr(0xC2A4)            # the mapped Korean form of "Alex Example" (any Hangul will do for the test)
GUESS_KO = chr(0xC568) + chr(0xB9AD) + chr(0xC2A4)           # what a model's own guess looks like: not the mapped form
NSRC = "Alex Example said that Sam Sample will review the draft today."
NAMES = T / "names.json"
REQUIRED = re.compile(r"- Alex Example -> (\S+)")


class Namer:
    """A model that reads the instructions it is sent: it writes the spelling the system text requires for Alex Example; with none required it keeps the name as written, or (`guess`) writes a spelling of its own. `deaf` ignores the instructions and always guesses."""
    def __init__(self, guess=False, deaf=False):
        self.guess, self.deaf, self.calls = guess, deaf, []

    def __call__(self, system, user, max_tokens):
        self.calls.append((system, user))
        want = None if self.deaf else REQUIRED.search(system)
        form = want.group(1) if want else (GUESS_KO if self.guess or self.deaf else "Alex Example")
        return tr.Reply("\n".join(f"{n}| {KO} " + text.replace("Alex Example", form) for n, text in sent_lines(user)), 100, 100, "end_turn")


reset(); NAMES.write_text(json.dumps({"Alex Example": ALEX_KO, "Nobody Here": GUESS_KO}), encoding="utf-8")
configure(names_file=str(NAMES))
check("names: the names file is read as {Latin: Korean}", tr.names_map() == {"Alex Example": ALEX_KO, "Nobody Here": GUESS_KO}, tr.names_map())
one = put(1, NSRC)
fake = Namer(guess=True); t = translator(fake); run(t, "a1", one)
stored = cache_of("a1")["strings"].get(tr.key(NSRC), "")
check("names: a mapped person is sent as a required spelling, and only the pairs the text holds", len(fake.calls) == 1 and f"- Alex Example -> {ALEX_KO}" in fake.calls[0][0] and "Nobody Here" not in fake.calls[0][0], fake.calls[:1])
check("names: the mapped Korean form is what is stored, and an unmapped name stays in Latin letters", ALEX_KO in stored and "Alex Example" not in stored and "Sam Sample" in stored, stored)
check("names: the rules say a Latin name is kept as written and never guessed", "stays exactly as written" in tr.SYSTEM and "never guess" in tr.SYSTEM and "Alex Example" not in tr.SYSTEM)
reset()
one = put(1, NSRC)
fake = Namer(deaf=True); t = translator(fake)
for _ in range(2):
    run(t, "a1", one)
c = cache_of("a1")
check("names: an answer without the mapped form is rejected as a failed try, never stored", c["strings"] == {} and c["tries"] == {tr.key(NSRC): 2} and len(fake.calls) == 2, c)
fake = Namer(); t = translator(fake); run(t, "a1", one)
check("names: a later answer with the mapped form is stored", ALEX_KO in cache_of("a1")["strings"].get(tr.key(NSRC), ""), cache_of("a1"))
reset()
one = put(1, "Sam Sample will review the draft today, and then ship it to everybody.")
fake = Namer(guess=True); t = translator(fake); run(t, "a1", one)
check("names: an unmapped name needs no spelling: no required list, the name stays in Latin letters, the answer is kept",
      len(fake.calls) == 1 and "Required Korean spellings" not in fake.calls[0][0] and "Sam Sample" in next(iter(cache_of("a1")["strings"].values()), ""), cache_of("a1"))
# a multi-line field whose answer has the wrong line numbers is asked again one line a call: the required spelling holds for the line that has the name
reset()
two = put(1, "Alex Example opened the first request today.\nSam Sample closed the second request today.")
calls = []


def odd(system, user, mx):
    calls.append(system)
    rows = sent_lines(user)
    if len(rows) > 1:
        return tr.Reply("9| nothing", 1, 1, "end_turn")
    want = REQUIRED.search(system)
    return tr.Reply("\n".join(f"{n}| {KO} " + text.replace("Alex Example", want.group(1) if want else GUESS_KO) for n, text in rows), 1, 1, "end_turn")


t = translator(odd); run(t, "a1", two)
got = next(iter(cache_of("a1")["strings"].values()), "")
check("names: a field asked again one line a call keeps the required spelling for the line that has the name", ALEX_KO in got and "Sam Sample" in got and sum("Required Korean spellings" in s for s in calls) == 2 and len(calls) == 3, (got, calls))
# no setting, a missing file, a broken file: translation goes on with the keep-as-written rule, one line on stderr at most
for what, setup in (("no setting", lambda: configure()), ("a missing file", lambda: configure(names_file=str(T / "absent.json"))),
                    ("a file that is no JSON", lambda: (NAMES.write_text("{nope", encoding="utf-8"), configure(names_file=str(NAMES)))),
                    ("a file that is no object", lambda: (NAMES.write_text("[1]", encoding="utf-8"), configure(names_file=str(NAMES))))):
    reset(); setup(); tr._NAMES_SAID.clear()
    one = put(1, NSRC)
    fake = Namer(); t = translator(fake)
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        run(t, "a1", one); run(t, "a2", put(2, NSRC + " Again."))
    stored = cache_of("a1")["strings"].get(tr.key(NSRC), "")
    check(f"names: {what}: translation goes on and the name stays as written", t.stored == 2 and "Alex Example" in stored and "Required Korean spellings" not in fake.calls[0][0], (t.stored, stored))
    check(f"names: {what}: the trouble is said once at most", err.getvalue().count("names file cannot be used") == (0 if what == "no setting" else 1), err.getvalue())
# one item made again: its stored Korean is dropped and asked for once more, the others stand
reset()
NAMES.write_text(json.dumps({"Alex Example": ALEX_KO}), encoding="utf-8")
configure(enabled=True, daily_cap_usd=1, names_file=str(NAMES))
put(1, "Alex Example opened the first request today."); put(2, "Alex Example closed the second request today.")
for n in (1, 2):
    translator(Namer(deaf=True)).item(f"a{n}", item_of(T / "store/a" / f"{n}.json"))      # stored by hand with the wrong spelling: the cache the live server has
for n, text in ((1, "Alex Example opened the first request today."), (2, "Alex Example closed the second request today.")):
    with tr._cache(f"a{n}") as c:
        c["strings"][tr.key(text)] = f"{KO} {GUESS_KO} {text}"
before2 = (T / "state/translations/ko/a2.json").read_bytes()
fixed = Namer()
with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
    rc = tr.main(["--item", "a1", "--cap-usd", "5"], make_model=lambda s: fixed)
check("regenerate: --item makes one item's Korean again, with the mapped form, and calls once", rc == 0 and len(fixed.calls) == 1 and ALEX_KO in next(iter(cache_of("a1")["strings"].values())), (rc, len(fixed.calls), cache_of("a1")))
check("regenerate: the other item's cache is untouched", (T / "state/translations/ko/a2.json").read_bytes() == before2)
with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
    rc_missing = tr.main(["--item", "a99", "--cap-usd", "5"], make_model=lambda s: fixed)
    try:
        tr.main(["--cap-usd", "5"], make_model=lambda s: fixed); rc_none = 0
    except SystemExit as e:
        rc_none = e.code
check("regenerate: an id the store lacks is refused, and one of --item or --backfill is required", rc_missing == 1 and rc_none == 2 and len(fixed.calls) == 1, (rc_missing, rc_none))
configure()

# ---------------------------------------------------------------- a span the author keeps as written
DRAFT = "Hi team, the board shipped today &amp; it is <b>live</b>.\n\nThanks, see you Monday at tracker#12."
SRC = f"Please send this post to the channel after review:\n{{keep}}{DRAFT}{{/keep}}\nThen close the item once it is posted."
p = tr.prepare_kept(SRC)
sent = p.request()
check("keep: the marked span is not sent, the words around it are", "Hi team" not in sent and "Thanks" not in sent and "{keep}" not in sent and "Please send this post" in sent and "Then close the item" in sent, sent)
out = p.restore(good(sent))
check("keep: the span comes back byte for byte, markers and all, and the rest is translated", "{keep}" + DRAFT + "{/keep}" in out and out.count(KO) == 2, out)
shown = tr.unkeep(out)
check("keep: shown without the markers, in the same text", "{keep}" not in shown and "{/keep}" not in shown and DRAFT in shown and KO in shown, shown)
from stackshot.web.ui import render_text as _rt   # noqa: E402
check("keep: a page draws the item text without the markers, in either language", all("keep}" not in _rt.md_block(x) and "keep}" not in _rt.md_inline(x) for x in (SRC, out)), _rt.md_block(out))
check("keep: a field that is only a kept span is not sent", not tr.wants("{keep}" + "Hello team, here is the post we will send out on Monday morning." + "{/keep}"), "")
check("keep: a second span and a token typed by a person are held too", tr.prepare_kept("Open it. {keep}One two three{/keep} then {keep}four five six{/keep} keptspan_0 and more words here.").restore(good(tr.prepare_kept("Open it. {keep}One two three{/keep} then {keep}four five six{/keep} keptspan_0 and more words here.").request())).count("keep}") == 4, "")
check("keep: an unclosed marker is plain text", "{keep}" in tr.prepare_kept("Words {keep} that never close here at all today.").request() and "{keep}" in tr.unkeep("a {keep} b"), "")

# ---------------------------------------------------------------- 25  sense: a phrase is read in the sense its item gives it (context to the call, never translated back); event names kept; a person's board answer is no board
reset(); configure(enabled=True, daily_cap_usd=1)
SCHOOL = "Confirm the school site for FHE School 2027 before the visa letters go out."
one = put(1, "Plan the FHE School 2027 trip", goal="Get the team to the summer event in Seoul", next=SCHOOL)
fake = Fake(); t = translator(fake); run(t, "a1", one)
call = next(((sy, us) for sy, us in fake.calls if "school site" in us), ("", ""))
check("sense: a string is sent with the item's subject and goal as context in the instructions", "Context of the item" in call[0] and "- subject: Plan the FHE School 2027 trip" in call[0] and "- goal: Get the team to the summer event in Seoul" in call[0], call[0][-600:])
check("sense: the context is read-only: the user turn has the sentence alone, and the rules tell the model not to translate it", "subject:" not in call[1] and "summer event" not in call[1] and "never translate it" in call[0], call)
check("sense: the sentence itself is not repeated in its own context", SCHOOL not in call[0], call[0][-600:])
check("sense: the event name is told to the model as an event name", "event names, kept in the original: FHE School 2027, FHE School" in call[0], call[0][-600:])
check("sense: the event name is protected in the sentence (a placeholder, restored in the stored Korean)", "FHE School" not in call[1] and "FHE School 2027" in cache_of("a1")["strings"].get(tr.key(SCHOOL), ""), (call[1], cache_of("a1")))
check("sense: the context is not stored as a translation", "summer event" not in cache_of("a1")["strings"].get(tr.key("Plan the FHE School 2027 trip"), "") and len(cache_of("a1")["strings"]) == 3, cache_of("a1"))
check("sense: the rules name events and products as kept, and a term is not coined", "rump session" in tr.SYSTEM and "never coin a Korean term" in tr.SYSTEM and "never a board named after them" in tr.SYSTEM)
# a long item: the context stays short
reset(); big = put(1, "Plan the FHE School 2027 trip", goal="g " * 500, next=SCHOOL, reason="Lots of words here " * 200)
fake = Fake(); t = translator(fake); run(t, "a1", big)
check("sense: the context is bounded", all(len(sy) < len(tr.SYSTEM) + 1_200 + 600 for sy, _ in fake.calls), [len(sy) for sy, _ in fake.calls])
# an event name the answer lost is thrown away, as any lost placeholder is
reset(); one = put(1, "Plan the FHE School 2027 trip", next=SCHOOL)
fake = Fake(answer=lambda u: "\n".join(f"{n}| {KO} " + re.sub(f"{tr._OPEN}\\d+{tr._CLOSE}", "", x) for n, x in sent_lines(u))); t = translator(fake); run(t, "a1", one)
check("sense: an answer that drops the event name is rejected, never stored", cache_of("a1")["strings"] == {}, cache_of("a1"))
# an option says what a choice does: the model is told so, or it writes some options as questions
reset(); one = put(1, "Pick the sign-in", ask="Decide: which account signs in", options=[{"label": "Move the sign-in", "line": "Move the sign-in to the board account and drop the old one.", "recommended": True}, {"label": "Keep both", "line": "Keep the old account and add the board account beside it.", "recommended": False}])
fake = Fake(); t = translator(fake); run(t, "a1", one)
told = lambda text: [("is an option of a decision" in sy) for sy, us in fake.calls if text in us]
check("option: each option label and line is sent with the word that it is a statement, never a question",
      all(told(x) and all(told(x)) for x in ("Move the sign-in", "drop the old one", "Keep both", "beside it")), [(us, "option of a decision" in sy) for sy, us in fake.calls])
offered = lambda text: ["a statement or" in sy for sy, us in fake.calls if any(t == text for _, t in sent_lines(us))]
check("option: only an option's line is offered a statement: its label is asked for in one way, as a noun form",
      offered("Move the sign-in") == [False] and offered("Keep both") == [False] and offered("Keep the old account and add the board account beside it.") == [True], [(us, "a statement or" in sy) for sy, us in fake.calls])
check("option: the subject and the ask are not told so", told("Pick the sign-in") == [False] and told("which account signs in") and not any(told("which account signs in")), [(us, "option of a decision" in sy) for sy, us in fake.calls])
# Dana's board answer
DANA = "Dana's board answer on the booth layout is no option, so it stays as it is."
reset(); one = put(1, "Pick the booth layout", reason=DANA)
fake = Fake(); t = translator(fake); run(t, "a1", one)
call = next(((sy, us) for sy, us in fake.calls if "board answer" in us), ("", ""))
check("sense: a person's board answer is told to the model as the person's answer, with the item as context", "\"Dana's board answer\" is Dana's own answer on the item, never a board named Dana" in call[0] and "- subject: Pick the booth layout" in call[0], call[0][-500:])
check("sense: a string with no such phrase carries no such line", all("own answer on the item" not in sy for sy, us in fake.calls if "board answer" not in us), [sy[-120:] for sy, _ in fake.calls])
BOARD_KO, ANSWER_KO, OF_KO = chr(0xBCF4) + chr(0xB4DC), chr(0xB2F5) + chr(0xBCC0), chr(0xC758)
pp = tr.prepare(DANA)
for what, ans, ok in (("a board named after the person", f"Dana{OF_KO} {BOARD_KO} {ANSWER_KO}", False), ("the person's board, spaced", f"Dana {BOARD_KO} {ANSWER_KO}", False), ("the person's answer", f"{BOARD_KO}{OF_KO} Dana{OF_KO} {ANSWER_KO}", True)):
    try:
        pp.restore(f"1| {ans}"); got = True
    except tr.Rejected:
        got = False
    check(f"sense: guard: {what}: {'kept' if ok else 'rejected'}", got == ok, (ans, got))
configure()

# ---------------------------------------------------------------- 26  the names guard: Latin as written (with a particle or 's after it) or the listed Korean form; a different spelling is rejected, and the retry is told which name
QW, PART = "Qwerty", chr(0xC774) + chr(0xAC00)               # an invented name; a Korean subject particle
LISTED_KO, OTHER_KO = chr(0xD018) + chr(0xD2F0), chr(0xCFE0) + chr(0xC6CC) + chr(0xD2F0)     # the names file's form of Qwerty; a transliteration of the model's own
ZED = "Zorbin"
GSRC = f"{QW}'s draft is ready, and {ZED}'s review follows today."
NAMES.write_text(json.dumps({QW: LISTED_KO}), encoding="utf-8")
configure(enabled=True, daily_cap_usd=1, names_file=str(NAMES))


def namer(q, z):
    """A model that writes the two names as `q` and `z` (a callable of the system text, or a string)."""
    def call(system, user, mx):
        f = lambda v: v(system) if callable(v) else v
        return tr.Reply("\n".join(f"{n}| {KO} " + text.replace(f"{QW}'s", f(q)).replace(f"{ZED}'s", f(z)) for n, text in sent_lines(user)), 1, 1, "end_turn")
    return call


def stored_after(model, tries=1):
    reset(); one = put(1, GSRC); t = translator(model)
    for _ in range(tries):
        run(t, "a1", one)
    return t, cache_of("a1")["strings"].get(tr.key(GSRC)), model


t, got, _ = stored_after(namer(QW + PART, ZED + PART))
check("guard: a listed name kept in Latin letters with a Korean particle, and an unlisted one kept as written, are accepted", got is not None and QW + PART in got and ZED + PART in got, got)
t, got, _ = stored_after(namer(LISTED_KO, ZED + "'s"))
check("guard: a listed name in its listed form is accepted, and the English 's after an unlisted name as written", got is not None and LISTED_KO in got, got)
t, got, _ = stored_after(namer(OTHER_KO + PART, ZED))
check("guard: a listed name written in a Korean spelling other than the listed one is rejected", got is None and t.failed == 1, (got, t.failed))
t, got, _ = stored_after(namer(QW, OTHER_KO + PART))
check("guard: an unlisted name transliterated by the model is rejected", got is None and t.failed == 1, (got, t.failed))
# the retry is told which name and which form; a model that follows it is accepted
seen = []


def mends(system):
    seen.append(system)
    return LISTED_KO if "rejected because of how it wrote a name" in system else OTHER_KO


def mends_z(system):
    return ZED + "'s" if "rejected because of how it wrote a name" in system else OTHER_KO + PART


model = namer(mends, mends_z)
t, got, _ = stored_after(model, tries=2)
check("guard: the first answer is rejected, the second, after feedback naming each name and the listed form, is stored",
      got is not None and LISTED_KO in got and ZED in got and len(seen) == 2 and "rejected because of how it wrote a name" not in seen[0] and f"- {QW} -> {LISTED_KO}" in seen[1] and f"- {ZED}" in seen[1], (got, seen[-1][-300:]))
check("guard: a place with a possessive (Seoul's) is no person's name", not tr.prepare("Seoul's office opens today and then it closes again.").sent or tr.prepare("Seoul's office opens today and then it closes again.").wrong_names("Seoul's office opens", "x") == {})
for word in """She Let How Why What Where When Who Here There That All One None Such Now Then Once
        Nothing Something Anything Everything Everyone Everybody Someone Somebody Anyone Anybody Nobody
        Everywhere Somewhere Anywhere Nowhere Elsewhere Whatever Whoever Whichever Whenever Wherever
        Other Another Each Either Neither Both
        Today Tonight Tomorrow Yesterday Morning Afternoon Evening Night Midnight Noon
        Second Minute Moment Hour Day Week Weekend Month Quarter Year Season Spring Summer Autumn Fall Winter Decade Century""".split():
    line = f"{word}'s relay does not keep the connection open."
    check(f"guard: {word}'s is no person's name", tr.prepare(line).wrong_names(line, KO) == {}, tr.prepare(line).wrong_names(line, KO))
for word in ("Today", "She", "Everyone"):
    said = tr.prepare(f"{word}'s board decision is recorded on the item.").system()
    check(f"guard: {word}'s board decision is not told to the model as a person's answer", "own answer on the item" not in said, said[-200:])
configure()

# ---------------------------------------------------------------- the product name sala in Korean script: the model is told the spelling, and the wrong one is not stored
SALA, NOT_SALA = "\uC0B4\uB77C", "\uC0AC\uB97C\uB77C"
APP = "\uC571 \uD655\uC778"                                   # "checking the app", a label
SRC = "Check of Sign out in the sala app"


def sala_stored(source, said):
    reset()
    fake = Fake(lambda user: "1| " + said)
    with contextlib.redirect_stderr(io.StringIO()):
        translator(fake)._source("a1", source, [])
    return cache_of("a1").get("strings", {}).get(tr.key(source)), fake


got, fake = sala_stored(SRC, f"{NOT_SALA} {APP}")
check("sala: the model is told its Korean spelling", SALA in fake.calls[0][0], fake.calls[0][0])
check("sala: a wrong spelling is not stored, and counts as a try", got is None and cache_of("a1").get("tries") == {tr.key(SRC): 1}, (got, cache_of("a1")))
for name, source, said in (("the right spelling", SRC, f"{SALA} {APP}"), ("the Latin name", SRC, f"sala {APP}"),
                           ("the wrong spelling the source quotes", f"Never write {NOT_SALA} for the sala app", f"sala \uC571\uC5D0 {NOT_SALA}\uB294 \uC4F0\uC9C0 \uB9C8\uC138\uC694")):
    got, _ = sala_stored(source, said)
    check(f"sala: {name} is stored", got == said, got)

# ---------------------------------------------------------------- the request to the service
req =tr.converse_request("global.anthropic.claude-haiku-5-5", "sys", "1| text", 500)
check("request: item text goes in the user turn, the instructions in system", req["system"] == [{"text": "sys"}] and req["messages"] == [{"role": "user", "content": [{"text": "1| text"}]}] and req["inferenceConfig"] == {"maxTokens": 500}, req)
reply = tr.reply_of({"output": {"message": {"content": [{"reasoningContent": {}}, {"text": "1| a"}]}}, "usage": {"inputTokens": 7, "outputTokens": 3}, "stopReason": "end_turn"})
check("reply: the text blocks and the token counts", reply == tr.Reply("1| a", 7, 3, "end_turn"), reply)

# ---------------------------------------------------------------- 25  reference link chips: an open decision is held for them, and the watcher picks up the ones nobody changed
reset(); configure(enabled=True, daily_cap_usd=1)
CHIP = "All scheduled jobs by category"
chips = {"links": [{"label": CHIP, "url": "https://example.com/jobs"}]}
opts = [{"label": "Ship", "line": "Ship the change to every reader this week", "recommended": True}]
asked = put(1, "Keep the work of two people apart", options=opts, **chips)
closed = put(2, "An item that was closed before anyone switched this on", status="completed", **chips)
for p in (asked, closed):
    os.utime(p, (time.time() - 3600, time.time() - 3600))
ko = {tr.key(s): f"{KO} {s}" for s in tr.item_strings(item_of(asked)) if s != CHIP}
check("chips: an open decision whose chip label has no Korean is held in English", tr.held("a1", item_of(asked), ko))
check("chips: ... and is read in Korean once it has", not tr.held("a1", item_of(asked), {**ko, tr.key(CHIP): KO}))
named = item_of(put(6, "Plan the FHE School 2027 program", options=opts, links=[{"label": "FHE School 2027", "url": "https://example.com/school"}]))
have = {tr.key(s): f"{KO} {s}" for s in tr.item_strings(named) if s != "FHE School 2027"}
check("chips: a label that is only an event name of the subject is never sent, so it holds nothing back", not tr.held("a6", named, have))
(T / "store/a/6.json").unlink()
fake = Fake()
tr.Watcher(make_model=lambda s: fake).run_once()
check("chips: the watcher translates the label of an open item nobody changed", tr.key(CHIP) in cache_of("a1").get("strings", {}), cache_of("a1"))
check("chips: ... and leaves a closed one to the backfill", not cache_of("a2"), cache_of("a2"))
made = len(fake.calls)
tr.Watcher(make_model=lambda s: fake).run_once()
check("chips: ... and after a restart sends nothing again", len(fake.calls) == made, (made, len(fake.calls)))

# ---------------------------------------------------------------- 27  role: the model is told what a string is in its item, and a title is never stored as a statement
reset()
TITLE_EN = "The photo archive on host-a is indexed and searchable"
DONE_EN = "The mail relay on host-b was moved to the new rack"
LABEL_EN = "No reviewers on this board yet"
LINE_EN = "This takes the hosted chat product out of the plan"
STEP_EN = "Install the new disk in host-a and check that it boots"
STATEMENT = chr(0xC5C6) + chr(0xC2B5) + chr(0xB2C8) + chr(0xB2E4)     # "there is none", a declarative in -nida
TASK = chr(0xCC3E) + chr(0xAE30)                                       # a -gi form
opened = put(1, TITLE_EN, options=[{"label": LABEL_EN, "line": LINE_EN, "recommended": True}], next=STEP_EN)
closed = put(2, DONE_EN, status="completed")


def stated(user):
    """Answers every line with a statement, the label's and the title's included."""
    return "\n".join(f"{n}| {KO} {STATEMENT}" for n, _ in sent_lines(user))


def system_of(fake, text):
    return next((system for system, user in fake.calls if any(t == text for _, t in sent_lines(user))), "")


fake = Fake(answer=stated)
t = translator(fake)
run(t, "a1", opened)
run(t, "a2", closed)
have = cache_of("a1").get("strings", {})
check("role: the title of an open item is asked for as work not yet done", "NOT done yet" in system_of(fake, TITLE_EN), system_of(fake, TITLE_EN)[-600:])
check("role: an option's label is asked for as a choice", "label of a button" in system_of(fake, LABEL_EN), system_of(fake, LABEL_EN)[-600:])
check("role: an option's line is asked for as what will happen", "picks one option" in system_of(fake, LINE_EN))
check("role: a next step is asked for as work still to be taken", "work still to be taken" in system_of(fake, STEP_EN))
check("role: the title of a completed item has no such instruction", system_of(fake, DONE_EN) != "" and "NOT done yet" not in system_of(fake, DONE_EN))
check("role: a statement is not stored for an open title", tr.key(TITLE_EN) not in have, have)
check("role: a label is kept whatever its ending", have.get(tr.key(LABEL_EN)) == f"{KO} {STATEMENT}", have)
check("role: ... and is stored for a line, a step and a completed item's title", tr.key(LINE_EN) in have and tr.key(STEP_EN) in have and tr.key(DONE_EN) in cache_of("a2").get("strings", {}), have)
fake = Fake(answer=lambda u: "\n".join(f"{n}| {KO} {TASK}" for n, _ in sent_lines(u)))
run(translator(fake), "a1", opened)
have = cache_of("a1").get("strings", {})
check("role: the title's next try, worded as a task, is stored", have.get(tr.key(TITLE_EN)) == f"{KO} {TASK}", have)
reset()
two = put(1, TITLE_EN, next=f"{STEP_EN}\n{LINE_EN}")
fake = Fake(answer=lambda u: "\n".join(f"{n}| {KO} {t}" for n, t in sent_lines(u)[:1]))
run(translator(fake), "a1", two)
alone = [system for system, user in fake.calls if [t for _, t in sent_lines(user)] in ([STEP_EN], [LINE_EN])]
check("role: the field asked again one line a call is stored", cache_of("a1").get("strings", {}).get(tr.key(f"{STEP_EN}\n{LINE_EN}")) == f"{KO} {STEP_EN}\n{KO} {LINE_EN}", cache_of("a1"))
check("role: a field asked again one line a call keeps its role", len(alone) == 2 and all("work still to be taken" in s for s in alone), [sent_lines(u) for _, u in fake.calls])
# a correct label may well be a sentence in -nida: thrown away, three tries would show the whole open decision in English
reset()
NOT_YET = chr(0xC544) + chr(0xC9C1) + " " + chr(0xC544) + chr(0xB2D9) + chr(0xB2C8) + chr(0xB2E4)
IS_FINE = chr(0xB124) + ", " + chr(0xAD1C) + chr(0xCC2E) + chr(0xC2B5) + chr(0xB2C8) + chr(0xB2E4)
SPOKEN = {"Not yet": NOT_YET, "Yes, it is fine": IS_FINE}
asked = put(1, "Decide whether the archive is ready", ask="Decide: whether the archive is ready to open", options=[{"label": x, "recommended": not i} for i, x in enumerate(SPOKEN)])
fake = Fake(answer=lambda u: "\n".join(f"{n}| {SPOKEN.get(t, KO + ' ' + TASK + ' ' + t)}" for n, t in sent_lines(u)))
t = translator(fake)
for _ in range(tr.MAX_TRIES):
    run(t, "a1", asked)
have = cache_of("a1").get("strings", {})
check("role: a label that is rightly a sentence in -nida is stored", [have.get(tr.key(x)) for x in SPOKEN] == list(SPOKEN.values()), have)
check("role: ... and its open decision is not held in English", not tr.held("a1", item_of(asked)), have)
# an answered decision's option lines speak of what may have happened by now
reset()
PICKED_EN = "Move the sign-in to the board account and drop the old one."
done_pick = put(1, "Pick the next sign-in step", answers=[{"choice": "Move it", "options": [{"label": "Move it", "line": PICKED_EN}]}], options=[{"label": "Keep it", "line": LINE_EN}])
closed = put(2, DONE_EN, status="completed", options=[{"label": "Leave it", "line": STEP_EN}])
fake = Fake()
t = translator(fake)
run(t, "a1", done_pick)
run(t, "a2", closed)
check("role: an open option's line is asked for as what will happen", "picks one option" in system_of(fake, LINE_EN))
check("role: an answered or closed decision's line is not told that none of it has happened",
      all(system_of(fake, x) != "" and "None of it has happened" not in system_of(fake, x) for x in (PICKED_EN, STEP_EN)), [system_of(fake, x)[-600:] for x in (PICKED_EN, STEP_EN)])
check("role: an answered option's label is still asked for as a choice", "label of a button" in system_of(fake, "Move it"), system_of(fake, "Move it")[-600:])
check("role: the instructions keep who does what and add no cause", "add no cause" in tr.SYSTEM and "takes Y out of Z" in tr.SYSTEM)

# ---------------------------------------------------------------- 30  what the model is given, and what it is not rejected for
reset(); configure(enabled=True, daily_cap_usd=1)
SID = "0a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d"
OPENED = f"{SID}: move one module per change, starting with the reader"


def restored(p, answer):
    """The field put back together, or why it was refused."""
    try:
        return p.restore(answer)
    except tr.Rejected as e:
        return f"rejected: {e}"

p = tr.prepare(OPENED, [SID])
check("session id: a step's opener is not sent in pieces", p.request() == "1| move one module per change, starting with the reader", p.request())
check("session id: ... and comes back as written", restored(p, f"1| {KO}") == f"{SID}: {KO}")
p = tr.prepare(f"Ask {SID} about the reader", [])
check("session id: inside a sentence it is one mark", len(MARK.findall(p.request())) == 1 and restored(p, f"1| {MARK.search(p.request()).group()} {KO}") == f"{SID} {KO}", p.request())


def legend(source, names=()):
    """The lines of the call's instructions that say what a mark stands for."""
    p = tr.prepare(source, list(names))
    marks = MARK.findall(p.request())
    return [x for x in p.system().splitlines() if MARK.match(x)] if marks else []


got = legend("If there is no `+`, stop.")
check("marks: the model is told the code a mark stands for", len(got) == 1 and "`+`" in got[0], got)
got = legend("Robin picked the second plan.", ["Robin"])
check("marks: ... and the name", len(got) == 1 and "Robin" in got[0], got)
got = legend("Read https://example.com/a and tracker#12 before the change")
check("marks: ... and an id as a thing that does not act, a link not at all", len(got) == 1 and "tracker#12" in got[0] and "never the one who acts" in got[0], got)
got = legend("Read https://example.com/a before the change")
check("marks: a link is not told", got == [], got)
got = legend(f"There is no VM before the {SID} pick")
check("marks: an agent is told as one that can act", len(got) == 1 and "AI agent" in got[0], got)

HE_DA = "\uD568\uAED8 \uD655\uC778\uD558\uACE0 \uB2EB\uB294\uB2E4"                  # a Korean sentence in the plain register
PLAIN_KO = f"{HE_DA.split()[0]} daemon {HE_DA}"                                    # its writer's own, with an English word: it is sent
check("register: Korean text with an English word is sent", tr.wants(PLAIN_KO))
check("register: a source already in the plain register may stay so", rejected(PLAIN_KO, lambda r: joined([(1, HE_DA)])) == "", rejected(PLAIN_KO, lambda r: joined([(1, HE_DA)])))
two = f"Move the reader into its own module today\n{PLAIN_KO}"
check("register: ... on its own line only, an English line is still held to the polite register",
      rejected(two, lambda r: joined([(1, HE_DA), (2, HE_DA)])) == "plain register" and rejected(two, lambda r: joined([(1, KO), (2, HE_DA)])) == "")
said = f"Dana wrote {HE_DA}. The team agreed to look at the speed of the build again next week"
check("register: ... and so is an English line that only holds a plain Korean sentence", rejected(said, lambda r: joined([(1, HE_DA)])) == "plain register")
for noun in ("\uC720\uC9C0", "\uAC10\uC9C0", "\uBC30\uC9C0"):          # keeping, detection, badge
    check(f"register: a label ending in the noun {noun} is taken", not tr._plain(f"{KO} {noun}"))

SHORT = "Make the second account and drop the old permission later, once the machine has held."
thinking = 2_000          # output tokens a model spends before its answer


class Thinks(Fake):
    def __call__(self, system, user, max_tokens):
        self.stop = "max_tokens" if max_tokens <= thinking else "end_turn"
        return super().__call__(system, user, max_tokens)


step = put(1, "Lock the machine down", next=SHORT)
fake = Thinks()
run(translator(fake), "a1", step)
check("budget: a short step is not cut off by the model's thinking", cache_of("a1")["strings"].get(tr.key(SHORT)) == f"{KO} {SHORT}" and not cache_of("a1")["tries"], cache_of("a1"))

# ---------------------------------------------------------------- 28  a remake keeps the stored Korean until an accepted one replaces it
OLD_ONE, NEW_ONE = "Alex opened the first request today.", None
def korean(x): return "".join(chr(int(c, 16)) for c in x.split())
for label, fake_, cap_ in (("a cap stop", Fake(), "0.000001"), ("a rejected answer", Fake(answer=lambda u: "no lines"), "5")):
    reset(); configure(enabled=True, daily_cap_usd=1)
    one = put(1, OLD_ONE)
    run(translator(Fake()), "a1", one)
    before = dict(cache_of("a1")["strings"])
    if label == "a cap stop":
        run(translator(Fake(tokens=(1000000, 1000000)), cap=Decimal("100"), kind=spend.BATCH), "a2", put(2, "Alex closed the second request today."))
        cap_ = "0.01"
    with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
        tr.main(["--item", "a1", "--cap-usd", cap_], make_model=lambda s, m=fake_: m)
    check(f"remake: {label} is what happened", bool(fake_.calls) == (label == "a rejected answer"), len(fake_.calls))
    check(f"remake: {label} leaves the stored Korean", bool(before) and cache_of("a1")["strings"] == before, (before, cache_of("a1")))
    later = Fake(answer=lambda u: good(u).replace(KO, KO + KO))
    run(translator(later), "a1", one)
    check(f"remake: after {label} the string is still due and the accepted answer replaces it", len(later.calls) == 1 and cache_of("a1")["strings"] != before and "redo" not in cache_of("a1"), (len(later.calls), cache_of("a1")))
    again = Fake(); run(translator(again), "a1", one)
    check(f"remake: after {label}, once replaced it is not sent again", not again.calls, len(again.calls))
configure()


def refusal(src, out, role=""):
    p = tr.prepare(src); p.role, p.polite = role, True
    try:
        p.restore("1| " + out)
    except tr.Rejected as e:
        return str(e)
    return ""


# ---------------------------------------------------------------- 29  a title stays a title, a product name stays, a particle fits a word ending in "rd"
for ending in ("BCF4 C138 C694", "D558 C2ED C2DC C624", "D574 BD10 C694"):
    check(f"title: a request ending {ending} is rejected", refusal("Try the notes tool as a second reader", KO + " " + korean(ending), "title"), ending)
check("title: a noun form is taken", not refusal("Try the notes tool as a second reader", KO + " " + korean("BCF4 AE30"), "title"), "")
check("title: a request in a step is taken", not refusal("Try the notes tool as a second reader", KO + " " + korean("BCF4 C138 C694"), "step"), "")
for name in ("gbrain", "stackshot", "salamander"):
    check(f"product: an answer that loses {name} is rejected", refusal(f"Try {name} as a second reader", KO + " " + korean("BCF4 AE30")), name)
    check(f"product: an answer that keeps {name} is taken", not refusal(f"Try {name} as a second reader", KO + f" {name} " + korean("BCF4 AE30")), name)
for wrong, right in (("C774", "AC00"), ("C740", "B294"), ("C744", "B97C"), ("ACFC", "C640"), ("C73C B85C", "B85C")):
    p = tr.prepare("The card is on the board for the whole team.")
    got = p.restore("1| " + KO + " card" + korean(wrong) + " " + KO)
    check(f"rd: the particle {wrong} after card becomes {right}", got == KO + " card" + korean(right) + " " + KO, got)
p = tr.prepare("It is a card for the whole team to read.")
COPULA = KO + " card" + korean("C774 C5D0 C694")
check("rd: a copula is left as it is", p.restore("1| " + COPULA) == COPULA, p.restore("1| " + COPULA))

# ---------------------------------------------------------------- 31  a finished answer is not thrown away, and what a string is in its item reaches the model
def first_mark(p):
    return MARK.search(p.request()).group()


p = tr.prepare("The idea about omit_facts stays open for now")
got = restored(p, f"1| omit_facts {KO}")
check("written out: a mark the model wrote as its own words is put back", got == f"omit_facts {KO}", got)
p = tr.prepare("Robin moves his branch to the new base", ["Robin"])
got = restored(p, f"1| {first_mark(p)} {KO} {first_mark(p)} {KO}")
check("repeat: a name said again where the English has a pronoun is taken", got == f"Robin {KO} Robin {KO}", got)
p = tr.prepare("Robin moves the branch to the new base", ["Robin"])
got = restored(p, f"1| {first_mark(p)} {KO} {first_mark(p)} {KO}")
check("repeat: ... and without a pronoun is still refused", got.startswith("rejected"), got)
UPSTREAM = "Upstream's census closed the report, and upstream made no decision"
check("possessed: a capitalized common word is not taken for a person", not refusal(UPSTREAM, KO), refusal(UPSTREAM, KO))
p = tr.prepare("The dashboard stays in use for the whole team")
got = restored(p, "1| dashboard\uC774(\uAC00) " + KO)
check("rd: a particle written both ways after such a word is not doubled", got == "dashboard\uAC00 " + KO, got)
ASK = KO + " \uBCF4\uC138\uC694"
for role in ("closed-title", "goal", "status"):
    check(f"unasked: a request is refused for a {role}", refusal("Try the notes tool as a second reader", ASK, role), role)

reset()
AIM_EN = "Robin has tried the notes tool and knows what is missing"
WAIT_EN = "Full checks running before the release"
TAG_EN = "Review running before the merge"
NAMED_EN = "Try the notes tool as a second reader"
LABEL_EN, LINE_EN = "Robin holds the robot", "The robot stays in the box until spring"
told = put(1, NAMED_EN, status="completed", goal=AIM_EN, wait_reason=WAIT_EN, steps=[{"text": "Write the notes down", "status": "done", "tag": {"text": TAG_EN}}])
asked = put(2, "Decide what happens to the robot", options=[{"label": LABEL_EN, "line": LINE_EN}])
fake = Fake()
t = translator(fake)
run(t, "a1", told)
run(t, "a2", asked)
for source, words in ((NAMED_EN, "names a piece of work"), (AIM_EN, "the state aimed at"), (WAIT_EN, "status line"), (TAG_EN, "status line")):
    check(f"role: {source!r} is told as: {words}", words in system_of(fake, source), system_of(fake, source)[-900:])
check("pair: a label is told what picking it does", f"what picking this choice does: {LINE_EN}" in system_of(fake, LABEL_EN), system_of(fake, LABEL_EN)[-900:])
check("pair: ... and a line the choice it explains", f"the choice this line explains: {LABEL_EN}" in system_of(fake, LINE_EN), system_of(fake, LINE_EN)[-900:])
check("form: the numbered form is asked for after everything else", "`1| ...`" in system_of(fake, AIM_EN).splitlines()[-1], system_of(fake, AIM_EN)[-300:])

# ---------------------------------------------------------------- 32  a prohibition and a question keep their -seyo, protected text comes back exactly, a name is repeated only for a person's pronoun
DONT, DO = KO + " \uBCD1\uD569\uD558\uC9C0 \uB9C8\uC138\uC694", KO + " \uBCD1\uD569\uD558\uC138\uC694"      # "do not merge" / "merge"
BACK = KO + " \uC5B8\uC81C \uB3CC\uC544\uC624\uC138\uC694"                                                 # "when do you come back", no mark at its end
for role in ("title", "closed-title", "goal", "status"):
    for source in ("Do not merge before the pick", "Never merge before the pick", "WARNING: don't merge before the pick"):
        check(f"prohibition: {source!r} is taken for a {role}", not refusal(source, DONT, role), refusal(source, DONT, role))
    check(f"prohibition: ... a statement turned into one is refused for a {role}", refusal("The merge waits for the pick", DONT, role), role)
    check(f"prohibition: ... and one turned into a command is refused for a {role}", refusal("Do not merge before the pick", DO, role), role)
    check(f"question: a polite question is taken for a {role}", not refusal("When do you come back?", BACK + "?", role), refusal("When do you come back?", BACK + "?", role))
    check(f"question: ... a command for a question is refused for a {role}", refusal("When do you come back?", BACK + ".", role), role)
    check(f"question: ... and a question for a statement is refused for a {role}", refusal("The team comes back next week", BACK + "?", role), role)
told = tr.prepare("Do not merge before the pick"); told.role = "status"
check("prohibition: the instructions ask for the form the check takes", "-\uC9C0 \uB9C8\uC138\uC694" in told.system(), told.system()[-700:])
told = tr.prepare("Checks running before the release"); told.role = "status"
check("prohibition: ... and only for a line that forbids", "-\uC9C0 \uB9C8\uC138\uC694" not in told.system(), told.system()[-700:])

for what, span in (("a doubled particle", "`\uC740(\uC740)`"), ("a particle after a word in rd", "`card\uC774`")):
    p = tr.prepare(f"The label {span} stays as written for the whole team")
    got = restored(p, f"1| {first_mark(p)} {KO}")
    check(f"protected: {what} inside a code span comes back exactly", got == f"{span} {KO}", got)
p = tr.prepare("The label `card` stays as written for the whole team")
got = restored(p, f"1| {first_mark(p)}\uC774(\uAC00) {KO}")
check("protected: ... and the particle after the span is still put right", got == f"`card`\uC774(\uAC00) {KO}", got)
p = tr.prepare("The label `x` stays as written for the whole team")
got = restored(p, f"1| {first_mark(p)}\uC740(\uC740) {KO}")
check("protected: ... as is a doubled one", got == f"`x`\uC740 {KO}", got)

for source, times, ok in (("Robin moves his branch to the new base", 2, True), ("Robin moves his branch to the new base", 3, False), ("Robin says he moves his branch", 3, True), ("Robin moves the branch and checks it", 2, False)):
    p = tr.prepare(source, ["Robin"])
    got = restored(p, "1| " + f"{first_mark(p)} {KO} " * times)
    check(f"repeat: {source!r} with the name {times} times is {'taken' if ok else 'refused'}", got.startswith("rejected") != ok, got)
p = tr.prepare("Robin asks Dana to move his branch", ["Robin", "Dana"])
a, b = MARK.findall(p.request())
got = restored(p, f"1| {a} {KO} {b} {KO} {a} {b}")
check("repeat: one pronoun is not spent on two names", got.startswith("rejected"), got)

for source in ("Never deployed to production", "Never tested on Windows", "Don't know yet which branch ships", "Never-used flags are removed from the config", "Never fails on the new host", "Never fully tested on Windows",
               "Never seen on the new host", "Never run on Windows", "Never read by the release job", "Never set in production", "Never put on the board", "Never begun before the pick", "Don't run yet on the new host",
               "Never thrown by the parser", "Never heard of on the new host", "Never spent on tooling", "Never won a release", "Never proven on Windows", "Never once shipped", "Never quite finished", "Never ever run",
               "Never run this week", "Never run all week.", "Never again", "Never again on Fridays"):
    check(f"prohibition: {source!r} only describes: the form is refused", refusal(source, DONT, "status"), source)
    told = tr.prepare(source); told.role = "status"
    check(f"prohibition: ... and {source!r} is not told to forbid", "-\uC9C0 \uB9C8\uC138\uC694" not in told.system(), told.system()[-700:])
for source in ("Never embed the key in the page", "Never pass the token on the command line", "Note: never merge early", "Rebase the branch first. Do not force-push"):
    check(f"prohibition: {source!r} is taken", not refusal(source, DONT, "status"), refusal(source, DONT, "status"))
for source in ("Do not run the migration on production", "Do not read the secrets file", "Do not set the flag by hand", "Don't run the job twice", "Please do not run it", "WARNING: do not run this",
               "Do not focus the window", "Do not merge yet", "Do not yet merge", "Never run the migration on production", "Never read the secrets file", "Never set this by hand", "Never put it on the board",
               "Never again push to main", "Never again, on any host, push to main", "Never again run this week", "Never run this week's migration", "Never run all weekly jobs",
               "Do not merge yet on Friday", "Do not deploy yet on the production host", "Don't delete yet in production", "Do not ship yet under the old name", "Do not push yet at this time",
               "Don't merge yet for the release", "Do not restart yet with users online", "Don't send yet in Slack"):
    for role in ("goal", "status", "closed-title"):
        check(f"prohibition: {source!r} is taken for a {role}", not refusal(source, DONT, role), refusal(source, DONT, role))
    told = tr.prepare(source); told.role = "status"
    check(f"prohibition: ... and {source!r} is told to forbid", "-\uC9C0 \uB9C8\uC138\uC694" in told.system(), told.system()[-700:])
for source in ("Don't need a new host", "Do not know which branch ships", "Don't yet understand the failure", "Don't run yet on the new host", "Never again shipped"):
    check(f"prohibition: {source!r} only describes: the form is refused", refusal(source, DONT, "status"), source)
for source in ("Do not force-push. Rebase the branch first", "Never merge early: the release is waiting for the pick"):
    check(f"prohibition: {source!r} forbids before its last sentence: an answer ending in a prohibition is refused", refusal(source, DONT, "status"), source)
unspaced = KO + " \uBCD1\uD569\uD558\uC9C0 \uB9D0\uC544\uC8FC\uC2ED\uC2DC\uC624"
check("prohibition: the unspaced formal ending is taken", not refusal("Do not merge before the pick", unspaced, "status"), refusal("Do not merge before the pick", unspaced, "status"))

for link in ("[[ops/card]]", "[[ops/board]]"):
    p = tr.prepare(f"The page {link} is the source of the whole list")
    got = restored(p, f"1| {first_mark(p)}\uC774 {KO}")
    check(f"rd: the particle after the page link {link} is put right", got == f"{link}\uAC00 {KO}", got)

p = tr.prepare("Robin moves the branch by themself", ["Robin"])
got = restored(p, f"1| {first_mark(p)} {KO} {first_mark(p)} {KO}")
check("repeat: themself can stand for a person", not got.startswith("rejected"), got)
for source, ok in (("Robin and Dana move their branch", True), ("Robin and Dana move his branch", False), ("Robin asks Dana to move their branch", False)):
    p = tr.prepare(source, ["Robin", "Dana"])
    a, b = MARK.findall(p.request())
    got = restored(p, f"1| {a} {KO} {b} {KO} {a} {b}")
    check(f"repeat: {source!r} with both names again is {'taken' if ok else 'refused'}", got.startswith("rejected") != ok, got)

for context in ("Mail robin@example.com today", "See /srv/robin/notes", "Open https://example.com/robin/page"):
    p = tr.prepare("Robin's report is ready for the team"); p.context = context
    got = restored(p, f"1| \uB85C\uBE48 {KO}")      # the name in Hangul
    check(f"possessed: {context!r} does not make the name a common word", got.startswith("rejected"), got)

reset()
put(1, "Keep the numbers in view")
got = legend("Compare s3, q3 and p95 with a1 before #12 and PR 7")
thing = [x for x in got if "the id of a work item" in x]
check("marks: only an id of the board is told as a work item", sorted(w for w in ("s3", "q3", "p95", "a1", "#12", "PR 7") if any(f"for {w}," in x for x in thing)) == ["#12", "PR 7", "a1"], got)

for role in ("status", "goal"):
    for ending in ("\uC790\uB9AC\uC5D0 \uC548 \uACC4\uC138\uC694", "\uB2F4\uB2F9\uC790\uAC00 \uC544\uB2C8\uC138\uC694"):
        out = KO + " " + ending
        check(f"unasked: an honorific statement is taken for a {role}", not refusal("The owner is away from the desk", out, role), refusal("The owner is away from the desk", out, role))

# ---------------------------------------------------------------- 33  an option's Korean keeps its session names: each stands with its particle, or it is asked once more, and then the English stays
M, K, B2 = "acme-dev-mira", "acme-dev-kestrel-2", "acme-dev-pencil"
W = "\uC791\uC5C5"                          # a Korean noun
NEUN, EUN, GA, I = "\uB294", "\uC740", "\uAC00", "\uC774"
DO = " " + W + " \uC9C4\uD589\uD569\uB2C8\uB2E4"


def marks_of(user):
    return MARK.findall(sent_lines(user)[0][1])


def answering(*made):
    """A fake model that answers call n with the n-th of `made` (the last one again after it), given the line's first mark."""
    fake = Fake()

    def answer(user, fake=fake):
        marks = marks_of(user)
        return "1| " + made[min(len(fake.calls), len(made)) - 1](marks[0] if marks else "")
    fake.answer = answer
    return fake


def said(before, after):
    """An answer for `answering`: the line's mark between the words `before` and `after`."""
    return lambda mark: before + mark + after


def asked(line, fake, names=(M, K)):
    """(what is stored for the option line, the calls made, what was logged)"""
    reset()
    t, log = translator(fake), io.StringIO()
    with contextlib.redirect_stderr(log):
        t._source("a32", line, list(names), option=True, role="line")
    return cache_of("a32").get("strings", {}).get(tr.key(line)), len(fake.calls), log.getvalue()


BARE, DANGLING = "bare", "dangling"          # the name glued before the next noun; the sentence ending on the name
CASES = (
    ("a release it waits for", f"{M} installs it once the two follow-up fixes are released", BARE),
    ("left uninstalled", f"{M} leaves it uninstalled and scheduled jobs keep running as today", BARE),
    ("left unconnected", f"{K} leaves the chat app unconnected and acme7 is tried on the web only", BARE),
    ("a key approved", f"{M} approves the screen server's key on acme-host and finishes checking the screens", DANGLING),
    ("a key left waiting", f"{M} leaves the key waiting and the screen server stays unused", BARE),
    ("tested, then removed", f"{M} tests the new block on phone and tablet, then removes the buttons once Dana's answers show it working", BARE),
    ("buttons left on", f"{M} leaves the buttons on; the relay's server keeps sending those answers", DANGLING),
)
for name, line, shape in CASES:
    kept = "".join(f" {x}" for x in ("acme7", "Dana") if x in line)       # what every answer must hold, whatever else it gets wrong
    bad = said(W + kept + DO + " ", "") if shape is DANGLING else said("", " " + W + kept + DO)
    got, calls, log = asked(line, answering(bad))
    check(f"option names, {name}: two bad answers leave the English, after one more call", got == line and calls == 2 and "stays in English" in log and W not in log, (got, calls, log))
    got, calls, log = asked(line, answering(bad, said("", GA + kept + DO)))
    check(f"option names, {name}: a good second answer is stored", got is not None and line.split()[0] + GA in got and calls == 2 and "stays in English" not in log, (got, calls, log))
line = "Dana adds it in Acme's chat app, signs in as acme7 and types only the test requests"
got, calls, _ = asked(line, answering(lambda _: "Dana" + NEUN + " Acme acme7" + DO), names=())
check("option names: a line with no session name is stored at once", got == "Dana" + NEUN + " Acme acme7" + DO and calls == 1, (got, calls))

for name, written, fitted in ((M, EUN, NEUN), (K, EUN, NEUN), (M, I, GA), (B2, NEUN, EUN), (M, "\uC774(\uAC00)", GA)):
    got, calls, _ = asked(f"{name} stops the job", answering(said("", written + DO)), names=(name,))
    check(f"option names: the particle after {name} takes the form its sound asks for ({written!r})", got == name + fitted + DO and calls == 1, (got, calls))

# how a name's end is said decides the particle: a name ending in a stop after a consonant, or in a silent e, and one ending in a short vowel and a stop
for name, written, fitted in (("acme-lab-night-shift", I, GA), ("acme-web-help-desk", EUN, NEUN), ("acme-ops-jump", I, GA), ("acme-data-pipeline", GA, I), ("acme-admin-console", NEUN, EUN),
                              ("acme-chat-bot", NEUN, EUN), ("acme-mobile-app", GA, I), ("acme-test-deck", NEUN, EUN), ("acme-night-watch", I, GA), ("acme-all-logs", EUN, NEUN),
                              ("acme-code-check", I, GA), ("acme-starter-kit", EUN, NEUN)):
    for place, line, before in (("first", f"{name} stops the job", ""), ("mid-line", f"The job is written by {name}, not by Dana", W + " Dana ")):
        got, calls, _ = asked(line, answering(said(before, written + DO)), names=(name,))
        check(f"option names: the particle after {name}, {place}, fits how the name ends", got is not None and name + fitted + " " in got and calls == 1, (got, calls))

SRC = f"{M} closes acme/widgets#12 and opens 2 smaller items for {K}"
FINE = f"{M}{NEUN} acme/widgets#12{I} 2 {W}, {K}{GA} {W}"
check("option check: a faithful line passes", tr.option_fault(SRC, FINE) == "", tr.option_fault(SRC, FINE))
for name, out in (("empty", "  "), ("cut off", FINE + ","), ("a name twice", FINE + f" {M}{GA} {W}"), ("a name lost", FINE.replace(K + GA, "")),
                  ("an id lost", FINE.replace("acme/widgets#12", "")), ("a number twice", FINE + " 2 " + W), ("a name bare", FINE.replace(M + NEUN, M))):
    check(f"option check: {name} is caught", tr.option_fault(SRC, out) != "", out)
check("option check: a list of names, with the particle after the last", tr.option_fault(f"{M}, {K} split it", f"{M}, {K}{GA} {W}") == "")
check("option check: a joining phrase is no session name", tr.option_fault("Run the end-to-end test", "end " + W) == "")

first = answering(said("", " " + W + DO))
reset()
with contextlib.redirect_stderr(io.StringIO()):
    stopped = ""
    try:
        translator(first, cap=Decimal("0.00001"))._source("a32", f"{M} stops the job", [M], option=True)
    except tr.Stop as e:
        stopped = str(e)
check("option retry: the second call is under the daily cap", len(first.calls) == 1 and stopped != "" and "a32" not in str(cache_of("a32")), (len(first.calls), stopped))

# ---------------------------------------------------------------- 34  an open decision on the owner's move gets its Korean when other work has spent the day's cap
LOG = T / "state" / spend.LOG_NAME
ASKED = {"needs": ["decision"], "ask": "Decide: whether to ship the sample schema today · Recommend: Approve · Stakes: the demo waits · By: no date",
         "options": [{"label": "Approve", "line": "Ship the sample schema now", "recommended": True}, {"label": "Decline", "line": "Wait another week for it", "recommended": False}]}
spent_today = lambda: spend.spent(LOG, spend.DAILY)
reset(); configure(enabled=True, daily_cap_usd=1)
fake = Fake(tokens=(100_000, 0))                      # one call costs $0.01
w = tr.Watcher(make_model=lambda s: fake)
with contextlib.redirect_stderr(io.StringIO()):
    w.run_once()                                     # sets the mark: what is written after it is the watcher's
    spend.record(LOG, spend.DAILY, Decimal("0.75"))
    for n in range(1, 31):
        put(n, f"Please check the ordinary export number {n} today")
    w.run_once()
check("cap: ordinary text stops at the cap but for the part kept for open decisions", spent_today() == Decimal("0.80"), spent_today())
asked = put(40, "Choose whether to ship the sample schema", **ASKED)
with contextlib.redirect_stderr(io.StringIO()):
    w.run_once()
check("cap: a decision on the owner's move then gets its Korean", not tr.held("a40", item_of(asked)) and not tr.missing_shown("a40", item_of(asked)), (tr.missing_shown("a40", item_of(asked)), spent_today()))
check("cap: ... within the daily cap", Decimal("0.80") < spent_today() <= Decimal("1"), spent_today())

reset(); configure(enabled=True, daily_cap_usd=1)
fake = Fake(tokens=(100_000, 0))
with contextlib.redirect_stderr(io.StringIO()):
    tr.Watcher(make_model=lambda s: fake).run_once()
    old = put(41, "Choose whether to keep the sample schema", **ASKED)
    os.utime(old, (time.time() - 90_000, time.time() - 90_000))
    spend.record(LOG, spend.DAILY, Decimal("0.80"))
    tr.Watcher(make_model=lambda s: fake).run_once()
check("cap: an open decision older than the watcher's mark is translated after a start", not tr.missing_shown("a41", item_of(old)), spent_today())

reset(); configure(enabled=True, daily_cap_usd=1)
fake = Fake(tokens=(100_000, 0))
w = tr.Watcher(make_model=lambda s: fake)
with contextlib.redirect_stderr(io.StringIO()):
    w.run_once()
    spend.record(LOG, spend.DAILY, Decimal("1"))
    full = put(42, "Choose whether to drop the sample schema", **ASKED)
    w.run_once()
check("cap: with the whole cap spent nothing is sent for a decision either", not fake.calls and tr.held("a42", item_of(full)), len(fake.calls))

# ---------------------------------------------------------------- 36  fewer answers are thrown away: room to think, a retry told what was wrong, two answers that change nothing in what is stored


class ThinksLong(Fake):
    def __call__(self, system, user, max_tokens):
        self.stop = "max_tokens" if max_tokens <= 6_000 else "end_turn"
        return super().__call__(system, user, max_tokens)


reset()
fake = ThinksLong()
translator(fake)._source("a36", SHORT, [])
check("budget: a short string whose thinking runs long is stored on the first call", cache_of("a36")["strings"].get(tr.key(SHORT)) == f"{KO} {SHORT}" and len(fake.calls) == 1, cache_of("a36"))

check("repeat: a line written twice the same is taken once", tr.prepare(TWO).restore(joined(sent_lines(tr.prepare(TWO).request()) * 2)) == tr.prepare(TWO).restore(joined(sent_lines(tr.prepare(TWO).request()))))
check("repeat: a line written twice two ways is rejected", rejected(TWO, lambda r: joined(r + [(r[0][0], r[0][1] + " " + KO)])) == "a line is repeated")

SAME = "Run `make check` once, then run `make check` again."
ONE_MARK, TWO_MARK, NINE = (chr(0x27E6) + n + chr(0x27E7) for n in ("1", "2", "9"))
whole = tr.prepare(SAME).restore(joined(sent_lines(tr.prepare(SAME).request())))
check("same words: one of two marks written twice for the same words stores the same text", tr.prepare(SAME).restore(joined([(n, t.replace(TWO_MARK, ONE_MARK)) for n, t in sent_lines(tr.prepare(SAME).request())])) == whole, whole)
for name, answer in (("once", lambda t: t.replace(TWO_MARK, "")), ("three times", lambda t: t + " " + ONE_MARK), ("beside a mark that was not sent", lambda t: t.replace(TWO_MARK, NINE))):
    why = rejected(SAME, lambda r, answer=answer: joined([(1, answer(r[0][1]))]))
    check(f"same words: written {name} is rejected", why == "a placeholder is missing, repeated or made up", why)

TOLD = "Your previous answer for this message was rejected"
FIELD = "- the first job reads 28 rows of `a.py`\n- the second job waits 3 days"
for why, spoil, told in (
    ("plain register", lambda u: good(u).replace("days", "days " + KO + " \uD588\uB2E4"), ("plain verb form",)),
    ("a placeholder is missing, repeated or made up", lambda u: MARK.sub("", good(u)), (f"line 1: {ONE_MARK}", "line 2: none")),
    ("a digit is lost", lambda u: good(u).replace("28", "2"), ("line 1: 28", "line 2: 3")),
):
    reset()
    fake = Fake(answer=lambda u, spoil=spoil: spoil(u))
    t = translator(fake)
    with contextlib.redirect_stderr(io.StringIO()) as log:
        t._source("a36", FIELD, [])
        fake.answer = good
        t._source("a36", FIELD, [])
    first_, second = fake.calls[0][0], fake.calls[-1][0]
    said_ = second[second.find(TOLD):]
    check(f"retry: {why} is what the first answer did", why in log.getvalue(), log.getvalue())
    check(f"retry: after {why} the next call says so and the first call does not", TOLD not in first_ and TOLD in second and all(x in said_ for x in told), said_[:600])
    with tr._cache("a36") as c:
        c["redo"].append(tr.key(FIELD))
    t._source("a36", FIELD, [])
    check(f"retry: after {why}, a stored answer ends the reminder", TOLD not in fake.calls[-1][0] and len(fake.calls) == 3, len(fake.calls))

X, Y, Z = "The relay keeps its own log of every send.", "The old box stays on until Friday.", "A new line about the backup disk."
AGAIN = KO + KO


def stored_as(t, gid, source, mark, role=""):
    """Translate `source` with `mark` before every line that is sent; (the stored field, the bodies sent)."""
    t.model.answer = lambda u: "\n".join(f"{n}| {mark} {text}" for n, text in sent_lines(u))
    before = len(t.model.calls)
    t._source(gid, source, [], role=role)
    return cache_of(gid)["strings"].get(tr.key(source)), [body for _, u in t.model.calls[before:] for _, body in sent_lines(u)]


reset()
t = translator(Fake())
stored_as(t, "a36", f"- {X}\n- {Y}", KO, role="step")
stored_as(t, "a36", X, AGAIN, role="goal")
got, sent_ = stored_as(t, "a36", f"- {X}\n- {Z}", KO, role="step")
check("newer: a line made again on its own replaces the older one kept under another role", got == f"- {AGAIN} {X}\n- {KO} {Z}" and sent_ == [Z], (got, sent_))
reset()
t = translator(Fake())
stored_as(t, "a36", f"- {X}\n- {Y}", KO, role="line")
stored_as(t, "a36", f"- {X}\n- {Z}", AGAIN, role="step")
got, sent_ = stored_as(t, "a36", f"* {X}\n* {Y}", KO)
check("newer: a field with no role takes the Korean stored last", got == f"* {AGAIN} {X}\n* {KO} {Y}" and not sent_, (got, sent_))

# ---------------------------------------------------------------- the router's command in place of Bedrock ([translate] via)
reset()
CLI, SEEN = T / "fake-claude", T / "fake-claude.seen"
CLI.write_text(f"""#!{sys.executable}
import json, os, re, sys
user = sys.stdin.read()
json.dump({{"argv": sys.argv[1:], "out": os.environ.get("CLAUDE_CODE_MAX_OUTPUT_TOKENS"), "retries": os.environ.get("CLAUDE_CODE_MAX_RETRIES")}}, open({str(SEEN)!r}, "w"))
mode = open({str(T / "fake-claude.mode")!r}).read()
text = chr(10).join(m.group(1) + "| " + chr(0xD55C) + " " + m.group(2) for m in re.finditer(r"^([0-9]+)[|] (.*)$", user, re.M))
if mode == "down":
    text = "API Error: usage limit reached"
if mode == "cut":
    text = "API Error: Claude's response exceeded the 8192 output token maximum."
print(json.dumps({{"result": text, "is_error": mode != "ok", "stop_reason": "end_turn" if mode == "ok" else "stop_sequence", "usage": {{"input_tokens": 2, "cache_creation_input_tokens": 600, "cache_read_input_tokens": 10, "output_tokens": 200}}}}))
""", encoding="utf-8")
CLI.chmod(0o755)
cli_mode = (T / "fake-claude.mode").write_text
had_router = cfg.CFG.get("router")
cfg.CFG["router"] = {"command": [str(CLI)], "login_shell": False}
configure(enabled=True, daily_cap_usd=1, via="router")
path = put(1, "Write the release note for the new board")
cli_mode("down")
w = tr.Watcher()
pauses = [w.run_once() for _ in range(4)]
check("router: a command that gives no answer stores nothing and costs the string no try", all(p >= 60 for p in pauses) and not cache_of("a1").get("tries") and not cache_of("a1").get("strings"), (pauses, cache_of("a1")))
cli_mode("ok")
w.run_once()
seen = json.loads(SEEN.read_text())
check("router: the text saved while it gave none is translated once it answers", tr.kept(cache_of("a1")["strings"], "Write the release note for the new board") is not None, cache_of("a1"))
check("router: the model is named as the CLI knows it, under the call's output budget and retry limit", seen["argv"][seen["argv"].index("--model") + 1] == "claude-haiku-5-5" and int(seen["out"]) >= tr.TOKENS_FLOOR and seen["retries"] == "2", seen)
reply = tr.model_of(tr.settings())("system", "1| x", 100)
check("router: the spend counts the cached prompt, a write twice and a read a tenth", (reply.input_tokens, reply.output_tokens) == (1203, 200), reply)
cli_mode("cut")
path = put(2, "Publish the second note for the whole team")
t = translator(tr.model_of(tr.settings()))
why = run(t, "a2", path)
check("router: an answer past the output budget is a paid, failed try", why == "" and t.usd > 0 and list(cache_of("a2")["tries"].values()) == [1], (why, t.usd, cache_of("a2")))
cfg.CFG["router"] = had_router or {}

# ---------------------------------------------------------------- 37  every supported language: Korean text gets its English too
from stackshot.service import canvas as cv, client_words as cw, page_nodes as pn      # noqa: E402
from stackshot.web import i18n as web_i18n                                            # noqa: E402
from stackshot.web.ui import item_words as iw                                         # noqa: E402

K_SUBJECT = "\uBC30\uD3EC \uC804\uC5D0 \uBCC0\uACBD \uC0AC\uD56D\uC744 \uAC80\uD1A0\uD558\uAE30"
K_DATE = "12\uC6D4 3\uC77C\uC5D0 \uBC31\uC5C5\uC744 \uD655\uC778\uD558\uAE30"
K_LABEL = "\uBCF4\uB958"
E_SUBJECT = "Send the release note to the whole team"
HANGUL = re.compile("[\uAC00-\uD7A3]+")


def both(system, user):
    """Korean for an English call, English for a Korean one."""
    if "from Korean to English" in system:
        return "\n".join(f"{n}| english {HANGUL.sub('w', text)}" for n, text in sent_lines(user))
    return good(user)


class Both(Fake):
    def __call__(self, system, user, max_tokens):
        self.calls.append((system, user))
        return tr.Reply(both(system, user), 100, 100, "end_turn")


def en_of(gid):
    return tr.cached(gid, tr.EN)


check("english: Korean text wants English and English text does not", tr.wants(K_SUBJECT, tr.EN) and not tr.wants(E_SUBJECT, tr.EN) and not tr.wants(K_SUBJECT)
      and tr.wants(K_LABEL, tr.EN) and not tr.wants("`" + K_LABEL + "`", tr.EN))
p = tr.prepare(f"- {K_SUBJECT}\n- {E_SUBJECT}", to=tr.EN)
check("english: only the Korean lines of a field are sent", [x for _, x in sent_lines(p.request())] == [K_SUBJECT], p.request())
check("english: the call asks for English, with no Korean register rules", "from Korean to English" in p.system() and "from English to Korean" not in p.system())
p = tr.prepare(K_DATE, to=tr.EN)
check("english: a month written as a number may be written by its name", p.restore("1| Check the backup on December 3rd") == "Check the backup on December 3rd")


def refused(answer):
    try:
        p.restore(answer)
    except tr.Rejected as e:
        return str(e)
    return ""


check("english: a lost day is still refused", refused("1| Check the backup in December") == "a digit is lost")
check("english: an answer left in Korean is refused", refused(f"1| {K_DATE}") == "the answer is still in Korean")

reset()
configure(enabled=True, daily_cap_usd=1)
old = put(70, K_SUBJECT)
os.utime(old, (time.time() - 3600, time.time() - 3600))
fake = Both()
w = tr.Watcher(make_model=lambda s: fake)
w.run_once()
check("english: what was written before is left alone", not fake.calls and not en_of("a70"), fake.calls)
put(71, K_SUBJECT, wait_reason=E_SUBJECT)
w.run_once()
check("english: a saved item gets both languages", en_of("a71").get(tr.key(K_SUBJECT), "").startswith("english ") and cache_of("a71")["strings"].get(tr.key(E_SUBJECT), "").startswith(KO), (en_of("a71"), cache_of("a71")))
check("english: the Korean calls go first", ["from Korean to English" in s for s, _ in fake.calls] == sorted("from Korean to English" in s for s, _ in fake.calls) and len(fake.calls) == 2, len(fake.calls))
check("english: the item file is as written", json.loads((T / "store/a/71.json").read_text())["subject"] == K_SUBJECT)

reset()
configure(enabled=True, daily_cap_usd=0.0000001)
fake = Both()
w = tr.Watcher(make_model=lambda s: fake)
w.run_once()
put(72, K_SUBJECT)
put(73, E_SUBJECT)
with contextlib.redirect_stderr(io.StringIO()):
    w.run_once()
check("english: at the cap the one call is the Korean one", len(fake.calls) == 1 and "from English to Korean" in fake.calls[0][0] and not en_of("a72"), [s[:90] for s, _ in fake.calls])
configure(enabled=True, daily_cap_usd=1)

# the readers
reset()
item = {"id": "74", "gid": "a74", "subject": K_SUBJECT, "description": "", "status": "open", "metadata": {}}
translator_en = tr.Translator(Both(), kind=spend.DAILY, cap=lambda: Decimal("1"), model_id="global.anthropic.claude-haiku-5-5", to=tr.EN)
translator_en.item("a74", item)
english = en_of("a74").get(tr.key(K_SUBJECT))
with web_i18n.use("en"):
    with iw.drawing(item):
        shown = iw.tr(K_SUBJECT)
    switch = iw.control(item)
    with iw.reading({iw.COOKIE: "a74"}), iw.drawing(item):
        original = iw.tr(K_SUBJECT)
check("english: an English page shows the English, with the switch to the original", english and shown == english and "iorig" in switch and original == K_SUBJECT, (shown, english, original))
with web_i18n.use("ko"), iw.drawing(item):
    korean_page = iw.tr(K_SUBJECT)
check("english: a Korean page shows the Korean writing as it is", korean_page == K_SUBJECT, korean_page)
check("english: a client that names en gets the English, one that names no language the stored text",
      cw.Words(cw.asked({"locale": "en"}))("a74", K_SUBJECT) == english and cw.Words(cw.asked({}))("a74", K_SUBJECT) == K_SUBJECT)

decision = {"id": "79", "gid": "a79", "subject": K_SUBJECT, "status": "open", "metadata": {"ask": K_DATE, "options": [{"label": K_LABEL, "line": K_LABEL}]}}
check("english: a decision is held until its English is whole", tr.held("a79", decision, {}, tr.EN) and tr.missing_shown("a79", decision, lang=tr.EN) and not tr.missing_shown("a79", decision))
translator_en.item("a79", decision)
check("english: ... and not after", not tr.held("a79", decision, lang=tr.EN), tr.missing_shown("a79", decision, lang=tr.EN))

# a canvas page that says it is Korean
PAGE = f'<!doctype html><html lang="ko"><body><h1>{K_SUBJECT}</h1></body></html>'
check("english: a Korean page gets an English copy and no Korean one", pn.as_written(PAGE) and not pn.as_written(PAGE, tr.EN))
check("english: translate=no and another language stay as written", pn.as_written('<html lang="ko" translate="no">', tr.EN) and pn.as_written('<html lang="fr">', tr.EN))
data = PAGE.encode()
sha = hashlib.sha256(data).hexdigest()
folder = cv.root() / "8"
folder.mkdir(parents=True, exist_ok=True)
(folder / f"{sha}.html").write_bytes(data)
version = {"id": "20261203T000000.000000Z", "sha256": sha, "bytes": len(data), "modified": time.time(), "session": "demo-agent"}
(folder / "canvas.json").write_text(json.dumps({"schema": 1, "number": 8, "title": K_SUBJECT, "item": "a74", "current": {k: version[k] for k in ("sha256", "bytes", "modified", "session")}, "versions": [version]}))
translator_en.canvas(8)
copy = tr.canvas_page(8, sha, PAGE, tr.EN)
check("english: the Korean page and its title are read in English", bool(copy) and "english " in copy and not HANGUL.search(copy) and tr.canvas_title(8, K_SUBJECT, tr.EN).startswith("english "), copy)
check("english: ... and in Korean as written", tr.canvas_page(8, sha, PAGE) is None and tr.canvas_title(8, K_SUBJECT) == K_SUBJECT)
from stackshot.web.ui import canvas as ui_canvas                                     # noqa: E402
with web_i18n.use("en"), iw.reading({iw.COOKIE: "a74"}):
    framed = ui_canvas.shell(cv.read(8), None)
check("english: the canvas's own page asks for the page as written while its item is switched", "/raw?lang=original" in framed, framed[-600:])

# a quoted Korean label stays in the English
for quote in ('"{}"', "'{}'", "\u2018{}\u2019", "\u300C{}\u300D"):
    label = quote.format(K_LABEL)
    p = tr.prepare(f"{label} \uB204\uB974\uAE30", to=tr.EN)
    check(f"english: a quoted label may stay ({quote})", refused(f"1| Press {label}") == "", refused(f"1| Press {label}"))
    check(f"english: ... and the rest must still be English ({quote})", refused(f"1| {label} \uB204\uB974\uAE30") == "the answer is still in Korean")
p = tr.prepare(f'"{K_SUBJECT}"', to=tr.EN)
check("english: a quotation echoed alone is no translation", refused(f'1| "{K_SUBJECT}"') == "the answer is still in Korean")


class Echo(Fake):
    def __call__(self, system, user, max_tokens):
        self.calls.append((system, user))
        return tr.Reply(user, 100, 100, "end_turn")


reset()
echo = Echo()
echoed = tr.Translator(echo, kind=spend.DAILY, cap=lambda: Decimal("1"), model_id="global.anthropic.claude-haiku-5-5", to=tr.EN)
waits, tr.RETRY_AFTER_S = tr.RETRY_AFTER_S, (0.0, 0.0, 0.0)       # every later round due at once
with contextlib.redirect_stderr(io.StringIO()):
    for _ in range(20):
        echoed.item("a75", {"id": "75", "gid": "a75", "subject": K_SUBJECT, "status": "open", "metadata": {}})
tr.RETRY_AFTER_S = waits
parked = json.loads((tr.cache_dir(tr.EN) / "a75.json").read_text())["parked"].get(tr.key(K_SUBJECT))
check("english: a string whose answers are rejected is paid for one round, then given up", len(echo.calls) == tr.MAX_TRIES and parked == {"rounds": 1, "retry_at": None}, (len(echo.calls), parked))


# a save during the English work goes first
class Saves(Both):
    def __call__(self, system, user, max_tokens):
        if not self.calls:
            time.sleep(0.05)
            put(78, E_SUBJECT)
        return super().__call__(system, user, max_tokens)


reset()
configure(enabled=True, daily_cap_usd=1)
fake = Saves()
w = tr.Watcher(make_model=lambda s: fake)
w.run_once()
put(76, K_SUBJECT)
time.sleep(0.05)
put(77, K_DATE.replace("12", "").strip())
time.sleep(0.05)
pause = w.run_once()
w.run_once()
order = ["en" if "from Korean to English" in s else "ko" for s, _ in fake.calls]
check("english: a new save gets its Korean before the next English string", order == ["en", "ko", "en"] and pause == 0, (order, pause))
check("english: ... and the English work is then finished", en_of("a76") and en_of("a77"), (en_of("a76"), en_of("a77")))

print(f"{len(FAILS)} failed" if FAILS else "all passed")
sys.exit(1 if FAILS else 0)
