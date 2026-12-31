"""The page scripts and head blocks of ui/render.py: the inline JavaScript (the _..._JS constants: the fold, theme, panel, answer-box and live-update scripts) and the
head constants (_THEME_HEAD, _SST_HEAD, _APP_HEAD, _FOLD_HEAD), with the three values they are built from (_PANEL_DOCK_PX, _AUDIT_GROUPS, _AUDIT_NOTES).
render.py imports every name below back, so `render._LIVE_JS` and the rest keep working. This module never imports render.py.
The longer scripts are files in ui/static/, loaded with asset(); their placeholders (@ROOT@ and the like) are filled here."""
import json
from stackshot.web import live as _live
from stackshot.web.ui import PREFIX, asset
from stackshot.web.ui.send_js import LEFT_JS, SEND_JS   # names the surface of every send and reports a failed one; it rides in front of _CARDS_JS, which every page with an answer form carries
from stackshot.web.ui import colortool as _ct   # the shared color tool's settings and script blocks (ui/colortool.py, shared/colortool.js)
from stackshot.web import i18n as _i18n   # the string table: a page's words in the person's language, the English ones when it has none (i18n.py)
from stackshot.web import uiprefs as _up   # the signed-in person's panel order (uiprefs.py): the default order, normalized
from stackshot.model import last_activity as _lastact   # the item's last-activity record: the bands and the clock skew the pill script reads
from stackshot.web.render import icon_href   # the icon's versioned address (render.py, the shared one)

# The theme switch: system → light → dark, one icon button, remembered per browser in
# localStorage; the board and the routing pages share the origin, so one choice covers both. _THEME_HEAD runs before the
# first paint so a re-rendered page never flashes the wrong theme; storage that throws (a private window) means "system".
_THEME_KEY = "stackshot-theme"
_THEME_HEAD = ("<script>(function(){var p='system';try{p=localStorage.getItem('" + _THEME_KEY + "')||p}catch(e){}"
               "if(p!=='light'&&p!=='dark')p='system';var r=document.documentElement;r.setAttribute('data-pref',p);"
               "if(p!=='system')r.setAttribute('data-theme',p)})();</script>")
# The page scripts' words: SST(key, {field: value}) answers from window.SSI (the person's language, put in the head by apply_lang) else window.SSD (these English ones, from the string table's js.* and age.* keys), so the English page
# says exactly what the table says and a script never carries a copy of a word. A key in neither is returned as it is.
_SST_HEAD = ("<script>window.SSD=" + json.dumps(_i18n.js_table("en")).replace("</", "<\\/") + ";window.SSI=window.SSI||{};"
             "window.SST=function(k,f){var s=window.SSI[k];if(s==null)s=window.SSD[k];if(s==null)s=k;"
             "return f?s.replace(/\\{(\\w+)\\}/g,function(m,x){return f[x]==null?m:f[x]}):s}</script>")
# How long ago, in script: the same forms as i18n.fmt_age ("just now", "12m ago", "3h ago" to 48 h, "5d ago"; q: the ">21h ago" mark of a silence's start), from the table's age.* keys.
_AGE_FN = ("function fa(s,q){var m=Math.floor(Math.max(s,0)/60),k=m<60?'age.min':m<2880?'age.hour':'age.day',n=m<60?m:m<2880?Math.floor(m/60):Math.floor(m/1440);"
           "return q?'>'+SST(k,{n:n}):s<60?SST('age.now'):SST(k,{n:n})}"
           "function fl(l,s){var m=Math.floor(Math.max(s,0)/60);return SST(l,{age:m<1?SST('age.span_now'):SST(m<60?'age.dur_min':m<2880?'age.dur_hour':'age.dur_day',{n:m<60?m:m<2880?Math.floor(m/60):Math.floor(m/1440)})})}")      # an age that says what it counts (i18n.fmt_label)
