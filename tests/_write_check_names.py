"""tests/_write_check_names.py: what the two write-check naming suites share (write_check_names_one_member_scenario, write_check_names_members_scenario).

`collect(who, other)` runs the refusal and note sentences of the write checks (service/gates.py, owner_words.py, update.py's helpers, model/decision_gates.py, draft.py, step_commands.py,
model_guards.py, member_gates.py, field_gates.py, wait_fixes.py, mover_steps.py, proofs.py) that name the member an item is for, on an item whose member is `who`, and returns {case: text}. A case that
needs a name it was not given (no item in hand: gate_tell_him, gate_draft_args, the box refusal, the sibling pointer of a create) is collected as well. Each case calls a function the module has always had
and passes a new argument only where the function takes it (`call`), so the one-member suite pins what the unchanged code wrote and the several-member suite reads the same sentences.
A case that raises ToolError is collected as its text; a case that does not refuse is collected as "NOT REFUSED"."""
import inspect, os, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR)
import _messaging_names as N


def setup(several: bool, prefix: str):
    return N.setup(several, prefix)


B = "board" + "#"      # an item id is built at run time: no literal id in this file


def call(fn, *args, **kw):
    """fn(*args) with the keyword arguments the function takes (the unchanged code takes none of them)."""
    params = inspect.signature(fn).parameters
    return fn(*args, **{k: v for k, v in kw.items() if k in params})


