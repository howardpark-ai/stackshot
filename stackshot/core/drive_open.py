"""drive_open.py (core): the values of the Drive opener page (web/routes/drive.py, `/drive?id=<file id>&u=<account>#p=<local path>`) that go into a URL: the file id, the account and the local scheme.

Each is judged here and only a value that passes is used; a refused one is as absent. The redirect target is fixed (drive.google.com), so no request can name another. The local path is not judged here:
it is in the address's fragment, which a browser never sends, and only the page's own script reads it."""
from __future__ import annotations

import re
from urllib.parse import urlencode

from stackshot.core import config as _cfg

PATH = "/drive"                              # the page's address on a board
OPEN = "https://drive.google.com/open"

_ID = re.compile(r"[A-Za-z0-9_-]{1,200}")
_ACCOUNT = re.compile(r"[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{1,190}|[0-9]{1,2}")       # an address, or the number of an account signed in to the browser
_SCHEME = re.compile(r"[a-z][a-z0-9+.-]{1,31}")                                        # RFC 3986; two characters at least, since one letter is a Windows drive
# schemes a browser itself acts on, and the Windows ones that have been used to run code: none of them is a handler of this page's
_REFUSED = frozenset({"about", "blob", "chrome", "data", "file", "filesystem", "ftp", "http", "https", "intent", "jar", "javascript", "mailto", "ms-appinstaller", "ms-msdt", "search",
                      "search-ms", "sms", "tel", "vbscript", "view-source", "ws", "wss"})


def file_id(value: str) -> str:
    return value if _ID.fullmatch(value) else ""


def account(value: str) -> str:
    return value if _ACCOUNT.fullmatch(value) else ""


def drive_url(fid: str, user: str) -> str:
    """Drive's address for the file, "" with no file id."""
    if not file_id(fid):
        return ""
    query = {"id": fid}
    if account(user):
        query["authuser"] = user
    return OPEN + "?" + urlencode(query)


def scheme() -> str:
    """[ui] drive_scheme, lower-case: the URL scheme a program on the reader's PC has registered; "" when unset, or when the value is no scheme name or a refused one. Read at each call."""
    value = _cfg.get("ui", "drive_scheme", default="")
    name = value.strip().lower() if isinstance(value, str) else ""
    return name if _SCHEME.fullmatch(name) and name not in _REFUSED else ""
