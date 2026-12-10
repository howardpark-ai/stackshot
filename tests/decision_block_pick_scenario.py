"""Scenario test for sending a decision whose options are drawn in a canvas (ui/canvas.py FIT_JS with the card script of the answer forms, run together in node against a stand-in window). The
canvas's page only picks; the send is the item's own answer form, with its own composer. What only a browser shows is tests/decision_block_check.py.

Covers: the panel draws the form with Send off, as every decision form is; the canvas's block is told the form is there; a tap on an option in the canvas checks that option on the form, turns
Send on and tells the draft (a change event); a second tap clears it and Send goes off again; a pick while a send is under way changes nothing; a frame the page does not hold changes nothing;
the message a saved page's own send button posts picks the option and sends nothing. Also what the panel does with the item's home row after a send: marked Sent, drawn again, or reset when refused.

    tests/run-suite decision_block_pick  -> exit 0 / 1"""
import json, os, shutil, subprocess, sys

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _instance, _scratch

if not shutil.which("node"):
    print("skipped: no node"); sys.exit(0)

tmp = _scratch.mkdtemp(prefix="canvaspick-")
_cfg = os.path.join(tmp, "stackshot.toml")
with open(os.path.join(STACK, "stackshot.example.toml"), encoding="utf-8") as src, open(_cfg, "w", encoding="utf-8") as out:
    out.write(_instance.apply(src.read()))
os.environ["STACKSHOT_CONFIG"] = _cfg

from stackshot.web.ui.canvas import FIT_JS
from stackshot.web.ui.render_js import _CARDS_JS

CARDS = _CARDS_JS.rsplit("<script>", 1)[1].rsplit("</script>", 1)[0]      # the card script alone: the send script rides in front of it
WINDOW = r"""
var L={},told=[],changes=0,busy=false;
function Event(t){this.type=t}
function radio(v){return {value:v,checked:false,dispatchEvent:function(e){if(e.type==='change')changes++}}}
var radios=[radio('A · Wait'),radio('B · Ship'),radio('C · Drop')],send={disabled:false};
function checked(){return radios.filter(function(r){return r.checked})[0]||null}
var F={classList:{add:function(){}},hasAttribute:function(a){return a==='aria-busy'&&busy},getAttribute:function(a){return a==='action'?'/items/1/answer':null},
querySelector:function(q){if(q==='input[name=choice]:checked')return checked();if(q==='input[name=choice]')return radios[0];if(q==='textarea')return {value:''};return q.indexOf('button')===0?send:null},
querySelectorAll:function(q){return q==='input[name=choice]'?radios:q==='button[name=act]'?[send]:[]}};
var src={postMessage:function(m){told.push(m)}};
var frame={contentWindow:src,closest:function(){return {querySelectorAll:function(){return [F]}}}};
var window=globalThis;window.addEventListener=function(n,f){(L[n]=L[n]||[]).push(f)};
function getComputedStyle(){return {getPropertyValue:function(){return ' #c60'}}}
var document={addEventListener:function(){},documentElement:{getAttribute:function(){return ''}},
querySelectorAll:function(q){return q==='.bcanvas>iframe'?[frame]:q.indexOf('form[data-cards]')===0?[F]:[]}};
"""
RUN = r"""
function post(data,from){L.message.forEach(function(f){f({source:from||src,data:data})})}
function state(){var c=checked();return {pick:c?c.value:'',off:send.disabled,changes:changes}}
var out={drawn:state()};
post({canvasDecisionHello:{item:'1'}});out.hello=told[told.length-1];
post({canvasPick:{item:'1',choice:'Ship'}});out.picked=state();out.echo=told[told.length-1];out.mark=F._cvPick;
post({canvasPick:{item:'1',choice:''}});out.cleared=state();out.unmark=F._cvPick;
post({canvasPick:{item:'1',choice:'Drop'}},{postMessage:function(){}});out.stranger=state();
busy=true;post({canvasPick:{item:'1',choice:'Drop'}});out.busy=state();
busy=false;post({canvasDecision:{item:'1',choice:'Wait',text:'x'}});out.old=state();
console.log(JSON.stringify(out));
"""

FAILS: list[str] = []


def check(name, cond, got=None):
    print(("ok   " if cond else "FAIL ") + name + ("" if cond else f"  got: {got!r}"))
    if not cond: FAILS.append(name)


