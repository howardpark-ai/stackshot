"""said_vouch.py: sala vouches that a front agent's relayed quote is in a human-typed message of that agent's own transcript.

A front agent relays the owner's typed words to lift a wait or a long park. The server cannot read the agent's transcript, and a client's copy of one can be made up, so the check belongs to sala, which reads the pane.
sala says so over its own key's pass (service/caller_pass.py), with no signature of its own on top:

  `POST /client/said-vouch`  `Authorization: Bearer <pass of sala's key>`  body {sender, agent, text, ts?}
      sender  the caller's label, covered by the key's label (caller_pass.form_pass_ok); the key's label must be `sala` or start with `sala-`, and is not the sign-in key's (`sala-web`)
      agent   the front agent whose transcript holds the message (a name a project page lists as front)
      text    the human-typed message, whole (at most core.vouches.TEXT_MAX characters); a quote the agent relays may be any part of it
      ts      the message's clock, epoch seconds (not in the future; absent = now). The `said` entry carries it, and a long wait counts only words as recent as [waiting] cap_days
  → 200 {ok, agent, id, life_seconds}; 403 for a machine token, a pass whose key is not sala's, or a sender the key does not cover; 400 for a body that is not well formed or an agent no page lists as front.
**At the board's own name** (`/<name>/client/said-vouch`, only where [web] page_token is set) the server that serves the member's own page confirms each message it was typed: the pass is one minted there
(`POST /<name>/keys/pass`, the same one `/client/answer` takes) and the call carries one `X-Sala-Signed-In`, the address the page verified, of the member `/client/answer` would record (web/client_answer.py `vouch`);
else 403 with `code` `not_signed_in`. Body, sender rule and answers are the root call's.
A 400 or 403 also carries `code`, a fixed word for the check that failed; the route writes it as the request log line's `reason`.

The check a vouch feeds is `entry` below, called by gates.gate_said for a `said` sent as plain text: the writer is the vouched agent itself, the quote lies in the text of a live vouch of that agent (core/vouches.py), and the
entry is stored checked with `relay` = the agent and `msg` = the vouch's id (a vouch's id names the message, so the same message vouched again is the same id, and its words are spent once stored, as a message is). A plain connector or machine token vouches for nothing; so does a pass of any other key, or of a member's key (`keys approve --member`).

A service module: it reads the key store, the project pages' roles and the clock; it writes nothing but the vouches (core/vouches.py)."""
from __future__ import annotations

import time
from typing import Any

from stackshot.core import vouches as _vouches
from stackshot.fleet import caller_keys as _keys
from stackshot.model import holders as _holders
from stackshot.service import member_scope as _scope

VERB = "said-vouch"
KEY_LABEL = "sala"          # the label of the key sala enrolled: `sala` itself or `sala-<more>`
NOT_SALA = ("refused: only sala's own key may vouch: the call must carry a pass of the approved key whose label is `sala` or starts with `sala-`, "
            "and `sender` must be that key's label or start with it and a `-`; a machine token or a plain connector vouches for nothing")
NOT_SIGNED_IN = "refused: the call must say, in one X-Sala-Signed-In header, an address of the member whose answer the board would record: nothing was kept"


def sala_key(machine: str, by_name: bool = False) -> bool:
    """Does the call carry the pass of the approved key sala enrolled: a pass whose key is approved now (a revoke is in force at once), whose label is `sala` or starts with `sala-`, that is not the sign-in key
    (caller_pass.sign_in_only) and that is no member's (caller_pass.held). The one check every verb that is sala's alone makes.
    `by_name`: the pass is one minted at the board's own name, where every caller is held to the board's own (member_scope._board_only), so only a member's key counts as held there."""
    from stackshot.service import caller_pass as _caller_pass      # here, not at the top: caller_pass reaches the write path, which reads this module's `entry` through gates
    entry = _keys.lookup_approved(machine[len(_caller_pass.MACHINE_PREFIX):]) if _caller_pass.is_pass(machine) else None
    label = str((entry or {}).get("sender") or "")
    return bool(entry) and (label == KEY_LABEL or label.startswith(KEY_LABEL + "-")) and not _caller_pass.sign_in_only(machine) and not (_scope.held_member(_scope.MACHINE + machine) if by_name else _caller_pass.held(machine))


