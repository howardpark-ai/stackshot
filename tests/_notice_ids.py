"""tests/_notice_ids.py — distinct notice ids for the router suites.

routing.record mints a notice id with secrets.token_hex(3): 24 bits, so two of the few hundred notices a router suite files can, by chance, draw the same id
(about one run in several hundred) and one notice then reads as the other. A suite calls `install()` once, before it files a notice: from then on token_hex(3)
returns a six-hex id that no earlier call returned, counting up from a random start, so the ids still look and vary like the real ones and cannot repeat.
`FORCE=<six hex>` in the environment instead makes every call return that value, to see what a collision does to a suite.
"""
import os, secrets

_real = secrets.token_hex
_state = {"n": int.from_bytes(os.urandom(3), "big")}


def _token_hex(nbytes=None):
    if nbytes != 3:
        return _real(nbytes)
    forced = os.environ.get("FORCE_NOTICE_ID", "")
    if forced:
        return forced
    _state["n"] = (_state["n"] + 1) % (1 << 24)
    return f"{_state['n']:06x}"


def install():
    secrets.token_hex = _token_hex
