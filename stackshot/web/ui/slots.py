"""ui/slots.py — the test slots on the CI runners page (web/slots.py holds them): the test column of the machines' table, what a machine's row opens on a tap, and the
warning about short records above the table. It draws the readings that arrived and reads nothing."""
from __future__ import annotations

import html as _html
from typing import Any

from stackshot.core.machine_names import current_name, renamed
from stackshot.web import i18n as _i18n, slots as _slots
from stackshot.web.runners import conf, since, with_since


def _t(key: str, **fields: Any) -> str:
    return _html.escape(_i18n.t("runners.slots." + key, **fields), quote=True)


def reading() -> tuple[dict[str, Any] | None, dict[str, list[tuple[str, dict[str, Any] | None]]]]:
    """(the reading, or None when [runners] test_slots_dir is not set; machine -> [(host, the host's runs, or None when they are not read now)]). A host that [runners] test_vm_hosts names as a test-only
    virtual machine is counted on the machine it runs on. The machine "" is the runs no machine is recorded for."""
    v = _slots.latest()
    if v is None:
        return None, {}
    ren = renamed()                  # "" is the row of no recorded machine: an entry under a host name that is no machine is its own
    on = {"" if str(k).lower() in _slots.NO_MACHINE else current_name(str(k), ren): current_name(str(m), ren) for k, m in (conf("test_vm_hosts") or {}).items()}
    out: dict[str, list[tuple[str, dict[str, Any] | None]]] = {}
    for host, h in v["hosts"].items():
        out.setdefault(on.get(host) or host, []).append((host, h))
    return v, out


def running(entries: list[tuple[str, dict[str, Any] | None]]) -> int:
    return sum(len(h["running"]) for _host, h in entries if h)


def unread(v: dict[str, Any] | None, entries: list[tuple[str, dict[str, Any] | None]]) -> bool:
    """The test runs of this machine are not known now: the feature is on, and no reading that is not old read, or one of its hosts rests on an old one."""
    return v is not None and (not v["ok"] or any(h is None for _host, h in entries))


def why(v: dict[str, Any], entries: list[tuple[str, dict[str, Any] | None]]) -> str:
    """Why a machine's test runs are not read, as markup: which machine stopped reporting and how long ago, when that is known."""
    olds = [v["old"][host] for host, h in entries if h is None]
    who = min(olds, key=lambda o: o[1]) if olds else v["last"]
    if who is None:
        return _t("not_read")
    return with_since("runners.slots.stopped", who[1], _slots.clock(), machine=who[0])


def unsure(v: dict[str, Any] | None) -> bool:
    """The record did not read, or not whole: a run of any machine may be missing."""
    return v is not None and bool(not v["ok"] or v["bad"])


def cell(v: dict[str, Any] | None, entries: list[tuple[str, dict[str, Any] | None]]) -> str:
    """The test column: runs in slots, plus how many wait. A machine the record does not name has a dash, or "?" when the record may be short. A dash, too, when the runs are not read now."""
    if v is None or unread(v, entries):
        return "–"
    if not entries:
        return "?" if unsure(v) else "–"
    n, waiting = running(entries), sum(len(h["waiting"]) for _host, h in entries if h)
    if v["bad"]:                              # a record did not read: 0 would be a guess
        out = _t("at_least", used=n) if n else "?"
    else:
        out = str(n)
    return out + (f' · {_t("waiting_n", n=waiting)}' if waiting else "")


def _li(r: dict[str, Any]) -> str:
    who = f'<b class="rname">{_html.escape(r["session"])}</b>' if r["session"] else f'<span class="rnone">{_t("no_session")}</span>'
    what = _html.escape(r["label"]) if r["label"] else f'<span class="rnone">{_t("no_label")}</span>'
    age = f' · {since(r["since"], _slots.clock())}' if r["since"] else ""
    return f'<li class="rn running"><span class="rdot" aria-hidden="true"></span>{who} · {what} <span class="rst">{_t("running")}</span>{age}</li>'


def _host_block(host: str, h: dict[str, Any], machine: str, bad: int) -> str:
    n, total = len(h["running"]), h["total"]
    if bad and not n:
        used = _i18n.t("runners.slots.used_unread")
    else:
        used = _i18n.t("runners.slots.used", n=n, total=max(total, n)) if total else _i18n.t("runners.slots.used_no_total", n=n)
        if bad:
            used = _i18n.t("runners.slots.at_least", used=used)
    used = _html.escape(used)
    wait = _t("waiting_n", n=len(h["waiting"]))
    began = [r["since"] for r in h["waiting"] if r["since"]]
    if began:
        wait += " · " + with_since("runners.slots.longest_wait", min(began), _slots.clock())
    lis = [_li(r) for r in h["running"]]
    runs = f'<ul class="rl">{"".join(lis)}</ul>' if lis else f'<span class="rnone">{_t("none" if not bad else "used_unread")}</span>'
    vm = ""
    if host != machine:
        name = f"{_html.escape(host)}: " if host else ""
        vm = f'<p class="sub rhnote">{name}{_t("vm_host", on=machine)}</p>'
    return f'{vm}<div class="mstate rtest">{used} · {wait}</div>{runs}'


def detail(v: dict[str, Any] | None, entries: list[tuple[str, dict[str, Any] | None]], machine: str) -> str:
    """The test runs of one machine, for what its row opens."""
    return "".join(_host_block(host, h, machine, v["bad"]) for host, h in entries if h) if v else ""


def notes(v: dict[str, Any] | None) -> str:
    """The warning above the table that a reading is short of records. An old or unreadable reading has none: its machines' lines say it (why)."""
    return f'<p class="rstale" role="status">{_t("bad", n=v["bad"])}</p>' if v and v["ok"] and v["bad"] else ""
