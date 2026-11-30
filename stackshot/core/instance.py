"""instance.py: who this stackshot is, read once from the [instance] settings: the instance's own name and the board's URL.

Every layer above core/ reads these two (a link starts at the board's URL; a member's name is core/members.py's). They are read once, at import: [instance] name and board_url are among the settings
config.RESTART_ONLY keeps for the run, so a reload (SIGHUP) does not change them. A suite that needs another board URL sets `BOARD_URL` on this module (`instance.BOARD_URL = ...`), the one place it is read from."""
from __future__ import annotations

from stackshot.core import config as _cfg

NAME = str(_cfg.get("instance", "name") or "stackshot")
BOARD_URL = str(_cfg.get("instance", "board_url") or "")
