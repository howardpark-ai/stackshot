"""tests/_env.py: the instance a suite runs the server on, written in one place: its config file, its rulebook and the environment that names them.

    toml = _instance.apply(_instance.base_toml())          # the suite picks the text it starts from: how it reads the example config decides when CI picks it
    _env.write(tmp, toml, prefixes=True, require_marks=False)

write() points the config at the scratch folder `tmp` (repo, store, markdown, brain, state, secrets, project_touch, rules, the timezone), turns the session links off (`sessions=` names a scratch store instead), applies the
settings asked for, writes `tmp/stackshot.toml` and `tmp/RULES.md`, sets STACKSHOT_CONFIG, STACKSHOT_AUTH=off and STACKSHOT_FLEET_DIR=`tmp/fleet`, and drops STACKSHOT_URL.
It makes no folder under `tmp`. It returns the config text as written. Every replacement must match exactly once. It runs before the suite's first `from stackshot` import.

    _env.no_publish()      a write publishes nothing, whichever module asks (web.publish.PUBLISHER); it imports the web package, so it comes after write()
    _env.notices(take)     `take` gets every item notice (service.telling.tell_woken) and none is pushed, with no `take` they are dropped; returns the call that puts the earlier one back
    _env.follow_notices(see)  every notice still goes through tell_woken, `see(gid, owner, note, tag)` reading it first; returns drain(), which waits for the sending threads and the hand-off cold starts
    _env.publishes(call)   `call` takes every publish, whichever module asks (web.publish.PUBLISHER); returns the call that puts the earlier one back
    _env.push_log(T)       the delivery script (service.telling.PUSH) becomes a fake that records each push in `T/push.log` and reports it delivered; returns the reader of the recorded pushes
    _env.no_push()         the delivery script (service.telling.PUSH) does nothing and reports nothing; returns the call that puts the earlier one back
    _env.no_owing_note()   a write's reply says nothing of a page debt (web.page_debts._owing_note); returns the call that puts the earlier one back
    _env.clock(read, "runners")  the clocks of the named areas (CLOCKS: runners, signin, access_log) answer `read()`, epoch seconds; returns the call that puts the earlier ones back
    _env.sign_in("google") the server's sign-in mode from here on; returns the call that puts the earlier one back
    _env.client_id()       the board's sign-in client is "test-client" (web.auth.signin._ui_client_id) and nothing is registered at the server; `read()` answers in its place; returns the call that puts the earlier one back

    prefixes=True          prefixes = ["[work] ", "[home] "]
    transcripts=("a", "b") transcripts = ["tmp/a", "tmp/b"]
    person=True            _instance.set_person(): the person is named "Oliver"
    require_marks=False    require_marks = false
    rulebook=False         no RULES.md
    home=True              HOME = tmp/home
    timezone="UTC"         timezone = "UTC" (the default is "Asia/Dubai"); None leaves the example's line
    rules=False            the example's `rules` line stays
    sessions="a"           session_links = "tmp/a", a session store of the suite's own, in place of off"""
import os, pathlib, re

import _instance

RULEBOOK = "# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20


# area -> (the modules whose clock it is, the name each holds it under)
CLOCKS = {"runners": (("stackshot.web.runners", "stackshot.web.ui.runners", "stackshot.web.hosted", "stackshot.web.ui.hosted"), "_now"),
          "signin": (("stackshot.web.auth.signin",), "_ui_now"),
          "access_log": (("stackshot.core.access_log",), "_now")}


def _sub(toml, pattern, line):
    toml, n = re.subn(pattern, lambda _m: line, toml)
    assert n == 1, pattern
    return toml