p = subprocess.run(["node", "-e", "\n".join((WINDOW, CARDS, FIT_JS, RUN))], capture_output=True, text=True, timeout=60)
check("the scripts run", p.returncode == 0, p.stderr[-900:])
o = json.loads(p.stdout) if p.returncode == 0 else {}
if o:
    check("a drawn decision form has Send off until something is picked", o["drawn"] == {"pick": "", "off": True, "changes": 0}, o["drawn"])
    told = (o.get("hello") or {}).get("canvasDecisionForm") or {}
    check("the block is told the form is there, with the board's own selection color", told.get("has") is True and told.get("accent") == "#c60" and told.get("pick") == "", told)
    check("a tap in the canvas picks that option on the form and turns its Send on", o["picked"] == {"pick": "B · Ship", "off": False, "changes": 1}, o["picked"])
    check("the form keeps which option the canvas picked, so its send is logged as one from the canvas (ui/send_js.py)", o.get("mark") == "B · Ship" and o.get("unmark") == "", (o.get("mark"), o.get("unmark")))
    check("the block is told which option the form holds", ((o.get("echo") or {}).get("canvasDecisionForm") or {}).get("pick") == "B · Ship", o.get("echo"))
    check("a second tap clears the pick and Send goes off", o["cleared"] == {"pick": "", "off": True, "changes": 2}, o["cleared"])
    check("a window the page does not frame picks nothing", o["stranger"]["pick"] == "", o["stranger"])
    check("a pick while a send is under way changes nothing", o["busy"]["pick"] == "" and o["busy"]["changes"] == 2, o["busy"])
    check("a saved page's own send message only picks the option", o["old"] == {"pick": "A · Wait", "off": False, "changes": 3}, o["old"])

from stackshot.web.ui.brief_assets import JS as PANEL

# what the panel does with the item's home row once the server has answered a send (brief_assets.py answered)
ANSWERED_FN = "function answered(" + PANEL.split("function answered(", 1)[1].split("\nfunction yours(", 1)[0]
ROW = r"""
var calls=[],ANSWERED,SENDING={},cur=null,reply='1',asks=false,window={dispatchEvent:function(){}};
function Event(){}
function $(q){return q==='.bsent'?{getAttribute:function(){return reply},textContent:'said'}:null}
function load(){return {then:function(f){f({})}}}
function entry(){return {}}
function form(){return asks?{}:null}
function rowFor(){return {}}
function rowAgain(){calls.push('again')}
function rowSent(){calls.push('sent')}
function rowReset(){calls.push('reset')}
function page(k){return k}
function noticeOf(){return ''}
function save(){}function guard(){}function lockAll(){}function failure(){}function rowNote(){}
"""
CASES = r"""
function run(r,a){reply=r;asks=a;calls=[];ANSWERED={};answered('a1','ok',{rec:['ok'],quiet:[],c:'',t:'',l:''});return {calls:calls,answered:!!ANSWERED.a1}}
console.log(JSON.stringify({done:run('1',false),still:run('1',true),refused:run('0',true)}));
"""
r = subprocess.run(["node", "-e", "\n".join((ROW, ANSWERED_FN, CASES))], capture_output=True, text=True, timeout=60)
check("the panel's after-send script runs", r.returncode == 0, r.stderr[-900:])
a = json.loads(r.stdout) if r.returncode == 0 else {}
if a:
    check("a recorded send marks the home row Sent and cannot be sent again", a["done"] == {"calls": ["sent"], "answered": True}, a["done"])
    check("a recorded send on an item that still asks draws its row again", a["still"] == {"calls": ["again"], "answered": False}, a["still"])
    check("a refused send resets a row that was already marked", a["refused"] == {"calls": ["reset"], "answered": False}, a["refused"])

from stackshot.service import decision_block as D

block = D.injection({"words": {"closed": "x"}, "items": {}}).split("<script", 1)[1].split(">", 1)[1].rsplit("</script>", 1)[0]
q = subprocess.run(["node", "-e", "new Function(require('fs').readFileSync(0,'utf8'))"], input=block, capture_output=True, text=True, timeout=60)
check("the script a canvas page is served with parses", q.returncode == 0, q.stderr[-900:])

print(f"{len(FAILS)} failed" if FAILS else "all ok")
sys.exit(1 if FAILS else 0)
