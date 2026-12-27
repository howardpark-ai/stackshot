"""tools/page_agent_report.py — the command for the daily audit's page agent lines check. The check is stackshot/audit/page_agents.py, whose docstring says what counts as a leftover.

  tools/page_agent_report.py                 the leftovers, one line each (page · line · name · who is told · what fixes it), then the counts
  tools/page_agent_report.py --line          the one line the audit carries ("Page agent lines: 3 line(s) on 2 page(s)" / "Page agent lines: not checked (sala's session list is not readable)")
  tools/page_agent_report.py --json          {"checked", "note", "sessions", "pages", "findings": [{page, line, name, to, fix}], "failed": [...]}
  tools/page_agent_report.py --sessions FILE read the sessions from FILE (a copy of `sala sessions --json`) instead of calling sala

Read only: nothing is sent. Exit 0."""
from __future__ import annotations
import os as _os, sys as _sys
if not __package__:   # started as a script (python3 stackshot/<area>/<name>.py): the checkout must be importable
    _here = _os.path.dirname(_os.path.abspath(__file__))
    _sys.path[:] = [_os.path.dirname(_os.path.dirname(_here))] + [p for p in _sys.path if _os.path.abspath(p or ".") != _here]

import sys

from stackshot.audit.page_agents import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
