"""theme.py — the board's colors, read from theme.css beside this file (a color-only change edits that file and no Python).

`CSS` is the file's text; ui/render_brief.py (Board._css) inlines it in every page's stylesheet. `value(name)` is one token's value for code that has to write a color as a value
(a canvas page is another site's page, and the board's variables do not reach it): `value("canvas-link")` is `#2f72de`. The file is read once, at import."""
import re
from pathlib import Path

CSS = Path(__file__).with_name("theme.css").read_text(encoding="utf-8").strip("\n")


def value(name: str) -> str:
    """The first value theme.css gives the custom property `--name`; a KeyError when it gives none."""
    m = re.search(r"(?<![\w-])--" + re.escape(name) + r":\s*([^;}]+)", CSS)
    if not m:
        raise KeyError(name)
    return m.group(1).strip()
