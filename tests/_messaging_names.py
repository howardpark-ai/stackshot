"""tests/_messaging_names.py: what the two messaging naming suites share (messaging_one_member_scenario, messaging_members_scenario).

`setup(several)` writes the config and the fleet fixture of a board (one member, Oliver; or three: Oliver, Dana whose front agent is `dana-main`, Eli) and returns the scratch folder.
`collect(front)` runs each sentence of service/messaging.py that names the member a front agent acts as, or the board, and returns {name: text}. It calls only functions the module has always had,
so the one-member suite can pin what the unchanged code wrote and the several-member suite can read the same sentences."""
import json, logging, os, pathlib, re, subprocess, sys

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance

FRONTS = {"dana-main": "dana-main", "oliver-front": "oliver-front"}
SESSIONS = ("oliver-front", "dana-main", "alpha-back", "plain-one", "plain-two")


def setup(several: bool, prefix: str) -> pathlib.Path:
    tmp = _scratch.mkdtemp(prefix=prefix); T = pathlib.Path(tmp)
    toml = _instance.set_person(_instance.apply(_instance.base_toml()), "Oliver")
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1)
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "UTC")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    if several:
        toml = _instance.drop_members(toml) + '\n[[members]]\nname = "Oliver"\n\n[[members]]\nname = "Dana"\nagents = ["dana-main"]\n\n[[members]]\nname = "Eli"\n'
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "fleet/a", "state", "secrets", "touch", "repo", "brain/projects"): (T / d).mkdir(parents=True)
    (T / "store/next-id").write_text("100"); (T / "store/anchors.json").write_text("{}")
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({f"sid-{n}": {"name": n, "machine": "a", "url": "", "seen": "x"} for n in SESSIONS}))
    (T / "store/a/1.json").write_text(json.dumps({"id": "1", "subject": "[home] item 1", "description": "- A\n- B\n- C", "status": "open", "updated": 1, "state_updated": 1, "confirmed": 1,
                                                  "metadata": {"owner": "Oliver", "mover": "alpha-back"}}))
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    return T


def _when(text: str) -> str:
    """The envelope without the time of the relay and the id part of its header (` · id m-…`, ` · re m-…`): the member's words are what these suites pin."""
    return re.sub(r" · (?:id|re) m-[0-9a-f]{8}", "", re.sub(r"\d{4}-\d\d-\d\d \d\d:\d\d \S+", "<now>", text))


