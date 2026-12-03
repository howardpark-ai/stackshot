"""boards.py: the boards kept on this machine's disk, so a reader of the board store can look at every board and not only the one its config names.

The main board is the config the process already runs with (`MAIN`, its [paths] store and state). Every other board is a folder of
`[board_create] boards_dir` (`~/.config/stackshot/boards` by default, the folder `stackshot board-create` makes boards in) that holds a `stackshot.toml`:
its name is the folder's name, its store and state are that file's [paths] store and state. A folder that holds no `stackshot.toml` is no board.

`listing()` returns the boards and, beside them, one `(name, why)` for each folder that is a board by its file but cannot be read (an unreadable or broken toml, no
[paths] store, a store that is no readable folder): a reader logs the second list and goes on with the first, so one broken board never stops the others.

`client_config` is the file a call made AS A CLIENT of that board reads its address and token from: the board's `puller/stackshot.toml` when it has one (a box that only
pulls the board's notices, its [client] url and secrets), else its own `stackshot.toml`. The main board's is "" (the process's own config).
Stdlib and core/config.py only."""
from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path

from stackshot.core import config as _cfg

MAIN = "main"
DEFAULT_BOARDS_DIR = "~/.config/stackshot/boards"      # core/board_create.py DEFAULT_BOARDS_DIR (not imported: that module is the command's)


@dataclass(frozen=True)
class Board:
    name: str
    config: str            # the toml the board runs with; "" for the main board (the config of this process)
    store: Path            # [paths] store: items, anchors.json, projects.json
    state: Path            # [paths] state: the board's anchor-hub folder, inbox, routing log
    client_config: str     # see the module text

    @property
    def main(self) -> bool:
        return self.name == MAIN


def boards_dir() -> Path:
    return Path(os.path.expanduser(str(_cfg.get("board_create", "boards_dir") or DEFAULT_BOARDS_DIR)))


def main_board() -> Board:
    return Board(MAIN, "", _cfg.path("paths", "store"), _cfg.path("paths", "state"), "")


def _path(doc: dict, key: str) -> Path | None:
    v = (doc.get("paths") or {}).get(key) if isinstance(doc.get("paths"), dict) else None
    return Path(os.path.expanduser(str(v))) if v else None


def _read(folder: Path) -> Board:
    """The board a folder holds. Raises ValueError (or OSError) saying why it cannot be read."""
    conf = folder / "stackshot.toml"
    try:
        doc = tomllib.loads(conf.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as e:
        raise ValueError(f"stackshot.toml does not parse ({e})") from None
    store, state = _path(doc, "store"), _path(doc, "state")
    if store is None:
        raise ValueError("no [paths] store in its stackshot.toml")
    if state is None:
        raise ValueError("no [paths] state in its stackshot.toml")
    if not store.is_dir() or not os.access(store, os.R_OK | os.X_OK):
        raise ValueError(f"its store {store} is no readable folder")
    pull = folder / "puller" / "stackshot.toml"
    return Board(folder.name, str(conf), store, state, str(pull if pull.is_file() else conf))


def listing() -> tuple[list[Board], list[tuple[str, str]]]:
    """(the main board and every other board of boards_dir, in that order and the others by name; (name, why) of each board folder that cannot be read). A board whose store is the main board's is the main board and is not listed twice."""
    main = main_board()
    out, skipped = [main], []
    try:
        folders = sorted(d for d in boards_dir().iterdir() if d.is_dir() and (d / "stackshot.toml").is_file())
    except OSError:
        return out, skipped          # no boards folder: the main board alone
    for d in folders:
        if d.name == MAIN:
            continue
        try:
            b = _read(d)
        except (OSError, ValueError) as e:
            skipped.append((d.name, str(e)[:160]))
            continue
        if os.path.realpath(b.store) == os.path.realpath(main.store):
            continue
        out.append(b)
    return out, skipped