# The ages kept current in script: every [data-ts] (epoch seconds) is redrawn every 30 s, and the "rendered" line of the home page goes grey when its stamp is older than its limit. The home page and the all-boards page run it the same.
_TICK_JS = ("function dur(s){var m=Math.floor(Math.max(s,0)/60);return m<60?m+'m':m<2880?Math.floor(m/60)+'h':Math.floor(m/1440)+'d'}" + _AGE_FN +
            "\nfunction tick(){var n=Date.now()/1000;document.querySelectorAll('[data-ts]').forEach(function(e){var s=n-(+e.getAttribute('data-ts'));var l=e.getAttribute('data-l');e.textContent=l?fl(l,s):fa(s,e.hasAttribute('data-q'))});\n\n"
            "var g=document.getElementById('rendered'),gs=g&&g.querySelector('[data-ts]');if(gs)g.classList.toggle('old',n-(+gs.getAttribute('data-ts'))>+g.getAttribute('data-stale'))}\n"
            "tick();setInterval(tick,30000);")
_LACT_JS = ("function lact(){var n=Date.now()/1000;document.querySelectorAll('[data-at]').forEach(function(e){var s=n-(+e.getAttribute('data-at'));if(s<-%d)return;s=Math.max(s,0);var m=Math.floor(s/60),"
            "b=s>%d?'bad':s>=%d?'warn':'ok';e.setAttribute('data-b',b);"
            "e.textContent=e.classList.contains('ir-pill')?e.getAttribute('data-w-'+b):"
            "(function(a){var l=e.getAttribute('data-l');return l?SST(l,{age:a}):a})(m<1?SST('age.span_now'):m<60?SST('age.span_min',{m:m}):m<1440?SST('age.span_hour',{h:Math.floor(m/60),m:m%%60}):SST('age.span_day',{d:Math.floor(m/1440),h:Math.floor(m%%1440/60)}))})}"
            "lact();setInterval(lact,30000);document.addEventListener('stackshot:swapped',lact);") % (int(_lastact.SKEW_S), _lastact.BAND_BAD_S, _lastact.BAND_WARN_S)
_APP_HEAD = _SST_HEAD + ('<link rel="manifest" href="/manifest.webmanifest" crossorigin="use-credentials">'
             f'<link rel="apple-touch-icon" href="{icon_href("apple-touch-icon.png")}">'          # 180 px, opaque (auth/signin.py _APP_ICONS)
             '<meta name="theme-color" content="#fafaf8" media="(prefers-color-scheme: light)">'   # the app's title bar: each theme's --bg
             '<meta name="theme-color" content="#161617" media="(prefers-color-scheme: dark)">'
             "<script>(function(){var m=window.matchMedia?matchMedia('(display-mode: standalone)'):null;"
             "function app(){return !!((m&&m.matches)||window.navigator.standalone===true)}"
             "document.addEventListener('click',function(ev){if(ev.defaultPrevented||ev.button!==0||ev.metaKey||ev.ctrlKey||ev.shiftKey||ev.altKey||!app())return;"
             "var a=ev.target&&ev.target.closest?ev.target.closest('a[href]'):null;if(!a||String(a.target).toLowerCase()!=='_blank'||a.hasAttribute('download'))return;"
             "var u;try{u=new URL(a.href,location.href)}catch(e){return}if(u.origin!==location.origin)return;"
             "ev.preventDefault();location.assign(u.href)});"
             # the search box's form opens its results in a new tab; an app window has none, so a same-origin GET form with target=_blank goes to the window itself, as its link does
             "document.addEventListener('submit',function(ev){var f=ev.target;if(ev.defaultPrevented||!app()||!f||!f.getAttribute||String(f.getAttribute('target')).toLowerCase()!=='_blank'||String(f.getAttribute('method')).toLowerCase()!=='get')return;"
             "var u;try{u=new URL(f.getAttribute('action')||location.href,location.href)}catch(e){return}if(u.origin!==location.origin)return;"
             "u.search=new URLSearchParams(new FormData(f)).toString();ev.preventDefault();location.assign(u.href)})})();</script>")
_APP_HEAD += _ct.HEAD   # the color tool's library (once per page) and the script that applies the stored look, in the head of every page after the theme script, before the page's own style
_RELOAD_JS = ("<script>document.addEventListener('click',function(e){var b=e.target&&e.target.closest?e.target.closest('#reload'):null;"
              "if(b)location.reload()})</script>")
