"""tests/_form_pass.py: a live pass of an approved caller key for a suite that drives the New session form's calls (the form's calls are a pass's and nothing else).

`issue(sender)` makes a key, approves it with `sender` as its label and puts a live pass of it in the pass table, as a trade of a signed claim would
(service/caller_pass.py `claim_pass`; client_scenario.py runs that trade itself). It returns `(token, machine)`: the bearer token an HTTP call sends and the
"pass:<fingerprint>" a direct call of `_client_post` takes in place of a machine's name. A suite calls it after it has pointed the instance at its own temporary state."""
from __future__ import annotations

import base64
import hashlib
import secrets

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey


def issue(sender: str, label: str = "test form") -> tuple[str, str]:
    from stackshot.fleet import caller_keys as _keys      # imported here: a suite imports this file before it puts the checkout on its path
    from stackshot.service import caller_pass as _cp
    raw = Ed25519PrivateKey.generate().public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    pub = base64.urlsafe_b64encode(raw).decode().rstrip("=")
    state, fp, _entry = _keys.enroll(pub, label, sender)
    assert state == "pending", state
    assert _keys.approve(fp[:16])[0] == fp
    tok = _cp.PASS_PREFIX + secrets.token_urlsafe(32)
    with _cp._LOCK:
        _cp._PASSES[hashlib.sha256(tok.encode()).hexdigest()] = {"fp": fp, "sender": sender, "exp": _cp._now() + _cp.PASS_TTL}
    return tok, _cp.MACHINE_PREFIX + fp
