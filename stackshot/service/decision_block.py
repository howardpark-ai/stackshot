"""decision_block.py: a decision block in a canvas page (docs/canvas.md): the part of a page that decides one item. Pure functions over the page's text: no store, no config, no network.

A page marks a block with `data-decision="<item number>"` on any element and, inside it, each option with `data-option="<the option's label>"` on its own element (the label is the item's stored one, so
the board can match a pick to the item's option). Whatever else the element holds is the page's own words: the question, the recommendation, each option's text. A page may hold several blocks, each
naming its own item, so the data repeats; this stage gives life to the first block that names the page's own item.

    blocks(page)                        [{"item": "<digits>" or "", "options": [label, ...]}, ...] in page order
    live(page, key)                     the first block that names item `key` and holds an option, else None
    stored_labels(block, stored)        the item's stored label for each option of a block, in its order: what the script is handed, so it compares nothing itself
    notices(page, key, labels)          what to tell the writer of a page with blocks (never a refusal): a block for another item, more than one block, a block with no option, labels that differ from the item's
    flat(label)                         a label as it is compared: tags out, entities decoded, quotes plain, case folded, spaces collapsed
    injection(config)                   the markup a served page is given where it has a live block: the styles and the script that make its options selectable and add the memo box with its up-arrow send

The page's frame can reach nothing of the board. A pick selects an option in the page and nothing else is kept; the up-arrow tells the window that holds the frame (`postMessage`), which sends the item's
own answer form (ui/canvas.py FIT_JS), so the answer is recorded by the one answer route like a pick from the item's page. Stdlib only."""
from __future__ import annotations

import html
import json
import re
from html.parser import HTMLParser

from stackshot.core import canvas_words as _cw
from stackshot.core import board_names as _bd
from stackshot.github import ghsync as _gh

_VOID = frozenset(("area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"))
_ITEM = _gh.NamedRx(r"\s*(?:<B>#)?(\d+)\s*")      # <B>: board or this board's own name (ghsync.id_word), so a name, the word board or a bare number all read as the item
_LETTER = re.compile(r"^[A-Z] · ")      # the letter a lettered option's posted value carries (service/answer.py: web/answers.py _split_letter)


def flat(label: str) -> str:
    """A label as it is compared with another: the words of `canvas_words.plain`, so a label written in markdown or with an entity equals its plain form."""
    return _cw.plain(str(label or ""))