_TOTOP_JS = ("<script>(function(){var b=document.getElementById('totop');if(!b)return;"
             "b.addEventListener('click',function(e){e.preventDefault();window.scrollTo(0,0);history.replaceState(history.state,'',' ')})})();</script>")
# Every fold on every page of the board keeps its open state per browser (localStorage, key `stackshot.fold.<data-fold>`), whichever page it is on: the home page's
# sections (Your move, On agent, Queued for release, Waiting) and the project groups inside them, the item and project pages' sections, the Closed and Projects pages' groups, and the side
# panel's sections (Machines, Runners, Anchor hub, Audit, Projects). A panel section's data-fold is its section id, the same on every page that draws the panel, so one choice holds on all of them.
# The toggle listener is delegated (toggle does not bubble: capture on the document), so a section the in-place update swaps in (_LIVE_JS) keeps recording without a
# re-bind (the same-hash click on a count card is delegated on the document too); the swap itself carries each fold's live open state over to its new node, and a fold the old block did not have gets its stored state through window.stackshotFold (the
# one apply function, defined here). The swap's carry-over must not write: it marks every fold it brings in (`_fs`, the open state the node now has: a node that arrives open fires a toggle in the browser even when the swap changed nothing) and the listener skips the toggle that carries the mark, so a stale tab's live refresh never overwrites a choice another tab stored since. The first pass on load marks every fold the same way (the parser fires a toggle for each fold the page draws open, and that is no choice of the person's). Two kinds (the scope groups inside a section collapsible like the sections): a section fold renders closed and opens on a stored '1'; a scope group
# fold renders open and closes on a stored '0'; a fold never touched has nothing stored and keeps what the page renders. A hash to a line opens every fold around it (its group and its
# section); to a section, the section: the hash stays in the address, and the open is recorded like any other toggle (the listener writes on a programmatic open too).
# The script runs after the panel's markup (panel_tail and the home page put it at the end of the body), so its first pass reaches the panel's folds as well.
_FOLD_GO = asset("fold-go.js")
_FOLD_JS = asset("fold.js").removesuffix("\n").replace("@GO@", _FOLD_GO)
# First paint (a fold whose stored state differs from what the page renders, a section drawn open and stored '0', would paint open and snap shut):
# _FOLD_JS runs at the end of the body, so a fold whose stored state differs from its rendered default painted in the default state
# and snapped a moment later. _FOLD_HEAD sits in the head, next to _THEME_HEAD, on every page that has folds (all of them draw the side panel),
# and watches the parser: a MutationObserver on the document element sees each details.fold as it is inserted (and any inside an
# added subtree) and applies the stored state exactly as _FOLD_JS does, in a microtask, before the browser renders. It stops at
# DOMContentLoaded (after one last pass over the pending records). _FOLD_JS keeps its own pass as a backstop, for a browser without
# MutationObserver. Storage that throws (a private window) leaves the rendered default.
_FOLD_HEAD = ("<script>(function(){if(!window.MutationObserver)return;"
              "function ap(d){var v=null;try{v=localStorage.getItem('stackshot.fold.'+d.getAttribute('data-fold'))}catch(e){}"
              "if(d.open){if(v==='0')d.open=false}else if(v==='1')d.open=true}"
              "function sc(n){if(n.nodeType!==1)return;if(n.matches('details.fold'))ap(n);[].forEach.call(n.querySelectorAll('details.fold'),ap)}"
              "function run(rs){rs.forEach(function(r){[].forEach.call(r.addedNodes,sc)})}"
              "var o=new MutationObserver(run);o.observe(document.documentElement,{childList:true,subtree:true});"
              "document.addEventListener('DOMContentLoaded',function(){run(o.takeRecords());o.disconnect()})})();</script>")
# The header's height: the sticky header (a phone's is not sticky) is as tall as `--hdr` says, which the rows' and sections' scroll margin and a notice that sticks under it read. One copy for home (which swaps its blocks: the
# swap event) and for every other page (panel_tail).
_HDR_JS = ("(function(){var h=document.querySelector('header.top');if(!h)return;function hdr(){document.documentElement.style.setProperty('--hdr',(getComputedStyle(h).position==='sticky'?h.offsetHeight:0)+'px')}"
           "hdr();var hr=0;window.addEventListener('resize',function(){if(hr)return;hr=requestAnimationFrame(function(){hr=0;hdr()})});document.addEventListener('stackshot:swapped',hdr)})();")
