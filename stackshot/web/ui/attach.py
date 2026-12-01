"""ui/attach.py: the files of a note, on the page: the attachment module in the note box of a home row and of the item page.

The module is the pinned copy shared/attach.js with shared/attach.css (the header of each names the repository and the commit it was copied from; it is never edited here, a later copy replaces both files). It draws the attach button, the chips of what
is attached, the upload of each file and the drag and drop; the page's own part is this file's script (`glue`), which for every `form.ianswer` and `form.hanswer` that holds the page's token:

  - makes one module instance on the form's button row, with the chips under the text box, and gives the module's attach button the page's `.b` class (the module draws it from script, with its own class only), moves the form's own send button(s) into the module's slot, so the row has the one send button of the page and the module draws none (the page's CSS lays the row's items out in the box's one line: paperclip at the left, Send at the right, ui/render.py _ABOX_CSS);
  - uploads to `<item>/files-up/<token>` (routes/memo_files.py `upload_ref`: the module sets no header, so the token is in the path, and its answer is `{ok, name: <id>}`), with the limits of the server (10 MB a file, 4 files a note, 100 MB in all;
    an image over 5 MB is redrawn smaller by the module before it goes up);
  - holds every send button while a file is still going up, counts the attached files as a note (a note of files alone can be sent: the server records it as a comment) and hands the ids to the send (`form._ids()`, read by _ANSWER_JS);
  - sets up a form again after the home page's in-place swap or the token's arrival (`ssAttach.all()`), and removes the document listeners of an instance whose form left the page (the module has no way to unbind them).

The words of the module are the catalog's `js.attach.<the module's key>`. The module reads the page's colors from variables it names (--panel, --border, ...), which `CSS` points at the page's own."""
from __future__ import annotations

import re as _re

from stackshot import paths as _paths


def _read(name: str) -> str:
    try:
        text = (_paths.ROOT / "shared" / name).read_text(encoding="utf-8")
    except OSError:
        return ""
    return _re.sub(r"\A\s*/\*.*?\*/\s*", "", text, count=1, flags=_re.S)    # the source note of the pinned copy stays in the file, not on the page


# the page's variables under the names the module's stylesheet reads, on the forms that hold it
CSS = ("form.ianswer,form.hanswer{--panel:var(--card);--border:var(--line);--muted:var(--mut);--text:var(--fg);--accent:var(--acc);--hover:color-mix(in srgb,var(--fg) 8%,transparent);--faint:var(--mut);--error:var(--warn)}"
       "form[data-attach] .attach-chips{margin-top:8px}form[data-attach] .attach-chips:not(:empty){margin-bottom:0}"
       "form[data-attach] .chip{background:var(--card);border-color:var(--line)}"
       "body.dragging form[data-attach]{outline:2px dashed var(--acc);outline-offset:2px}"
       "form[data-attach] .attach-status{margin-top:6px}"
       # the page's .b rules (hover and active fills, the busy fill, the dark disabled fill) are more specific than the module's own, so they paint the whole 44px button; these put the module's look back
       "form[data-attach] .attach-btn.b{min-height:0;padding:0;border:0;background:none;color:var(--muted)}"
       "@media(hover:hover){form[data-attach] .attach-btn.b:hover:not(:disabled){background:none;color:var(--text)}}"
       "form[data-attach] .attach-btn.b:active:not(:disabled){background:none}"
       "form[data-attach] .attach-btn.b.busy,form[data-attach] .attach-btn.b[aria-busy=true],form[data-attach][aria-busy] .attach-btn.b{background:none}"
       "form[data-attach] .attach-btn.b.busy{color:var(--accent)}"
       # the page's busy ring (.b[aria-busy=true]::before, 12px, bordered, spinning) would replace the module's 30px square behind the icon; the module's geometry goes back and the ring goes
       "form[data-attach] .attach-btn.b[aria-busy=true]::before{width:30px;height:30px;border:0;border-radius:8px;animation:none}"
       "form[data-attach] .attach-btn.b:disabled{opacity:.45;cursor:default}"
       ":root:not([data-theme=light]) form[data-attach] .attach-btn.b.attach-btn:disabled,:root[data-theme=dark] form[data-attach] .attach-btn.b.attach-btn:disabled{opacity:.45;background:none;border:0;color:var(--muted)}")

