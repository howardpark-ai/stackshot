"""canvas_bar.py (web): the one script of a canvas's shell (docs/canvas.md), and the hash its content security policy names.

The script is fixed text with nothing of any canvas in it (the canvas's revision, the address to ask and the words all arrive as attributes of the bar), so the policy can allow exactly this script by its hash
and no other. It does two things: it gives the shell the board's theme (the choice the board keeps in this browser), and, on the shell of a canvas's current page, listens on the revision address's event stream
(web/live.py: closed while the tab is hidden; it stops for good on a 401 or 404 answer) and shows the bar when the revision it says differs from the revision the shell was drawn with. It never reloads by itself: the bar's button does.
The text is the files ui/static/canvas-bar.js, canvas-link.js (LINK_FN, which the board's page carries too) and watch.js (web/live.py).
"""
from __future__ import annotations

import base64
import hashlib

from stackshot.web import live as _live
from stackshot.web.ui import joined_asset

# A link clicked in a canvas's frame never loads in the frame (the frame has no session, so the board would answer "signed out"): the page's own script (service/canvas_page.py) sends the address to the window
# that holds the frame, and this function, in that window, decides. Only a frame that carries `data-items` (the board's item address, ui/canvas.py) is listened to. `go(key, prefix)` opens an item of the board
# and answers false for a key it does not take. A link to a canvas of the board (the frame's `data-canvases`, then a number and perhaps `/versions/<id>`) is opened in this window itself. A link to the board's Drive opener (`drive` beside `canvases`; its fragment may be long, so it alone passes 2048 characters) takes the whole window (`top`), since the opener refuses to be framed. Any other message does nothing: no window is opened, nothing is navigated.
LINK_FN = joined_asset("canvas-link.js")
SCRIPT = joined_asset("canvas-bar.js").replace("@LINK@", LINK_FN).replace("@WATCH@", _live.WATCH_JS)
HASH = "'sha256-" + base64.b64encode(hashlib.sha256(SCRIPT.encode("utf-8")).digest()).decode("ascii") + "'"