# The age on a page that is not home (home's tick does the same for the whole page): the stamp's text redrawn every 30 s from its data-ts and the old class set past data-stale. A page without the line does nothing.
_STAMP_JS = ("<script>(function(){var g=document.getElementById('rendered'),s=g&&g.querySelector('[data-ts]');if(!s)return;"
             + _AGE_FN +
             "function tick(){var d=Date.now()/1000-(+s.getAttribute('data-ts'));s.textContent=fa(d);g.classList.toggle('old',d>+g.getAttribute('data-stale'))}"
             "tick();setInterval(tick,30000)})();</script>")
_AUDIT_GROUPS = {v: k[len("panel.audit.group."):] for k, v in _i18n.EN.items() if k.startswith("panel.audit.group.")}     # an audit group's English name -> its key (audit_overview.GROUPS names, the audit card)
_AUDIT_NOTES = {v: k[len("panel.audit.note."):] for k, v in _i18n.EN.items() if k.startswith("panel.audit.note.")}        # the card's note line, English -> key (audit_overview.NOTE_*)
# The copy button on a command block: the clipboard API on the https board, a hidden textarea where it is missing or where the write is refused. A refusal comes later than the click, and selecting the textarea takes
# the focus, so the focus goes back to what held it (a note the person has gone on to type).
_COPY_JS = ("<script>document.addEventListener('click',function(ev){var b=ev.target.closest&&ev.target.closest('button.copy');if(!b)return;"
            "var p=b.closest('.draft')||b.parentNode,t=p.querySelector('code').textContent;function ok(){b.textContent=SST('js.copied');setTimeout(function(){b.textContent=SST('js.copy')},1500)}"
            "function fb(){var h=document.activeElement,a=document.createElement('textarea');a.value=t;a.setAttribute('readonly','');a.style.position='fixed';a.style.opacity='0';"
            "document.body.appendChild(a);a.select();var d=false;try{d=document.execCommand('copy')}catch(e){}a.remove();if(h&&h!==document.body)h.focus({preventScroll:true});"
            "if(d)ok();else{var c=p.querySelector('code'),g=document.createRange(),n=window.getSelection();g.selectNodeContents(c);n.removeAllRanges();n.addRange(g)}}"      # no copy at all: the text is selected, for the person's own copy
            "if(navigator.clipboard&&window.isSecureContext)navigator.clipboard.writeText(t).then(ok,fb);else fb()});</script>")
_SAID_JS = ("<script>(function(){function o(){var h=location.hash;if(!h||h.indexOf('#said-')!==0)return;var d=document.getElementById(h.slice(1));"
            "if(d&&d.tagName==='DETAILS'){d.open=true;d.scrollIntoView()}}o();addEventListener('hashchange',o)})()</script>")   # the issue's trailer link opens its entry
_THEME_JS = ("<script>(function(){var r=document.documentElement,o=['system','light','dark'];"
             "function show(p){if(o.indexOf(p)<0)p='system';r.setAttribute('data-pref',p);if(p==='system')r.removeAttribute('data-theme');"
             "else r.setAttribute('data-theme',p)}"
             "window.addEventListener('storage',function(e){if(e.key==='" + _THEME_KEY + "')show(e.newValue||'system')})})();</script>")   # no theme button on the board: the choice is made in the sala app's account popup and arrives here through localStorage (same origin)