GLUE = r"""(function(){
if(!window.SalaAttach||!window.fetch||!window.XMLHttpRequest)return;
var MB=1048576,live=[];
function T(k,v){var f='js.attach.'+k.toLowerCase(),r=SST(f,v);return r===f?k:r}
function tok(F){var i=F.querySelector('input[name=token]');return i?i.value:''}
function done(F){return F._att?F._att.getUploads().filter(function(u){return u.name&&!u.uploading&&!u.error}):[]}
function stateful(F){return F.hasAttribute('data-cards')||F.hasAttribute('data-step')}
function upd(F){var A=F._att;if(!A)return;F._up=A.isUploading();F._nf=done(F).length;
if(stateful(F)){if(window.ssCards)ssCards.sync(F)}else if(!F.hasAttribute('aria-busy'))[].forEach.call(F.querySelectorAll('button[type=submit]:not([data-spent])'),function(b){b.disabled=!!F._up})}
function setup(F){
if(F._att)return;var t=tok(F),row=F.querySelector('.abtns-send,.abtns'),box=F.querySelector('.abox'),ta=F.querySelector('textarea');
if(!t||!row||!box||!ta)return;
var chips=document.createElement('div');box.insertAdjacentElement('afterend',chips);
var mine=[],add=document.addEventListener;
document.addEventListener=function(a,b,c){mine.push([a,b,c]);return add.call(document,a,b,c)};
try{F._att=SalaAttach.create(row,{
endpoint:F.getAttribute('action').replace(/\/answer$/,'')+'/files-up/'+encodeURIComponent(t),
fetch:function(u,o){var n=o&&o.body&&o.body.name;return fetch(u+'?name='+encodeURIComponent(n||''),Object.assign({credentials:'same-origin'},o))},
limits:{perFile:10*MB,perImageSource:5*MB,maxFiles:4,totalBytes:100*MB},
t:T,chipsEl:chips,dropTarget:F,
isBusy:function(){return F.hasAttribute('aria-busy')},
onChange:function(){upd(F)},
renderSend:function(slot){[].slice.call(row.children).forEach(function(c){if(c.matches('button[type=submit]'))slot.appendChild(c)})}})}
finally{delete document.addEventListener}
var ab=row.querySelector('.attach-btn');if(ab)ab.classList.add('b');
F._mine=mine;F._ids=function(){return done(F).map(function(u){return u.name}).join(',')};
F.setAttribute('data-attach','');F._att.bindPaste(ta);live.push(F)}
function sweep(){live=live.filter(function(F){if(F.isConnected)return true;(F._mine||[]).forEach(function(m){document.removeEventListener(m[0],m[1],m[2])});return false})}
function all(){[].forEach.call(document.querySelectorAll('form.ianswer,form.hanswer'),setup);sweep()}
document.addEventListener('submit',function(ev){var F=ev.target;if(F&&F._up){ev.preventDefault();ev.stopImmediatePropagation()}},true);
document.addEventListener('stackshot:swapped',all);window.addEventListener('pageshow',all);window.ssAttach={all:all};all()})();"""


def bundle() -> str:
    """The style and the scripts a page with note boxes carries: the module's stylesheet, the page's colors for it, the module, then the glue. Empty when the pinned copy is missing (a box then works without files)."""
    js, css = _read("attach.js"), _read("attach.css")
    if not js or not css:
        return ""
    return f"<style>{css}\n{CSS}</style><script>{js.replace('</', '<\\/')}</script><script>{GLUE}</script>"