class _Blocks(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.found: list[dict] = []
        self._open: list | None = None      # [tag, depth of that tag inside the block] while inside one

    def handle_starttag(self, tag, attrs):
        d = {k: (v or "") for k, v in attrs}
        if self._open is None:
            if "data-decision" in d:
                m = _ITEM.fullmatch(d["data-decision"])
                self.found.append({"item": m.group(1) if m else "", "options": []})
                if tag not in _VOID:
                    self._open = [tag, 1]
            return
        if tag == self._open[0] and tag not in _VOID:
            self._open[1] += 1
        if "data-option" in d and d["data-option"].strip():
            self.found[-1]["options"].append(d["data-option"].strip())

    def handle_startendtag(self, tag, attrs):
        d = {k: (v or "") for k, v in attrs}
        if self._open is not None and "data-option" in d and d["data-option"].strip():
            self.found[-1]["options"].append(d["data-option"].strip())
        elif self._open is None and "data-decision" in d:
            m = _ITEM.fullmatch(d["data-decision"])
            self.found.append({"item": m.group(1) if m else "", "options": []})

    def handle_endtag(self, tag):
        if self._open is not None and tag == self._open[0]:
            self._open[1] -= 1
            if not self._open[1]:
                self._open = None


_HIDDEN = re.compile(r"<!--.*?(?:-->|\Z)|<(script|style|template|textarea)\b.*?(?:</\1\s*>|\Z)", re.S | re.I)


def blocks(page: str) -> list[dict]:
    """The decision blocks of a page, in page order; a block names its item by digits ("" when it names none that reads as a number) and lists its options' labels."""
    p = _Blocks()
    p.feed(_HIDDEN.sub("", page))
    p.close()
    return p.found


def live(page: str, key: str) -> dict | None:
    """The first block that names item `key` (its number as a string) and holds at least one option; None when there is none."""
    return next((b for b in blocks(page) if b["item"] == str(key) and b["options"]), None)


def stored_labels(block: dict, stored: list[str]) -> list[str]:
    """The item's stored label for each option of `block`, in the block's order ("" for an option the item does not store). This is the one place a page's label meets a stored one (`flat`); the script is
    handed the result and selects by it, with no comparison of its own."""
    by: dict[str, str] = {}
    for x in stored:
        by.setdefault(flat(x), x)
    return [by.get(flat(o), "") for o in block["options"]]


def notices(page: str, key: str, labels: list[str] | None) -> list[str]:
    """What to tell the writer of a page that holds decision blocks, one sentence each; none for a page with no block. `key` is the number of the item the page is for, `labels` the item's stored option
    labels (None or empty: the item has none to compare with)."""
    found = blocks(page)
    out: list[str] = []
    if not found:
        return out
    mine = [b for b in found if b["item"] == str(key)]
    if not mine:
        names = ", ".join(sorted({b["item"] or "no item" for b in found}))
        out.append(f"the decision block names {names}, not this page's item {key}: only a block for the page's own item decides in this stage")
        return out
    if len(found) > 1:
        out.append("the page holds more than one decision block: in this stage only the first block for the page's own item decides, the others are drawn as plain text")
    b = next((x for x in mine if x["options"]), None)
    if b is None:
        out.append('the decision block holds no option: mark each option with data-option="<the option\'s label>"')
        return out
    if labels:
        have, want = {flat(x) for x in b["options"]}, {flat(x) for x in labels}
        gone = [x for x in labels if flat(x) not in have]
        extra = [x for x in b["options"] if flat(x) not in want]
        if gone:
            out.append("the decision block has no option for " + ", ".join(f'"{x}"' for x in gone) + ": the item stores it, so a reader of the page could not pick it")
        if extra:
            out.append("the decision block's " + ", ".join(f'"{x}"' for x in extra) + " is not an option the item stores: a pick of it would not be recorded")
    return out


# ---- what a served page is given
STYLE = """<style data-canvas-decision>
[data-option]{cursor:pointer;-webkit-tap-highlight-color:transparent}
[data-option][data-selected]{outline:3px solid currentColor;outline-offset:2px}
[data-option]:focus-visible{outline:2px solid currentColor;outline-offset:2px}
[data-decision][data-locked] [data-option]{cursor:default}
.cvd-box{display:flex;align-items:flex-end;gap:6px;box-sizing:border-box;width:100%;margin:12px 0 0;padding:4px 4px 4px 10px;border:1px solid GrayText;border-radius:10px;background:Canvas;color:CanvasText}
.cvd-box textarea{flex:1 1 auto;min-width:0;box-sizing:border-box;margin:0;padding:6px 0;border:0;outline:0;resize:none;background:transparent;color:inherit;font:inherit;line-height:20px;height:34px;min-height:34px;max-height:134px;field-sizing:content}
.cvd-box:focus-within{outline:2px solid currentColor;outline-offset:1px}
.cvd-box button{flex:none;display:inline-flex;align-items:center;justify-content:center;box-sizing:border-box;margin:0;padding:0;border:0;font:inherit;cursor:pointer}
.cvd-send{width:34px;height:34px;border-radius:50%;background:CanvasText;color:Canvas;font-size:18px;line-height:1;font-weight:700}
.cvd-send:disabled{opacity:.35;cursor:default}
.cvd-send[aria-busy=true]{opacity:.6}
.cvd-q{width:28px;height:34px;background:transparent;color:inherit;opacity:.7;border-radius:6px;font-size:14px;font-weight:600}
@media(pointer:coarse){.cvd-send{width:44px;height:44px}.cvd-q{width:44px;height:44px}.cvd-box textarea{height:44px;min-height:44px;padding:12px 0}}
.cvd-state{margin:10px 0 0;font-size:14px}
</style>"""
_SCRIPT = r"""<script data-canvas-decision data-c="__CFG__">
(function(){
var C=JSON.parse(document.currentScript.getAttribute('data-c')),W=C.words,live={};
function mk(t,c,x){var e=document.createElement(t);if(c)e.className=c;if(x)e.textContent=x;return e}
function start(){
var seen={};
[].forEach.call(document.querySelectorAll('[data-decision]'),function(blk){
var m=/^\s*(?:__B__#)?(\d+)\s*$/.exec(blk.getAttribute('data-decision')||''),key=m&&m[1],st=key&&C.items[key];
if(!st||seen[key]||blk.closest('script,style,template,textarea')||(blk.parentElement&&blk.parentElement.closest('[data-decision]')))return;
var opts=[].filter.call(blk.querySelectorAll('[data-option]'),function(o){return o.getAttribute('data-option').trim()});
if(!opts.length)return;seen[key]=1;if(opts.length!==st.labels.length)return;live[key]=blk;
var pick=null,box,ta,send,note,got=false;
blk.setAttribute('role','radiogroup');
function paint(){opts.forEach(function(o){var on=o===pick;if(on)o.setAttribute('data-selected','');else o.removeAttribute('data-selected');o.setAttribute('aria-checked',on?'true':'false')});if(send)send.disabled=!pick||send.hasAttribute('aria-busy')}
function say(t,alert){if(!note){note=mk('p','cvd-state');blk.appendChild(note)}note.setAttribute('role',alert?'alert':'status');note.textContent=t}
function lock(){blk.setAttribute('data-locked','');opts.forEach(function(o){o.setAttribute('aria-disabled','true');o.tabIndex=-1});if(box){box.remove();box=null}}
opts.forEach(function(o){o.setAttribute('role','radio');o.tabIndex=0;
function toggle(){if(!box||blk.hasAttribute('data-locked')||(send&&send.hasAttribute('aria-busy')))return;pick=pick===o?null:o;paint()}
o.addEventListener('click',function(e){if(e.target.closest&&e.target.closest('a'))return;toggle()});
o.addEventListener('keydown',function(e){if(e.key==='Enter'||e.key===' '){e.preventDefault();toggle()}})});
if(!st.open){lock();if(st.chosen>=0&&opts[st.chosen]){pick=opts[st.chosen];paint()}say(W.closed);return}
function mkbox(){box=mk('div','cvd-box');box.setAttribute('role','group');
ta=mk('textarea');ta.rows=1;ta.maxLength=4000;ta.setAttribute('aria-label',W.memo);
send=mk('button','cvd-send','↑');send.type='button';send.disabled=true;send.setAttribute('aria-label',W.send);
var q=mk('button','cvd-q','?');q.type='button';q.setAttribute('aria-label',W.help);q.setAttribute('data-tip',W.tip);q.tabIndex=0;
box.appendChild(ta);box.appendChild(q);box.appendChild(send);blk.appendChild(box);
send.addEventListener('click',go);
ta.addEventListener('keydown',function(e){if(e.key==='Enter'&&(e.ctrlKey||e.metaKey)){e.preventDefault();go()}});paint()}
function go(){if(!pick||send.hasAttribute('aria-busy'))return;send.setAttribute('aria-busy','true');send.disabled=true;ta.readOnly=true;
if(note){note.remove();note=null}
blk._t=setTimeout(function(){free();say(W.failed,true)},20000);
parent.postMessage({canvasDecision:{item:key,choice:st.labels[opts.indexOf(pick)],text:ta.value}},'*')}
function free(){clearTimeout(blk._t);send.removeAttribute('aria-busy');ta.readOnly=false;paint()}
blk._done=function(ok){if(ok){clearTimeout(blk._t);lock();say(W.sent)}else{free();say(W.failed,true)}};
blk._form=function(has){if(got)return;got=true;clearInterval(blk._h);if(has)mkbox();else lock()};
var tries=0;function hello(){parent.postMessage({canvasDecisionHello:{item:key}},'*')}
blk._h=setInterval(function(){if(got||++tries>12)return clearInterval(blk._h);hello()},500);hello();
paint()})}
window.addEventListener('message',function(e){if(e.source!==parent||!e.data||typeof e.data!=='object')return;var d=e.data.canvasDecided,f=e.data.canvasDecisionForm;
if(d&&typeof d==='object'){var b=live[String(d.item)];if(b&&b._done)b._done(!!d.ok)}
if(f&&typeof f==='object'){var c=live[String(f.item)];if(c&&c._form)c._form(!!f.has)}});
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',start);else start();
})();
</script>"""


def injection(config: dict) -> str:
    """The styles and the script a page with a live block is served with. `config` is {"words": {memo, send, help, tip, sent, failed, closed}, "items": {"<item number>": {"open": bool, "chosen": int, "labels": [str]}}}:
    the words are in the board's language; `labels` is the item's stored label for each option of the live block (stored_labels), in the block's order, which the page sends instead of its own words; `chosen` is the
    place of the recorded option in the block (-1 for none). An item that is not open (decided, closed, or no longer asking) leaves its block read-only with the option that was recorded marked. An open block shows
    its memo box and arrow only once the window that frames it says the item's answer form is there for this viewer."""
    cfg = html.escape(json.dumps(config, ensure_ascii=False, separators=(",", ":")), quote=True)
    return STYLE + _SCRIPT.replace("__B__", _bd.id_word()).replace("__CFG__", cfg)


def chosen_label(choice: str) -> str:
    """The label of a recorded choice: a lettered one ("B · Ship") without its letter."""
    return _LETTER.sub("", str(choice or "").strip())
