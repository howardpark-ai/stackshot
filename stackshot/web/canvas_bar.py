"""canvas_bar.py (web): the one script of a canvas's shell (docs/canvas.md), and the hash its content security policy names.

The script is fixed text with nothing of any canvas in it (the canvas's revision, the address to ask and the words all arrive as attributes of the bar), so the policy can allow exactly this script by its hash
and no other. It does two things: it gives the shell the board's theme (the choice the board keeps in this browser), and, on the shell of a canvas's current page, listens on the revision address's event stream
(web/live.py: closed while the tab is hidden; it stops for good on a 401 or 404 answer) and shows the bar when the revision it says differs from the revision the shell was drawn with. It never reloads by itself: the bar's button does.
"""
from __future__ import annotations

import base64
import hashlib

from stackshot.web import live as _live

# A link clicked in a canvas's frame never loads in the frame (the frame has no session, so the board would answer "signed out"): the page's own script (service/canvas_page.py) sends the address to the window
# that holds the frame, and this function, in that window, decides. Only a frame that carries `data-items` (the board's item address, ui/canvas.py) is listened to. `go(key, prefix)` opens an item of the board
# and answers false for a key it does not take. A link to a canvas of the board (the frame's `data-canvases`, then a number and perhaps `/versions/<id>`) is opened in this window itself. A link to the board's Drive opener (`drive` beside `canvases`; its fragment may be long, so it alone passes 2048 characters) takes the whole window (`top`), since the opener refuses to be framed. Any other message does nothing: no window is opened, nothing is navigated.
LINK_FN = ("function canvasLink(e,go){var d=e.data,u=d&&typeof d==='object'?d.canvasLink:'';if(typeof u!=='string'||u.length>16384)return;"
           "var f=[].slice.call(document.querySelectorAll('iframe[data-items]')).filter(function(x){return x.contentWindow===e.source})[0];if(!f)return;"
           "var a;try{a=new URL(u)}catch(x){return}if(a.origin!==location.origin)return;"
           "var c=f.getAttribute('data-canvases'),o=!!c&&a.pathname===c.replace(/canvas\\/$/,'drive');if(o){top.location.href=a.pathname+a.search+a.hash;return}if(u.length>2048)return;"
           "var p=f.getAttribute('data-items'),k=a.origin===location.origin&&a.pathname.indexOf(p)===0?a.pathname.slice(p.length).replace(/\\/$/,''):'';"
           "if(/^[A-Za-z0-9][A-Za-z0-9_-]*$/.test(k)){go(k,p);return}"
           "if(c&&a.pathname.indexOf(c)===0&&/^[1-9][0-9]{0,9}(\\/versions\\/[0-9]{8}T[0-9]{6}\\.[0-9]{6}Z)?\\/?$/.test(a.pathname.slice(c.length)))location.href=a.pathname+a.search+a.hash}")
SCRIPT = ("(function(){var r=document.documentElement;"
          "try{var s=localStorage.getItem('stackshot-theme');if(s==='dark'||s==='light')r.setAttribute('data-theme',s)}catch(e){}"
          + LINK_FN + "window.addEventListener('message',function(e){canvasLink(e,function(k,p){location.href=p+k})});"
          "var b=document.getElementById('cv-new');if(!b||!window.EventSource)return;"
          "var seen=b.getAttribute('data-rev'),url=b.getAttribute('data-url');"
          + _live.WATCH_JS +
          "var w=ssWatch(url+'?live=1',function(d){if(d.rev&&d.rev!==seen){b.hidden=false;w.stop()}},"
          "function(){fetch(url,{cache:'no-store',credentials:'same-origin'}).then(function(x){if(x.status===401||x.status===404)w.stop()}).catch(function(){})});"
          "b.querySelector('button').addEventListener('click',function(){location.reload()})})();")
HASH = "'sha256-" + base64.b64encode(hashlib.sha256(SCRIPT.encode("utf-8")).digest()).decode("ascii") + "'"
