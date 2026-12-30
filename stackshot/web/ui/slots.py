"""ui/slots.py — the test slots on the CI runners page (web/slots.py holds them): a table of its own under the runners', one row a test host, in the runners'
table and list styles. It draws the readings that arrived and reads nothing."""
from __future__ import annotations

import html as _html
from typing import Any

from stackshot.core.machine_names import current_name, renamed
from stackshot.web import i18n as _i18n, slots as _slots
from stackshot.web.runners import conf, since, with_since
from stackshot.web.ui import explain as _xp


def _t(key: str, **fields: Any) -> str:
    return _html.escape(_i18n.t("runners.slots." + key, **fields), quote=True)


def _li(r: dict[str, Any]) -> str:
    who = f'<b class="rname">{_html.escape(r["session"])}</b>' if r["session"] else f'<span class="rnone">{_t("no_session")}</span>'
    what = _html.escape(r["label"]) if r["label"] else f'<span class="rnone">{_t("no_label")}</span>'
    age = f' · {since(r["since"], _slots.clock())}' if r["since"] else ""
    return f'<li class="rn running"><span class="rdot" aria-hidden="true"></span>{who} · {what} <span class="rst">{_t("running")}</span>{age}</li>'


def _vm_tip(host: str) -> str:
    """The "?" beside a test host that [runners] test_vm_hosts names as a test-only virtual machine; "" for any other."""
    ren = renamed()                  # "" is the row of no recorded machine: an entry under a host name that is no machine is its own
    on = {"" if str(k).lower() in _slots.NO_MACHINE else current_name(str(k), ren): str(v) for k, v in (conf("test_vm_hosts") or {}).items()}.get(host)
    if not on:
        return ""
    return " " + _xp.explain(f"runners-slots-host-{host or 'no-machine'}", _i18n.t("runners.slots.vm_host", on=current_name(on, ren)), host or _i18n.t("runners.slots.no_machine"), click_only=True)


def _row(host: str, h: dict[str, Any], bad: int) -> str:
    n, total = len(h["running"]), h["total"]
    if bad and not n:
        used = _i18n.t("runners.slots.used_unread")      # a record did not read: 0 would be a guess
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
    cell = f'<ul class="rl">{"".join(lis)}</ul>' if lis else f'<span class="rnone">{_t("none" if not bad else "used_unread")}</span>'
    return f'<tr><th scope="row"><div class="mname">{_html.escape(host) if host else _t("no_machine")}{_vm_tip(host)}</div><div class="mstate">{used} · {wait}</div></th><td>{cell}</td></tr>'


def panel_html() -> str:
    """"" when [runners] test_slots_dir is not set. The age of a reading uses the clock now, not the runners' read time: the slots are read on their own."""
    v = _slots.latest()
    if v is None:
        return ""
    now = _slots.clock()
    head = _xp.head(f'<h2>{_t("heading")}</h2>', _xp.explain("runners-slots", _i18n.t("runners.slots.about"), _i18n.t("runners.slots.heading"), click_only=True))
    old = ""
    if v["at"] and now - v["at"] > _slots.STALE_S:
        old = f'<p class="rstale" role="status">{with_since("runners.slots.stale", v["at"], now)}</p>'
    if not v["ok"] or not v["hosts"]:
        last = " " + with_since("runners.slots.last_good", v["good"], now) if not v["ok"] and v["good"] else ""
        return head + old + f'<p class="rstale" role="status">{_t("unreadable")}{last}</p>'
    rows = "".join(_row(host, h, v["bad"]) for host, h in v["hosts"].items())
    note = f'<p class="rstale" role="status">{_t("bad", n=v["bad"])}</p>' if v["bad"] else ""
    return (head + old + note + f'<table class="rtab rslots"><colgroup><col class="m"><col></colgroup><thead><tr><th scope="col">{_t("col_host")}</th>'
            f'<th scope="col">{_t("col_runs")}</th></tr></thead><tbody>{rows}</tbody></table>')
