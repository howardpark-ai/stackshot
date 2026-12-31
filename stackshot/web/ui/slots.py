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
    """(the reading, or None when neither [runners] test_slots_dir nor machine_readings_file is set; machine -> [(host, the host's runs, or None when they are not read now)]). A host that [runners] test_vm_hosts names as a test-only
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


def no_source_line(all_hosted: bool) -> str:
    """The one line that says why the Tests column is empty when neither source is set; "" with either."""
    if reading()[0] is not None:
        return ""
    return f'<p class="sub rrecnote" role="status">{_t("no_source_hosted" if all_hosted else "no_source")}</p>'


def running(entries: list[tuple[str, dict[str, Any] | None]]) -> int:
    return sum(len(h["running"]) for _host, h in entries if h)


def unread(v: dict[str, Any] | None, entries: list[tuple[str, dict[str, Any] | None]]) -> bool:
    """The test runs of this machine are not known now: the feature is on, and one of its hosts rests on an old reading, or no reading names any host, so which machines run tests is not known either."""
    return v is not None and (not v["hosts"] or any(h is None for _host, h in entries))


def _source(v: dict[str, Any], entries: list[tuple[str, dict[str, Any] | None]]) -> tuple[str | None, float] | None:
    """(the machine that stopped reporting, or None for the readings file; when it was last read) for the runs that are not read; None when that is not known."""
    olds = [v["old"][host] for host, h in entries if h is None]
    return min(olds, key=lambda o: o[1]) if olds else v["last"]


def why(v: dict[str, Any], entries: list[tuple[str, dict[str, Any] | None]]) -> str:
    """Why a machine's test runs are not read, as markup: which machine stopped reporting and how long ago, or when they were last read, when that is known."""
    who = _source(v, entries)
    if who is None:
        return _t("not_read")
    if who[0] is None:
        return with_since("runners.slots.last_read", who[1], _slots.clock())
    return with_since("runners.slots.stopped", who[1], _slots.clock(), machine=who[0])


def unsure(v: dict[str, Any] | None) -> bool:
    """A run of any machine may be missing: a record did not read, or no reading names any host."""
    return v is not None and bool(not v["hosts"] or v["bad"])


def note(v: dict[str, Any] | None) -> str:
    """The one line in sight that says why the Tests column and the used places are unknown; "" when every host's runs are read."""
    if v is None or (v["hosts"] and all(h is not None for h in v["hosts"].values())):
        return ""
    olds = list(v["old"].values())
    who = min(olds, key=lambda o: o[1]) if olds else v["last"]
    if who is None:
        said = _t("why_not_read")
    elif who[0] is None:
        said = with_since("runners.slots.why_last_read", who[1], _slots.clock())
    else:
        said = with_since("runners.slots.why_stopped", who[1], _slots.clock(), machine=who[0])
    return f'<p class="sub rwhyno" role="status">{said}</p>'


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
    """The lines above the table: the warning that a reading is short of records, and why test runs are not read (note)."""
    return (f'<p class="rstale" role="status">{_t("bad", n=v["bad"])}</p>' if v and v["ok"] and v["bad"] else "") + note(v)
