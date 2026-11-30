"""canvas_bar.py (web): the one script of a canvas's shell (docs/canvas.md), and the hash its content security policy names.

The script is fixed text with nothing of any canvas in it (the canvas's revision, the address to ask and the words all arrive as attributes of the bar), so the policy can allow exactly this script by its hash
and no other. It does two things: it gives the shell the board's theme (the choice the board keeps in this browser), and, on the shell of a canvas's current page, asks the revision address every 30 s while
the tab is visible (and when the tab becomes visible; it stops for good on a 401 or 404 answer, a network error only skips that poll) and shows the bar when the answer differs from the revision the shell was drawn with. It never reloads by itself: the bar's button does.
"""
from __future__ import annotations

import base64
import hashlib

POLL_MS = 30000
SCRIPT = ("(function(){var r=document.documentElement;"
          "try{var s=localStorage.getItem('stackshot-theme');if(s==='dark'||s==='light')r.setAttribute('data-theme',s)}catch(e){}"
          "var b=document.getElementById('cv-new');if(!b||!window.fetch)return;"
          "var seen=b.getAttribute('data-rev'),url=b.getAttribute('data-url'),busy=false,done=false,timer=0;"
          "function ask(){if(done||busy||!b.hidden||document.visibilityState!=='visible')return;busy=true;"
          "fetch(url,{cache:'no-store',credentials:'same-origin'}).then(function(x){if(x.status===401||x.status===404){done=true;clearInterval(timer);return ''}return x.ok?x.text():''})"
          ".then(function(t){t=t.trim();if(t&&t!==seen){b.hidden=false;clearInterval(timer)}})"
          ".catch(function(){}).then(function(){busy=false})}"
          f"timer=setInterval(ask,{POLL_MS});document.addEventListener('visibilitychange',ask);"
          "b.querySelector('button').addEventListener('click',function(){location.reload()})})();")
HASH = "'sha256-" + base64.b64encode(hashlib.sha256(SCRIPT.encode("utf-8")).digest()).decode("ascii") + "'"