def _sala_pass(machine: str, sender: str) -> bool:
    from stackshot.service import caller_pass as _caller_pass
    return sala_key(machine) and _caller_pass.form_pass_ok(machine, sender)


def front_key(name: str) -> str:
    """The name a project page lists `name` under when that entry is a front agent's, else ""."""
    try:
        roles, key = _holders._role_of(name)
    except Exception:  # noqa: BLE001  — a registry that cannot be read names nobody
        return ""
    return key if key and (roles.get(key) or {}).get("role") == "front" else ""


def vouch(machine: str, body: dict[str, Any], by_name: str | None = None) -> tuple[int, dict[str, Any]]:
    """`POST /client/said-vouch` → (status, JSON); see the module text. `by_name` is None for a call at the root; for one at the board's own name it is the code its caller and address
    were refused with (web/client_answer.py `vouch`: "not_sala", "not_signed_in"), "" when both pass."""
    from stackshot.service import caller_pass as _caller_pass
    sender = body.get("sender")
    if not isinstance(sender, str) or not sender.strip() or len(sender.strip()) > 80 or any(ord(c) < 32 or ord(c) == 127 for c in sender.strip()):
        return 400, {"error": "sender = the caller's own label: one line of at most 80 characters", "code": "sender"}
    admitted = _sala_pass(machine, sender.strip()) if by_name is None else by_name != "not_sala" and _caller_pass.label_covers(machine, sender.strip())
    if not admitted:
        return 403, {"error": NOT_SALA, "code": "not_sala"}
    if by_name:
        return 403, {"error": NOT_SIGNED_IN, "code": by_name}
    agent, text = body.get("agent"), body.get("text")
    if not isinstance(agent, str) or not agent.strip() or len(agent.strip()) > 80:
        return 400, {"error": "agent = the front agent's name: one line of at most 80 characters", "code": "agent"}
    if not isinstance(text, str) or not _vouches.squeeze(text) or len(text) > _vouches.TEXT_MAX:
        return 400, {"error": f"text = the human-typed message, not empty, at most {_vouches.TEXT_MAX} characters", "code": "text"}
    now = time.time()
    ts = body.get("ts", None)
    if ts is not None and (isinstance(ts, bool) or not isinstance(ts, (int, float)) or ts != ts or ts > now + 60 or ts <= 0):
        return 400, {"error": "ts = the message's clock in epoch seconds, not in the future (or left out for now)", "code": "ts"}
    key = front_key(agent.strip())
    if not key:
        return 400, {"error": f"{agent.strip()!r} is not a front agent any project page lists; only a listed front agent's relay can be vouched for", "code": "not_front"}
    row = _vouches.put(key, text, None if ts is None else min(float(ts), now) if by_name is None else float(ts), now)      # the id names the message: vouched again, the same id, its life renewed. By name it is of the ts as sent, so a retry from a clock a little ahead keeps it
    return 200, {"ok": True, "agent": key, "id": row["id"], "life_seconds": int(_vouches.LIFE)}


SHORT = (f"Refused: that quote is too short for a vouch to cover: a vouched message covers a quote of at least {_vouches.MIN_QUOTE} characters that are not spaces; "
         "pass a longer piece of his sentence verbatim")


def entry(quote: str, writer: str, by: str) -> dict[str, Any] | None:
    """The `said` entry for a quote the writer relays, when a live vouch of the writer covers it, else None. A quote under `core.vouches.MIN_QUOTE` non-space characters that a vouch holds raises ValueError(SHORT) (gates turns it into the write's refusal). The writer must be a front agent itself: no other session's write is covered by its vouch."""
    key = front_key(writer)
    if not key:
        return None
    v = _vouches.covering(key, quote)
    if not v:
        return None
    if len("".join(str(quote).split())) < _vouches.MIN_QUOTE:      # a live vouch holds it, but a piece this short proves nothing: refused, not sent on to a transcript (the vouch path only)
        raise ValueError(SHORT)
    return {"tag": "Acked-by", "quote": _vouches.squeeze(quote), "session": "", "msg": "vouch:" + v["id"], "ts": v["ts"], "checked": True, "prompt_source": "", "by": by, "relay": key}
