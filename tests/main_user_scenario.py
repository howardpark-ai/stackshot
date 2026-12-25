"""The steps of the main-user check (tests/main_user_check.py) without a browser: the seeded two-board Korean board of tests/_main_user.py is built and the owner's home is read over HTTP, signed in as the owner.
It holds what the browser check relies on, so a broken fixture fails here (in tests.yml) before the browser job runs: every your-move row of the table has its answer form for the board's own address, the Closed card is a
link to the review page and the home draws no closed section, and each action of the table, sent the way the page's script sends it (the form's fields, the token the page asks `/answer-tokens` for), is taken: the server answers
`{sent}` and the item's record is different after it. A browser is not needed and none runs; what a click does to the page (a form shown, a button enabled, the page after the send) is the check's."""
import html, json, os, re, sys, urllib.error, urllib.parse, urllib.request

SCR = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, SCR)
import _main_user as MU
import _home_look as HL
import _home_look_rules as R

fails = []


def check(name, cond, got=None):
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:600]}" if got is not None else ""), flush=True)


check("the check's own Closed word wins over the shared Korean table (which may carry its own word for the key)", HL.KOR["state.closed"] == MU.CLOSED_KO, HL.KOR["state.closed"])
env = MU.start()
try:
    cookie = env.cookie(HL.ADA)
    hdr = {"Cookie": f"{cookie['name']}={cookie['value']}", **HL.NAV}

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k): return None
    op = urllib.request.build_opener(NoRedirect)

    def call(path, data=None, accept=None, extra=None):
        h = dict(hdr, **(extra or {}))
        if accept: h["Accept"] = accept
        if data is not None: h["Origin"] = env.base      # a send comes from the board's own page
        req = urllib.request.Request(env.base + path, data=urllib.parse.urlencode(data).encode() if data is not None else None, headers=h)
        try:
            with op.open(req, timeout=20) as r: return r.status, r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            seen["location"] = e.headers.get("location") or ""
            return e.code, e.read().decode("utf-8", "replace")
    seen = {}

    st, home = call("/")
    check("the owner's home answers a page", st == 200 and "<title>" in home, st)
    forms = {}
    for m in re.finditer(r'<form class="hanswer[^"]*"[^>]*?action="([^"]+)" data-gid="([^"]+)"', home):
        forms.setdefault(m.group(2), m.group(1))
    for a in MU.ACTIONS:
        check(f"{a['gid']}: the home has the row's form", a["gid"] in forms, sorted(forms))
    root = R.parse(home)
    folds = [n for n in root.walk() if n.tag == "details" and re.fullmatch(r"home\.[^.]+\." + HL.OWN_NAME, n.attrs.get("data-fold", ""))]      # the board's own sub-section of a state, where the check presses
    for a in MU.ACTIONS:
        check(f"{a['gid']}: the form is in the board's own sub-section", any(any(f.attrs.get("data-gid") == a["gid"] for f in d.walk() if f.tag == "form") for d in folds), [d.attrs.get("data-fold") for d in folds])
    cards = re.findall(r'<a class="hcard[^"]*" href="([^"]*)"', home)
    check("the Closed card is a link to the review page", any(re.search(r"/closed(\?|$)", c) for c in cards), cards)
    check("the Closed card says its word in Korean", MU.CLOSED_KO in home)
    check("the home draws no closed section", not re.search(r'<(section|details)[^>]*(id|data-fold)="[^"]*closed', home, re.I))
    cl = next((c for c in cards if re.search(r"/closed(\?|$)", c)), "/closed")
    st, review = call(cl.replace("&amp;", "&"))
    for _ in range(3):      # the card's address may redirect (the board's own review page behind it)
        if st not in (301, 302, 303, 307, 308) or not seen.get("location"): break
        st, review = call(urllib.parse.urljoin(env.base + cl, seen["location"])[len(env.base):])
    check("the Closed card's address answers a page", st == 200 and "<main" in review, st)

    # the Korean board's Closed page and old-link sheet hold no English of the closed.* / item.ask.* / brief.* families (the live words come from the owner's locale file; the shared table here stands for them)
    from stackshot.web import i18n as _i18n
    def words(page):
        page = re.sub(r"<script.*?</script>|<style.*?</style>", "", page, flags=re.S)
        return {html.unescape(w.strip()) for w in re.sub(r"<[^>]+>", "\n", page).split("\n") if w.strip()}
    def english(keys, seen_words):
        return sorted(k for k in keys if _i18n.EN[k] != HL.KOR.get(k, "") and any(_i18n.EN[k] == w or w.startswith(_i18n.EN[k] + ":") or f" · {_i18n.EN[k]}:" in w for w in seen_words))
    shown = words(review)
    for k in ("closed.new", "closed.new_none", "closed.last14", "state.done"):
        check(f"the Closed page says {k} in Korean", HL.KOR.get(k, "") in shown, sorted(shown)[:60])
    check("the Closed page shows no English for the closed.* keys and the sidekick's Done", not english(("closed.new", "closed.new_none", "closed.new_help", "closed.last14", "closed.last14_note", "state.done"), shown), english(("closed.new", "closed.new_none", "closed.new_help", "closed.last14", "closed.last14_note", "state.done"), shown))
    st, sheet = call(f"/{MU.OLD_LINK['board']}/items/{MU.OLD_LINK['gid']}/brief", extra={"Sec-Fetch-Dest": "empty"})      # the panel's own fetch of the sheet
    sheet_words = words(sheet)
    check("the old-link sheet answers", st == 200 and len(sheet_words) > 5, st)
    sheet_keys = ("brief.box.decide", "item.ask.recommend", "item.ask.stakes", "item.ask.by", "home.pick_hint", "brief.help")
    check("the old-link sheet shows no English for its box title and ask labels", not english(sheet_keys, sheet_words), (english(sheet_keys, sheet_words), sorted(sheet_words)[:60]))
    check("the old-link sheet's facts line says the Stakes and By labels in Korean", any(w.startswith(HL.KOR["item.ask.stakes"] + ": ") and f" \u00b7 {HL.KOR['item.ask.by']}: " in w for w in sheet_words), sorted(sheet_words)[:60])
    for k in ("brief.box.decide", "item.ask.recommend", "home.pick_hint"):
        check(f"the old-link sheet says {k} in Korean", HL.KOR.get(k, "") in sheet_words or any(w.startswith(HL.KOR.get(k, "")) for w in sheet_words), sorted(sheet_words)[:60])

    # the old link's full view (the address itself, not the panel's fetch of the sheet) has the button back to the list, and the home's scripts have the line a row shows when its Send cannot be had
    st, full = call(f"/{MU.OLD_LINK['board']}/items/{MU.OLD_LINK['gid']}")
    full_words = words(full)
    check("the old-link page answers in Korean", st == 200 and '<html lang="ko">' in full, st)
    check("the old-link page shows no English on its way back to the list", not english(("brief.back_list",), full_words) and HL.KOR.get("brief.back_list", "") in full_words, sorted(full_words)[:60])
    scripts = home + "".join(call(src)[1] for src in re.findall(r'<script[^>]* src="([^"]+\.js)"', home))
    tables = {}
    for m in re.finditer(r"window\.SSI=(?=\{\")", scripts):
        tables.update(json.JSONDecoder().raw_decode(scripts, m.end())[0])
    said = tables.get("js.send.no_token")
    check("a row that cannot send says so in Korean", bool(said) and said != _i18n.EN["js.send.no_token"], said)

    st, body = call("/answer-tokens?ids=" + ",".join(a["gid"] for a in MU.ACTIONS), accept="application/json")
    tokens = json.loads(body) if st == 200 else {}
    check("the answer tokens come for each row", all(a["gid"] in tokens for a in MU.ACTIONS), (st, sorted(tokens)))
    for a in MU.ACTIONS:
        gid, action = a["gid"], forms.get(a["gid"])
        if not action or gid not in tokens: continue
        fields = {"token": tokens[gid], "back": ""}
        value = ""
        for step in a["press"]:
            if step[0] == "pick":
                block = re.search(r'<form class="hanswer[^"]*"[^>]*?data-gid="%s".*?</form>' % gid, home, re.S).group(0)
                fields["choice"] = html.unescape(re.findall(r'name="choice" value="([^"]*)"', block)[step[1]])
            elif step[0] == "type": fields["text"] = step[1]
            elif step[0] == "send": value = step[1]
            elif step[0] == "lead": value = "answer"      # the Send button at the left of the composer posts the arrow's own act
        fields["act"] = value
        before = MU.stored(gid)
        st, body = call(action, fields, accept="application/json")
        try: j = json.loads(body)
        except ValueError: j = None
        check(f"{gid}: the server takes the action", st == 200 and isinstance(j, dict) and isinstance(j.get("sent"), str), (st, body[:300]))
        check(f"{gid}: the item's record is different after it", MU.stored(gid) != before)
        if any(s[0] == "lead" for s in a["press"]):      # the browser check reads the stored answer through MU.answers: the picked option and the note, as sent
            rec = (MU.answers(gid) or [{}])[-1]
            check(f"{gid}: the stored answer holds the picked option and the note", bool(fields.get("choice")) and rec.get("choice") == fields["choice"] and rec.get("text") == fields["text"], rec)
finally:
    env.stop()
print(("ok" if not fails else "FAILED") + ": main-user scenario" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)