def collect(who: str) -> dict[str, str]:
    from fastmcp.exceptions import ToolError
    from stackshot.web import server    # noqa: F401  (installs the hooks)
    from stackshot.core import call_log as calls
    from stackshot.model import decision_gates as dg, draft, field_gates as fg, member_gates as mg, model_guards as mgd, step_commands as sc
    from stackshot.service import gates as G, owner_words as ow, proofs, wait_fixes
    out: dict[str, str] = {}
    fixes: list = []
    calls._FIXES.set(fixes)

    def case(name, fn):
        fixes.clear()
        try:
            r = fn()
            out[name] = ("NOT REFUSED" if r in (None, "") and not fixes else str(r if r not in (None, "") else "")) + "".join(f" || fixed: {n}" for _k, n in fixes)
        except ToolError as e:
            out[name] = f"REFUSED {e}" + "".join(f" || fixed: {n}" for _k, n in fixes)
        except Exception as e:  # noqa: BLE001  (a case that fails to run is a failure of the case, not a text)
            out[name] = f"ERROR {type(e).__name__}: {e}"

    ask_alt = "Decide: which of these alternatives do you want? · Recommend: the first one because it is the smallest change"
    meta = {"mover": who, "needs": ["decision"], "ask": ask_alt, "project": "projects/alpha"}
    item = {"status": "open", "subject": "an item", "description": "some background", "metadata": meta}
    # ---- service/gates.py
    case("sibling pointer, update", lambda: call(G._sibling_pointer, "dana-main", "update", meta=meta))
    case("sibling pointer, create", lambda: G._sibling_pointer("dana-main", "create"))
    case("tell_him without his words", lambda: G.gate_tell_him(["dana-main"], []))
    case("draft is not a string", lambda: G.gate_draft_args(5, False))
    case("box refusal", lambda: G._box_refusal("said", "alpha-back", Exception("no route")))
    relay = {"status": "open", "metadata": {"mover": who, "wait_kind": "relay", "needs": ["decision"], "ask": ask_alt}}
    case("ask on a relay wait", lambda: G.gate_ask_on_wait(f"{B}1", relay, relay["metadata"], [], False))
    his_step = {"status": "open", "metadata": {"mover": "alpha-back", "state": "doing", "next": f"{who}: run the thing", "project": "projects/alpha"}}
    case("first line of next is his step", lambda: G.gate_owner_step(his_step, f"{B}2"))
    far = time.time() + 400 * 86400
    case("long wait without his words", lambda: G.gate_cap({"status": "open", "metadata": {"mover": who}}, [], "wake", "2030-01-01", far))
    # ---- service/owner_words.py
    board_answer = {"via": "board", "kind": "decision", "text": "ship it", "ts": 1000.0, "by": "Oliver"}
    other_answer = {"via": "board", "kind": "decision", "text": "ship it", "ts": 2000.0, "by": "Dana" if who == "Eli" else "Eli"}
    ans_item = {"status": "open", "metadata": {"mover": who, "answers": [board_answer, other_answer], "wake": "2030-01-01"}}
    case("cap words: another member's entry", lambda: ow._cap_words_entry(f"{B}3", {"ts": 2000.0}, ans_item))
    case("cap words: an entry that parks nothing", lambda: ow._cap_words_entry(f"{B}3", {"ts": 1000.0}, ans_item))
    odd = {"status": "open", "metadata": {"mover": who, "wake": "2030-01-01", "answers": [{"via": "mail", "kind": "decision", "text": "ship it", "ts": 3000.0}, {"via": "github", "kind": "comment", "text": "park it", "ts": 4000.0},
                                                                      {"via": "board", "kind": "decision", "choice": "Approve", "text": "", "ts": 5000.0}]}}
    case("cap words: not his kind of entry", lambda: ow._cap_words_entry(f"{B}3", {"ts": 3000.0}, odd))
    case("cap words: a GitHub entry without its id", lambda: ow._cap_words_entry(f"{B}3", {"ts": 4000.0}, odd))
    case("cap words: a button that parks nothing", lambda: ow._cap_words_entry(f"{B}3", {"ts": 5000.0}, odd))
    case("quote source, said entry", lambda: ow._owner_quote_on(ans_item, [{"checked": True, "tag": "Acked-by", "quote": "park it", "ts": time.time()}], 30)[2])
    case("quote source, board answer", lambda: ow._owner_quote_on({"status": "open", "metadata": {"mover": who, "answers": [{**board_answer, "by": "Oliver", "ts": time.time(), "text": "park it"}]}}, [], 30)[2])
    case("retired state route", lambda: ow._state_write({"sender": "alpha-back"}, "box"))
    # ---- model/decision_gates.py
    case("alternatives named, no options", lambda: dg._gate_alternatives(meta, ""))
    open_q = {"mover": who, "needs": ["decision"], "ask": "Decide: which layout should the page use? · Recommend: the first"}
    case("open question, no options", lambda: dg._gate_open_question(open_q))
    two = {"mover": who, "needs": ["decision"], "ask": "Decide: A? · Recommend: yes · Decide: B? · Recommend: no"}
    case("one decision per item", lambda: dg._gate_one_decision(two, ""))
    case("design not linked", lambda: dg._gate_design_link({"mover": who, "needs": ["decision"], "ask": "Decide: approve the design? · Recommend: yes"}))
    own = {"mover": who, "needs": ["decision"], "ask": "Decide: have you run it? · Recommend: yes", "next": f"{who}: run the build"}
    case("his own action asked as a decision", lambda: dg._gate_own_action(own))
    case("actor note", lambda: dg._actor_note({"mover": who, "options": [{"label": "I run it", "line": "I run the build"}], "ask": "Decide: he runs it? · Recommend: yes"}))
    case("long link, no item", lambda: dg.long_link_refusal("https://example.com/x"))
    case("long link, with the item", lambda: call(dg.long_link_refusal, "https://example.com/x", meta=meta))
    # ---- model/draft.py and model/step_commands.py
    draft_item = {"status": "open", "description": "d", "metadata": {"mover": who, "state": "your-step", "step": "post the text \"hello there\" on the forum"}}
    case("draft: the step asks him to post", lambda: draft.problem(draft_item, None))
    cmd_item = {"status": "open", "description": "run:\n1. do this\n2. do that", "metadata": {"mover": who, "state": "your-step", "step": "run `ls -la` in the repo", "next": f"{who}: run it"}}
    case("step command: description numbered", lambda: sc.problem(cmd_item, None, False))
    case("step command: step carries a command", lambda: sc.problem({**cmd_item, "description": "plain"}, None, True))
    case("step command: pane line", lambda: call(sc.pane_problem, "! ls", "step", who=who))
    case("step command: next line asks to run bash on windows", lambda: call(sc.command_problem, "run `ls -la` in the repo", "next line", None, who=who))
    # ---- model/model_guards.py, member_gates.py, field_gates.py
    case("description paragraph", lambda: call(mgd.description_problem, "x" * 600, meta=meta))
    case("you: line on a board of several", lambda: mg.gate_members({"mover": who, "next": "you: do the thing"}))
    case("a member's step names none", lambda: mg.gate_members({"state": "your-step", "step": "do the thing", "next": "do the thing"}))
    case("long step split", lambda: call(fg.say_long_step, "a very long step", ["one", "two"], 2, who=who))
    # ---- service/wait_fixes.py
    case("anchored wait, no anchor", lambda: wait_fixes._anchored_wait(f"{B}4", {"mover": who, "needs": ["external"], "next": "waiting for a reply"}))
    return out