def collect(front: str) -> dict[str, str]:
    from stackshot.web import server    # noqa: F401  (installs the hooks)
    from stackshot.core import members as M
    from stackshot.service import messaging as msg
    mark = M.for_mark(M.agent_member(front) or M.first())
    roles = {front: {"role": "front", "project": "projects/alpha"}, "alpha-back": {"role": "back", "project": "projects/alpha"}}
    out: dict[str, str] = {}
    saved: list[tuple[object, str, object]] = []
    real_unwoken, real_run = msg._written_unwoken, subprocess.run
    sent: list[list[str]] = []

    def patch(obj, name, value):
        saved.append((obj, name, getattr(obj, name))); setattr(obj, name, value)

    def fake_run(argv, *a, **k):
        if isinstance(argv, list) and "--from" in argv:
            sent.append(argv); return subprocess.CompletedProcess(argv, 0, stdout="delivered \u2192 x\n", stderr="")
        return real_run(argv, *a, **k)

    def show(r):
        if isinstance(r, msg._Hold): return f"HOLD {r.why} || {r.tail}"
        if isinstance(r, msg._Pass): return f"PASS {r.refusal}"
        return str(r)

    def gate(name, text, held, back=True, sender=""):
        patch(msg._held, "enabled", lambda: held); patch(msg, "background_of", lambda project: "alpha-back" if back else "")
        try: out[name] = show(msg._gate_front(front, text, {}, sender, ""))
        except msg.Refused as e: out[name] = f"REFUSED {e}"

    def said(name, fn):
        try: out[name] = re.sub(r"\nmessage id m-[0-9a-f]{8} \(a reply to it passes reply_to='m-[0-9a-f]{8}'\)\Z", "", str(fn()))      # the reply without the id line: its words are what is pinned
        except msg.Refused as e: out[name] = f"REFUSED {e}"
    try:
        patch(msg._anc, "session_roles", lambda: roles)
        logs: list[str] = []
        patch(msg, "_log_not_delivered", lambda sender, to, text, outcome: logs.append(outcome))
        patch(msg, "_write_on_items", lambda *a, **k: a[8])      # the `because` clause the line on the item carries
        for held in (True, False):
            h = "hold" if held else "off"
            gate(f"unmarked, {h}", "please look at the page", held)
            gate(f"unmarked, no background agent, {h}", "please look at the page", held, back=False)
            if held: gate("unmarked note, hold", "the build is live and merged", held)
            gate(f"mark not on the first line, {h}", f"hello\n{mark} please", held)
            gate(f"marked no-action phrase, {h}", f"{mark}\nthe page is fine, no action needed", held)
            gate(f"marked, no item, {h}", f"{mark}\nplease look at the page", held)
        if len(M.members()) > 1:          # a mark of another member than the one the front agent acts as: the refusal still names the agent's member (several members only: on a board of one that mark is no mark)
            gate("marked for another member, off", f"{M.for_mark(next(p for p in M.members() if p.name != (M.agent_member(front) or M.first()).name))}\nplease look at the page", False)
        patch(msg, "_names_his_item", lambda n, t: True); patch(msg, "_turn_warranted", lambda n, t: False); patch(msg, "_written_unwoken", lambda *a, **k: "")
        for held in (True, False):
            gate(f"marked, no turn, {'hold' if held else 'off'}", f"{mark} a1\nplease look", held)
        out["logged, marked, no turn"] = logs[-1]
        patch(msg, "_his_in_project", lambda gids, project: gids); patch(msg, "_written_before", lambda shown, text: False)
        out["written onto the item, not in the conversation"] = real_unwoken(front, "a1 please look", "", "", {}, "projects/alpha")
        patch(msg, "asked_by", lambda *a, **k: True); patch(msg._telling, "presence_here", lambda *a, **k: False)
        out["answer onto the item"] = str(msg.answer_route(front, "projects/alpha", "plain-one", "a1 thanks, that works", {}, roles))
        out["answer held"] = str(msg.answer_route(front, "projects/alpha", "plain-one", "thanks, that works", {}, roles))
        out["builder report"] = msg._builder_report(front, "a1 is merged and live.", "alpha-back", {}, roles)
        patch(msg._held, "enabled", lambda: True)
        said("decision off the board", lambda: msg._refuse_unseen_decision("alpha-back", front, f"{mark} a decision for you", "alpha-back"))
        out["logged, decision off the board"] = logs[-1]
        said("question from a member", lambda: msg._message("alpha-back", "hello", "Oliver", question=True))
        patch(subprocess, "run", fake_run)
        patch(msg._held, "enabled", lambda: True)
        said("not for the member, passed on", lambda: msg._message(front, "please look at the page", "plain-one"))
        patch(msg._telling, "front_fyi", lambda *a, **k: ("", "no hook"))
        said("fyi not held", lambda: msg._message(front, "the build is live", "plain-one", fyi=True))
        patch(msg._telling, "front_fyi", lambda *a, **k: ("fyi", ""))
        said("fyi held", lambda: msg._message(front, "the build is live", "plain-one", fyi=True))
        patch(msg._telling, "front_fyi", lambda *a, **k: ("no", "the hook cannot fetch"))
        said("fyi passed on", lambda: msg._message(front, "the build is live", "plain-one", fyi=True))
        said("script fyi not held", lambda: msg._message(front, "the build is live", "plain-one", fyi=True, origin="testbox"))
        # sentences the cases above do not reach: the pass-through reply (and its retired-agent variant), a sibling front agent's held words, the hint of a hand-off, the two notes `_handled` adds
        roles["sibling-front"] = {"role": "front", "project": "projects/alpha"}
        patch(msg._held, "enabled", lambda: True); patch(msg, "background_of", lambda project: "alpha-back")
        patch(msg._sibling_words, "held_words", lambda *a, **k: True)
        patch(msg, "asked_by", lambda *a, **k: False)          # the answer rule (answer_route) says nothing: the sender was asked nothing by the front agent
        gate("sibling quotes his words, hold", f"{mark} a1\nplease look", True, sender="sibling-front")
        patch(msg, "_names_his_item", lambda n, t: False)
        gate("hand-off names no item, hold", f"{mark}\nplease look", True, sender="sibling-front")
        patch(msg, "_names_his_item", lambda n, t: True)

        def notes(name, text, held_items=()):
            got: list[str] = []; token = msg._NOTES.set(got)
            patch(msg, "_his_items_named", lambda t: list(held_items))
            try: msg._gate_front(front, text, {}, "", "")
            except msg.Refused: pass
            finally: msg._NOTES.reset(token)
            out[name] = " || ".join(got) or "(no note)"
        notes("handled, phrase left out", f"{mark} a1\nthe page is fine, no action needed", ("a1",))
        notes("handled, phrase inside a sentence", f"{mark}\nthere is no action needed on the page, but look at a1")

        real_message = msg._message

        def message_to(retired):
            def inner(to, *a, **k):
                if to == "alpha-back" and retired:
                    msg._REDIRECTED.get().append("alpha-back"); return "held for the router"
                return real_message(to, *a, **k)
            return inner
        for key, retired in (("not for the member, went to the background agent", False), ("not for the member, background agent retired", True)):
            patch(msg, "_message", message_to(retired))
            said(key, lambda: real_message(front, "please look at the page", "plain-one"))
        patch(msg, "_message", real_message)
        sent.clear()
        msg._message("plain-two", "hello there", "plain-one")
        out["envelope"] = _when(sent[-1][-1]) if sent else "(nothing sent)"
        sent.clear()
        msg._message("plain-two", "hello there", "plain-one", origin="testbox")
        out["script envelope"] = _when(sent[-1][-1]) if sent else "(nothing sent)"
    finally:
        for obj, name, value in reversed(saved): setattr(obj, name, value)
    return out
