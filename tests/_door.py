"""tests/_door.py: how a scenario puts the front agent's back agent on a board. The `[front]` table lives in the settings, the back agent in the `board` section of the board's project record."""
import json
import os

from stackshot.core import board_fields as _bf
from stackshot.core import config as _cfg


def store(back):
    """Write `back` into the record of the board the settings name now; "" or None takes it off. Everything else in the record stays."""
    p = _cfg.path("paths", "store") / "project-record.json"
    d = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    sec = d.get(_bf.SECTION) or {}
    if sec.get(_bf.BACK) == (back or None):
        return
    if back: sec[_bf.BACK] = back
    else: del sec[_bf.BACK]
    if sec: d[_bf.SECTION] = sec
    else: d.pop(_bf.SECTION, None)
    tmp = p.with_suffix(".tmp")                              # replaced, so a reader that goes by the file's stamp sees a new file
    tmp.write_text(json.dumps(d), encoding="utf-8"); os.replace(tmp, p)


def front(table):
    """Set this process's `[front]` table from `table`; its `back` key, when it has one, goes to the record, and without it the record holds none."""
    t = dict(table or {}); back = t.pop("back", "")
    _cfg.CFG["front"] = t
    store(back)


def table():
    """What front() takes to put things back as they are now."""
    back = _bf.get(_bf.BACK)
    return {**(_cfg.CFG.get("front") or {}), **({"back": back} if back else {})}
