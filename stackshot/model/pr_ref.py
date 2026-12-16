"""pr_ref.py: an item's public-safe reference, the form a pull request in a public repository may carry to name its item.

A public repository's pull request text and branch name may not carry a board item id (CI refuses `board#N`, `<board name>#N` and an item link). So an item has a second name that says nothing:
`bx-` and eight characters of a keyed hash of the item's id (`token`). A pull request whose body holds that name on a line of its own, or whose head branch ends with it, is tied to the item (service/pr_link.py), and the item follows the
pull request from then on through its anchor. The key is the server's own (kept in its secrets folder), so the name cannot be worked out from an item number, and one pull request cannot name
an item it was never given the name of. Pure: the key is an argument, nothing is read or written here."""
from __future__ import annotations

import base64
import hashlib
import hmac
import re

PREFIX = "bx-"
LENGTH = 8      # 40 bits: a collision among a few thousand items is not to be met
NAME = r"bx-([a-z2-7]{8})"
LINE = re.compile(rf"^(?:[A-Za-z][A-Za-z -]{{0,30}}:\s*)?{NAME}$", re.I)      # the whole trimmed line is the name, or a label (`Ref:`) and the name
BRANCH = re.compile(rf"(?:^|[-/]){NAME}$", re.I)      # the very end of the head branch, after `-` or `/`
FENCE = re.compile(r"^\s{0,3}(```|~~~)")


def token(key: bytes, gid: str) -> str:
    """The item's public-safe name: `bx-` and eight lower-case base32 characters of HMAC-SHA256(key, item id)."""
    mac = hmac.new(key, str(gid).encode("utf-8"), hashlib.sha256).digest()
    return PREFIX + base64.b32encode(mac).decode("ascii").lower()[:LENGTH]


def in_body(body: object) -> list[str]:
    """The names a pull request body holds on a line of their own, outside code fences and outside quoted lines (`>`), in the order written, each once. A name inside a URL, a longer word or a sentence is none."""
    out: list[str] = []
    fence = ""
    for raw in str(body or "").splitlines():
        m = FENCE.match(raw)
        if m:
            fence = "" if fence == m.group(1) else (fence or m.group(1))
            continue
        line = raw.strip()
        if fence or line.startswith(">"):
            continue
        m = LINE.match(line)
        if m and PREFIX + m.group(1).lower() not in out:
            out.append(PREFIX + m.group(1).lower())
    return out


def in_branch(ref: object) -> list[str]:
    """The name a head branch ends with (`...-bx-xxxxxxxx` or `.../bx-xxxxxxxx`), else none."""
    m = BRANCH.search(str(ref or "").strip())
    return [PREFIX + m.group(1).lower()] if m else []


def found(body: object, ref: object = "") -> list[str]:
    """The distinct names a pull request carries (body lines, then the branch's end), in the order met."""
    return list(dict.fromkeys(in_body(body) + in_branch(ref)))