_PANEL_DOCK_PX = 800   # the one width at which the panel docks (was 960): the CSS media query below and _PANEL_JS's matchMedia both take it from here, so they cannot drift apart. A zoomed desktop window is narrower in CSS px, so 960 was too high; at 800 the pinned main column is 480 px (800 - 2*16 padding - 288 room for the panel), measured usable by tests/phone_width_check.py.
_PANEL_JS = asset("panel.js").removesuffix("\n").replace("__NARROW__", f"{_PANEL_DOCK_PX - 0.02:g}").replace("@ROOT@", PREFIX)   # max-width 799.98px: exactly the complement of min-width:800px, so a fractional width (zoom) is never in neither
# The panel order's script (see the comment above _PANEL_LABELS). All its listeners sit on #panel, which the in-place update never swaps, so the grips of swapped
# sections work without re-binding. A move is made in the page at once and saved with one POST (the next one waits for the one in flight, so the last move wins); a
# refused or failed save leaves the move in the page and says so in the live region. The page's own order is read from the DOM, never from a copy.
_PORDER_JS = asset("panel-order.js").removesuffix("\n").replace("__DEF__", json.dumps(list(_up.PANEL_SECTIONS))).replace("@ROOT@", PREFIX)
# Back after an answer (Back after answering an item should go to where he came from,
# usually the board, not to the item page as the browser's back-forward cache holds it). The answer form submits by script: the POST is a fetch that follows the server's 303 to the item's
# page (?sent=<code>), and the page then location.replace()s itself with that address, so the answer replaces the pre-answer
# entry in history instead of stacking one; Back goes to the page before it. The pressed button's name and value (choice, or
# act) go with the form's fields, url-encoded as the plain form sends them. While the request runs every button of the form
# is disabled; a refusal or no answer shows inline under the buttons with the server's own words, the form left as it was.
# Without script, or a browser without SubmitEvent.submitter, the form is the plain POST and 303 it always was.
# This one script serves every send form of a decision or memo (the item page's form.ianswer and the home rows' form.hanswer, the step forms' note arrow and Done chip included), by one delegated listener, so the home
# page's in-place swap needs no re-binding. The moment Send is pressed: the form is aria-busy (a second press does nothing), its buttons are off, the pressed one is aria-busy (a fill and a cursor, never a ring or a new label, so its width holds)
# and keeps its label, and the card around the form (the home row, else the form) carries data-sending, which dims it. The .aerr line says Sending until the reply. The POST asks for JSON ({sent}, and for a home row {to}, the page the redirect would open);
# on success the page opens there, on any failure the card, the label and the typed text come back as they were and the .aerr line says why.
# No reply at all (no network, 29 s, a 5xx, a reply cut off) may follow a recorded answer: the line says that it may or may not have been recorded, never that nothing was sent (a second send is safe: web/send_once.py).
# The 29 s give-up releases the form but keeps the request open: a save that comes back later is shown as saved, unless a newer send of the item, from a row or the panel, is under way or done. With the pick, the text or the files changed since,
# the page stays where it is and the .aerr line says Sent.
# A late refusal (a code that recorded nothing: stale, closed, toolong, nostep, …) changes nothing here: the may-or-may-not line and the brief's send-under-way marker stay. The codes listed are the "ok" ones of ui/render_parts.py (checked by tests/home_scenario.py).
_ANSWER_JS = "<script>" + asset("answer.js").removesuffix("\n") + "</script>"
_CARDS_JS = SEND_JS + "<script>" + asset("cards.js").removesuffix("\n") + "</script>"
_ABOX_JS = asset("answer-box.js").removesuffix("\n")
# The answer forms on Your move rows. The board is one static page for every viewer, so a row's form carries no token and is drawn hidden; this script asks
# GET /answer-tokens for the tokens of the forms on the page (the item page's own token, one per item, for the signed-in viewer) and shows each form it gets one for. A viewer
# with no token (not signed in, a failed fetch, a script off) keeps the row's "Open to answer" link to the item page. The in-place update swaps the lists: the forms are drawn again
# and shown again from the tokens already fetched. The form is a plain POST to /items/<n>/answer, which answers with a 303 to the item page's own "sent" notice.
# The form's `back` is the page's own path with no row fragment (a fragment scrolled home to the item's new place): the script saves scrollY in sessionStorage as the form is sent and, on the page the 303 lands on (?sent= present, no hash, the saved entry the same path and under 15 s old, used once), scrolls to it again, adding the height the notice takes, and keeps the notice stuck below the header for 8 s so it is seen. The server still follows a fragment in `back` for any other form.
# The keys of every answer, comment and note box (the home rows, the item page, the panel). A desktop (a fine pointer with hover): Enter sends, Shift+Enter is a new line, Ctrl/Cmd+Enter sends too.
# A phone or tablet on its on-screen keyboard (`(pointer: coarse) and (hover: none)`, read at the key, so a dock is followed): Enter is a new line, and only the arrow or Ctrl/Cmd+Enter sends. "Send" presses the form's first
# button[name=act] (the box's arrow: on a step form its note, the Done chip follows it in the markup); a disabled button (a home row before its token arrives, a form already sending, a box with nothing to send) is left alone, and
# requestSubmit(button) goes through the same submit event a click does (the item page's fetch, the home page's token check). A key press that is part of an IME composition (an input method for Chinese, Japanese or Korean:
# isComposing, or keyCode 229 in Safari) neither sends nor breaks a line, and a held key (repeat) sends once. One delegated listener on the document, so the home page's in-place swap needs no re-binding.
# The box says nothing about its keys: no placeholder, no hover title (an instruction is a click-open "?" or left out; tests/composer_text_scenario.py holds the line).
_SENDKEY_JS = "<script>" + asset("send-key.js").removesuffix("\n") + "</script>"
_HOME_JS = asset("home.js").removesuffix("\n")
# The Landed page's script. Clear, Clear all and Undo ask the server (POST /landed/clear, /landed/unclear with Accept: application/json) without leaving the page: a cleared line stays where it is, dimmed, its Clear
# replaced by an Undo that stays until the page is reloaded (a reload draws only what the server holds uncleared); Clear all leaves every line it cleared with its own Undo. The counts on the page follow; the home Landed count is
# the server's (it republishes after each change, and an open home page picks that up). Without JavaScript the forms post as they always did (303 back to the page). The new state is drawn at once, before the reply (no pending word, no ring, so the button never changes width); a failed request puts the rows back and shows the .lerr line. Nothing here inserts HTML: text goes in with
# textContent, and the only nodes made are a form, an input and a button. The relative times redraw every 30 s (ago() says what render.landed_ago says; keep them in step).
_LANDED_JS = asset("landed.js").removesuffix("\n").replace("@AGE@", _AGE_FN)
# A page restored from the back-forward cache is the copy from when it was left: an item page (and a project page) reloads
# instead, so Back always shows the item as it is now. They are served no-store as well; Chrome may still keep a no-store
# page in that cache, so the reload is what holds. The board has its own pageshow handler (_LIVE_JS): it polls the render
# stamp at once and updates in place, with no reload.
_BFCACHE_JS = "<script>window.addEventListener('pageshow',function(e){if(e.persisted)location.reload()})</script>"
# Is this copy of the board current? (a browser may show a cached
# board with nothing saying so.) The server publishes after every write (debounced 5 s) and on its own timer every
# [publish] every_minutes (10) on the dot, so a fresh page is at most one timer period old: past 1.5 periods (15 minutes)
# the "rendered … ago" stamp turns warn-coloured. The page polls /render-stamp (the render time of the home the server
# holds, no-store) every 60 s and whenever the tab comes back (focus, visibility, online, a page restored from the back-forward
# cache); beside that poll it keeps one long poll open (/render-stamp?after=<the newest stamp seen>: the server holds it up to 25 s and answers the moment a draw ends after a write made
# in that server process, then the script asks again at once; hang(), stopped while the tab is hidden, left to the 60 s poll when the server answers at once with the same stamp, as it does
# beyond its cap of held requests); a write by another process is only seen by the 60 s poll. Its answer takes the path of the poll's: seen(). Unreachable (a failed fetch, a non-OK answer, a redirect to a sign-in, anything that is not the stamp) → the
# warn banner, retried every 15 s until it answers; a newer render → the page updates itself in place (ui/static/redraw.js, row by row). A page whose frame differs (a deploy) cannot be drawn into this one: it
# shows the "newer board" banner while a popover is open, a field has focus or text is selected, or an answer form holds a picked card or a typed note, and that check comes before the reload: a refresh already on
# its way when he picks would otherwise reload the page and take the pick and the note with it (tests/decision_pick_check.py).
# The stamp is the draw time and moves with every redraw, changed or not: /render-stamp also answers `v` (the held copy's stackshot-shell and stackshot-blocks metas joined by `|`), and a page whose own metas
# read the same takes the new stamp (quiet()) without fetching the page, since nothing in it would be swapped.
# In place, not a reload (the board "flickers" every few minutes, since every board write
# republishes it): the script fetches the page itself (same URL, uncached; a redirect or a non-OK answer reads as unreachable,
# as the stamp does), parses it, and swaps only the top-level blocks (the stat tiles, Need your call (agents), Machines, Anchor hub,
# the index, the four item sections, by id) whose fingerprint in the stackshot-blocks meta changed; in a block that holds item rows, only the rows that differ. Kept across a swap: what the reader is looking at
# stays where it is, each fold's open state, the live audit line (its own script keeps it current), the focused link, a typed note (ui/static/brief.js puts it in the new row). A row or block waits, and is drawn
# when let go, while it holds the focused box, selected text, an attached file, an open popover or side-panel menu, or a send under way (redraw.js `held`); the others are drawn anyway. The page's own script and style are fingerprinted too (the stackshot-shell
# meta, Board.html): a render whose shell differs (a deploy that changed the page's JS, CSS or frame), a block set that
# differs, or anything that throws falls back to the full reload (scroll position kept, the folds back to their defaults). A fetch that
# still lands on the older copy (a cache in the way) does not loop: that stamp then only gets the banner; so does a fallback
# reload that lands on it.
# The guard before a reload of either live page (the board home and the landing page, web/landing_live.py): busy(root) is true while a popover, a focused field, selected text or an answer form with a picked card or a typed note is in `root`.
_BUSY_JS = asset("busy.js").removesuffix("\n")
_LIVE_JS = asset("live.js").removesuffix("\n")
# The redraw both live pages share (window.ssRedraw): rows are compared and replaced one by one, so a row the reader is working on holds back no other. It runs right after the page's content, before any
# script has changed a row, and notes what the server drew; the live scripts compare the next read against that.
_REDRAW_JS = asset("redraw.js").removesuffix("\n").replace("@BUSY@", _BUSY_JS)
# The audit card (the side panel's Audit section): its name is a link to the Audits page, with the Audit now text link beside it, and under the name the shortlist: each audit group with its number of audits and
# its findings in the last 24 hours (a dash for a group that keeps no findings log, never a zero). The static page carries the card already drawn (Board.audit_line:
# a card that shipped hidden and empty blinked out on every reload; the rows this script draws are the ones the server draws, character for character, tests/phone_width_check.py compares them), hidden only when the audit is not enabled; this script
# redraws it from GET /audit/status on every tick of the reachability poll above (load, every 60 s, focus / visibility /
# online), uncached, building the new text before it swaps it in and leaving it alone when nothing changed. A failed fetch
# keeps what is drawn (the banner above says the server is unreachable); enabled false or a 404 hides the card. Times are drawn
# in the board's zone (data-tz), in the rulebook's "Thu Mar 5th 05:00" form. The button POSTs /audit/now once (no retry),
# is disabled while the request is in flight, while a run is in progress and for the 10 s the "cued" answer shows; the
# server's answer shows next to it for 10 s (202 plain; 409 / 503 / anything else warn; 404 hides the card), then the
# status is fetched again. The Audits page has the same button (#audit-now-page, with its message line #audit-page-msg): this one script drives both, so they post to the same route and share one state.
_AUDIT_JS = asset("audit.js").removesuffix("\n")
# The scripts above are written with @ROOT@ where an address starts, filled in once here.
_AUDIT_JS = _AUDIT_JS.replace("@GK@", json.dumps(_AUDIT_GROUPS)).replace("@NK@", json.dumps(_AUDIT_NOTES))     # the English names of the audit groups and the card's notes, to the keys the script asks the table for
_LIVE_JS = _live.WATCH_JS + "\n" + _LIVE_JS.replace("@BUSY@", _BUSY_JS)
_ANSWER_JS = _ANSWER_JS.replace("@LEFT@", LEFT_JS)
_ANSWER_JS, _HOME_JS, _LANDED_JS, _LIVE_JS, _AUDIT_JS = (x.replace("@ROOTR@", PREFIX.replace("/", "\\/")).replace("@ROOT@", PREFIX) for x in (_ANSWER_JS, _HOME_JS, _LANDED_JS, _LIVE_JS, _AUDIT_JS))