def push_log(tmp):
    import json, sys
    from stackshot.service import telling
    T = pathlib.Path(tmp)
    log, script = T / "push.log", T / "fakepush.py"
    script.write_text(f"import sys, json\na = sys.argv[1:]\nif a[:1] == ['--from']: a = a[2:]\nopen({str(log)!r}, 'a').write(json.dumps(a) + '\\n')\nprint('delivered → ' + a[0])\n")
    telling.PUSH = [sys.executable, str(script)]
    return lambda: [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []


def no_push():
    import sys
    from stackshot.service import telling
    was = telling.PUSH
    telling.PUSH = [sys.executable, "-c", "pass"]
    return lambda: setattr(telling, "PUSH", was)


def no_owing_note():
    from stackshot.web import page_debts
    was = page_debts._owing_note
    page_debts._owing_note = lambda debtor: ""
    return lambda: setattr(page_debts, "_owing_note", was)


def clock(read, *areas):
    import importlib
    assert areas, "name the clock's area"
    was = []
    for area in areas:
        modules, name = CLOCKS[area]
        for module in map(importlib.import_module, modules):
            was.append((module, name, getattr(module, name)))
            setattr(module, name, read)
    return lambda: [setattr(*held) for held in was] and None


def history_in(page, history):
    """An item's page as the reader sees it once its History has been fetched: `history` (the answer of `?part=history`) where the page says 'Loading…'."""
    import re
    return re.sub(r'<div id="hist-later".*?</div>', lambda m: history, page, count=1, flags=re.S)


def no_publish():
    from stackshot.web import publish
    publish.PUBLISHER = lambda: None


def notices(take=lambda *a, **k: None):
    from stackshot.service import telling
    was = telling.NOTICE_STAND_IN
    telling.NOTICE_STAND_IN = take
    return lambda: setattr(telling, "NOTICE_STAND_IN", was)


def follow_notices(see=None):
    from stackshot.service import handoff_cold, telling
    real, sending = telling.tell_woken, []

    def tell(gid, owner, note, tag="wake", result=None):
        if see:
            see(gid, owner, note, tag)
        thread = real(gid, owner, note, tag, result)
        if thread:
            sending.append(thread)
        return thread

    def drain():
        for threads in (sending, handoff_cold.HO_COLD_THREADS, sending):      # a cold start sends notices of its own
            while threads:
                threads.pop(0).join(30)

    telling.tell_woken = tell
    return drain


def publishes(call):
    from stackshot.web import publish
    was = publish.PUBLISHER
    publish.PUBLISHER = call
    return lambda: setattr(publish, "PUBLISHER", was)


def sign_in(mode):
    from stackshot.web.auth import signin
    was = signin._auth_mode
    signin._auth_mode = lambda: mode
    return lambda: setattr(signin, "_auth_mode", was)


def client_id(read=lambda: "test-client"):
    from stackshot.web.auth import signin
    was = signin._ui_client_id
    signin._ui_client_id = read
    return lambda: setattr(signin, "_ui_client_id", was)


def write(tmp, toml, *, prefixes=False, transcripts=None, person=False, require_marks=True, rulebook=True, home=False, timezone="Asia/Dubai", rules=True, sessions=None):
    T = pathlib.Path(tmp)
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    if sessions is not None:
        toml = _sub(toml, r'(?m)^session_links = ""', f'session_links = "{tmp}/{sessions}"')
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"),
                     ("rules", f"{tmp}/RULES.md" if rules else None), ("timezone", "Asia/Dubai")):   # suite_guards reads this pair as the default zone
        if key == "timezone":
            val = timezone
        if val is not None:
            toml = _sub(toml, rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"')
    if prefixes:
        toml = _sub(toml, r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]')
    if transcripts is not None:
        roots = ", ".join(f'"{tmp}/{name}"' for name in transcripts)
        toml = _sub(toml, r'(?m)^transcripts = .*$', f"transcripts = [{roots}]")
    if person:
        toml = _instance.set_person(toml)
    if not require_marks:
        toml = _sub(toml, r"(?m)^require_marks = true", "require_marks = false")
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    if rulebook:
        (T / "RULES.md").write_text(RULEBOOK, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet")
    if home:
        os.environ["HOME"] = str(T / "home")
    os.environ.pop("STACKSHOT_URL", None)
    return toml
