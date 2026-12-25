"""The page CSS of ui/render.py: the stylesheet pieces that are plain text (the main sheet, built in Board._css, and the pieces it appends).
render.py imports every name below back, so `render._BTN_CSS` and the rest keep working."""
from stackshot.web.ui import canvas as _ui_canvas   # CARRIED_CSS, the canvases' own rules, closes _CARDS_CSS

_ISTRIP_CSS = '.ilayout{grid-template-columns:minmax(0,1fr)}.imain,.iside{grid-column:1;grid-row:auto}.imain{display:contents}.imain>*{order:2}.imain>.istat,.imain>.iask,.imain>.ianswer,.imain>.iwait,.imain>.ioutcome{order:0}.iside{order:1}.istep .istepbody{margin-top:4px}.istep .cmd{margin:6px 0 2px}.iside{margin:0 0 16px;padding-top:10px;border-top:1px solid var(--line);border-bottom:1px solid var(--line)}.iside dl.sgrp{display:grid;grid-template-columns:7.5em minmax(0,1fr);column-gap:12px;row-gap:8px;align-items:baseline;padding:10px 0}.iside dl.sgrp:first-child{padding-top:0}.iside dt,.iside dd{margin:0}'

# The answer box, one row like sala's composer: the paperclip at the left, the text in the middle, the Send arrow at the right, the three at the bottom edge of the row so they stay there as the text grows.
# The box is drawn by the server (_abox: the textarea, then `inner`, the form's button row, which the page's CSS flattens into the box's own row, so the module's paperclip (ui/attach.py) and the Send button
# are the box's items); the border, fill and focus ring are the box's. The text is one line at rest, grows with what is typed (field-sizing: content, the script's fit where a browser has none) up to
# _ABOX_MAX_VH percent of the viewport's height, then scrolls inside. A form still works without script: the textarea has its name and the buttons post, only the growing (in a browser with no field-sizing) is then off.
_ABOX_MAX_VH = 40
# The button set: every button on every page is the one class `.b`, in two levels.
#   SECONDARY (plain `.b`): a 1 px outline in --ibd (3:1 on the page and the card in both themes), no fill, text at full strength (--fg), 13 px, 32 px tall (44 px on a coarse pointer, ui/kit.py), 8 px corners.
#   Hover (a pointer that can hover only, so a tap on a phone leaves nothing stuck): a light fill (--fg at 6%) and the outline to --fg, a .warn edge kept. Pressed: --fg at 12%. Disabled: 45% opacity in the light theme; in the dark one a flat fill (--dis-bg) with its text (--dis-fg) at full opacity.
#   MAIN (`.b.main`): the composer's Send, one per form: a solid --acc fill with the --on-acc label (4.5:1 or more in both themes; tests/ui_guards_scenario.py (its button_set part) computes it from these tokens). Hover and pressed darken (light) or lighten (dark) the fill
#   toward --fg; busy keeps the fill; disabled is the same fill at 50% in the light theme (a flat --dis-bg fill in the dark one), still visible.
# --acc is the one accent of the board: --orange (#ad4608 light, #f0a06a dark), the one orange of every page; --acc, --call (the "your call" markers), --t-you (ui/kit.py) and the tints --t-you-bg and --selbg all read it, none repeats the hex. The main button, the text links, the focus rings and the selected card read --acc. Status colours keep their own tokens (--run the status blue of running and live, --warn the amber, --p1, --ok). tests/ui_guards_scenario.py (its orange part) fails on any other orange.
# No button is told from another by a colour other than the main one: a destructive action is told by its wording, and red (--p1) is held for state words, never a button.
# Modifiers: .on a pressed state (aria-pressed: the outline and a light tint turn --acc), .warn a warn-colored edge, .busy a request in flight, .ico a square icon button of the title bar.
#   DONE (`.b.done`): a step form's Done chip, the same solid --acc fill and --on-acc label as the main one (the orange it had until 9b9ad3b3 made it a plain .b), hover, pressed and busy as the main's; it is no composer's Send, so the one-main-per-form rule does not count it.
# The option cards (the answer box), the tags, the filter chips and the round .fab / #totop pair keep their own looks, styled beside them.
_BTN_CSS = """
.b{font:inherit;font-size:13px;line-height:1.2;min-height:32px;padding:5px 12px;border:1px solid var(--ibd,var(--mut));border-radius:8px;background:transparent;color:var(--fg);font-weight:400;display:inline-flex;align-items:center;justify-content:center;gap:6px;max-width:100%;cursor:pointer;text-align:left;text-decoration:none;transition:background-color .12s,border-color .12s,color .12s}
.bback{margin:0 0 8px}.bback .b{max-width:100%;white-space:nowrap;text-decoration:none}
.b:hover{text-decoration:none}.b:focus-visible{outline:2px solid var(--acc);outline-offset:2px}.b:disabled{opacity:.45;cursor:default}
@media(hover:hover){.b:hover:not(:disabled){color:var(--fg);border-color:var(--fg);background:color-mix(in srgb,var(--fg) 6%,transparent)}.b.warn:hover:not(:disabled){border-color:var(--warn)}}
.b:active:not(:disabled){background:color-mix(in srgb,var(--fg) 12%,transparent)}
.b.on{border-color:var(--acc);color:var(--fg);background:color-mix(in srgb,var(--acc) 12%,transparent);opacity:1;cursor:default}
.b.warn{border-color:var(--warn)}.b .badge{margin:0}
.b.ico{width:32px;height:32px;min-width:0;padding:0}
.b.ico.iorig{flex:none;width:28px;height:28px;min-height:0;border:0;color:var(--mut)}.b.ico.iorig[aria-pressed=true]{color:var(--acc);background:color-mix(in srgb,var(--acc) 16%,transparent)}
@media(pointer:coarse){.b.ico.iorig{width:44px;height:44px}}
.ihead{position:sticky;top:var(--bhd,var(--hdr,0px));z-index:8;display:flex;align-items:flex-start;gap:8px;background:var(--bg);margin-top:-6px;padding:6px 0 8px}.ihead>h1{flex:1 1 auto;min-width:0}main.itempage .ihead>h1{margin:0}
.b.busy,.b[aria-busy=true],form[aria-busy] .b{background:color-mix(in srgb,var(--fg) 6%,var(--bg));opacity:1;cursor:progress}
.b.main{background:var(--acc);border-color:var(--acc);color:var(--on-acc);font-weight:600}.b.main:disabled{opacity:.5}
form.hanswer button[name=act]:disabled,form.ianswer button[name=act]:disabled{pointer-events:none}
@media(hover:hover){.b.main:hover:not(:disabled){background:color-mix(in srgb,var(--fg) 14%,var(--acc));border-color:color-mix(in srgb,var(--fg) 14%,var(--acc));color:var(--on-acc)}}
.b.main:active:not(:disabled){background:color-mix(in srgb,var(--fg) 24%,var(--acc));border-color:color-mix(in srgb,var(--fg) 24%,var(--acc));color:var(--on-acc)}
.b.main.busy,.b.main[aria-busy=true],form[aria-busy] .b.main{background:var(--acc);border-color:var(--acc);color:var(--on-acc);opacity:.75}
.b.done{background:var(--acc);border-color:var(--acc);color:var(--on-acc);font-weight:600}
@media(hover:hover){.b.done:hover:not(:disabled){background:color-mix(in srgb,var(--fg) 14%,var(--acc));border-color:color-mix(in srgb,var(--fg) 14%,var(--acc));color:var(--on-acc)}}
.b.done:active:not(:disabled){background:color-mix(in srgb,var(--fg) 24%,var(--acc));border-color:color-mix(in srgb,var(--fg) 24%,var(--acc));color:var(--on-acc)}
.b.done.busy,.b.done[aria-busy=true],form[aria-busy] .b.done{background:var(--acc);border-color:var(--acc);color:var(--on-acc);opacity:.75}
[data-sending]{opacity:.6;pointer-events:none;transition:opacity .12s}
"""
# The panel order's style: the grip at the right end of a section's header (28 px, 36 on a coarse pointer, laid over the section's top padding, --pt, so the header's height stays the title's),
# the drop line (--acc, the orange accent), the move menu and the live region (visually hidden).
_PORDER_CSS = """
#panel>section>details.fold>summary{padding-right:34px}
.pgrip{position:absolute;top:calc(var(--pt,14px) - 6px);right:0;display:inline-flex;align-items:center;justify-content:center;width:28px;height:28px;margin:0;padding:0;border:1px solid transparent;border-radius:6px;background:transparent;color:var(--mut);cursor:grab;touch-action:none;-webkit-tap-highlight-color:transparent}
.pgrip:hover{color:var(--fg);border-color:var(--line)}.pgrip:focus-visible{outline:2px solid var(--acc);outline-offset:1px;color:var(--fg)}.pgrip[aria-expanded=true]{color:var(--acc);border-color:var(--acc)}
@media(pointer:coarse){.pgrip{width:36px;height:36px;top:calc(var(--pt,14px) - 10px)}#panel>section>details.fold>summary{padding-right:42px}}
body.pdrag,body.pdrag *{cursor:grabbing!important;user-select:none;-webkit-user-select:none}#panel section.pdragging{opacity:.45}
#panel-drop{position:absolute;left:16px;right:16px;height:3px;margin-top:-2px;border-radius:2px;background:var(--acc);pointer-events:none;z-index:3;box-shadow:0 0 0 1px color-mix(in srgb,var(--acc) 35%,transparent)}
.pmenu{position:absolute;z-index:4;right:16px;min-width:176px;padding:4px;background:var(--card);border:1px solid var(--line);border-radius:8px;box-shadow:0 6px 24px rgba(0,0,0,.22);display:flex;flex-direction:column}.pmenu[hidden]{display:none}
.pmi{font:inherit;font-size:13px;text-align:left;padding:8px 10px;min-height:36px;border:0;border-radius:6px;background:transparent;color:var(--fg);cursor:pointer}
.pmi:hover:not(:disabled){background:color-mix(in srgb,var(--acc) 14%,var(--card))}.pmi:focus-visible{outline:2px solid var(--acc);outline-offset:-2px;background:color-mix(in srgb,var(--acc) 14%,var(--card))}.pmi:disabled{opacity:.45;cursor:default}
.pvh{position:absolute;width:1px;height:1px;margin:-1px;padding:0;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap;border:0}
"""

_ABOX_CSS = """
textarea::placeholder{color:var(--iph);opacity:1}
/* the composer, one look for a home row's form.hanswer and the item page's and panel's form.ianswer, and one row: [paperclip] [text, flex 1] [Send], aligned to the bottom (the module's host, .abtns, is display:contents, so its paperclip and Send are the box's own items) */
form.hanswer .abox,form.ianswer .abox{position:relative;margin-top:8px;display:flex;align-items:flex-end;gap:8px;box-sizing:border-box;padding:8px;background:var(--ifill);border:1px solid var(--ibd);border-radius:8px}
form.hanswer .abox:focus-within,form.ianswer .abox:focus-within{outline:2px solid var(--acc);outline-offset:1px}
form.hanswer .abox textarea,form.ianswer .abox textarea{flex:1;min-width:0;width:auto;min-height:0;margin:0;padding:4px 0;line-height:22px;background:transparent;border:0;border-radius:0;outline:0;resize:none;field-sizing:content;max-height:__MVH__vh;max-height:__MVH__dvh;overflow-y:auto}
form.hanswer .abox .abtns,form.hanswer .abox .abtns-send,form.ianswer .abox .abtns,form.ianswer .abox .abtns-send{display:contents}
.abox .attach-btn{order:-1}.abox .attach-send{display:contents}
.abox .sendbtn{order:1;position:relative;flex:none;width:30px;height:30px;min-height:0;padding:0;border-radius:8px}
.abox .sendbtn::after{content:"";position:absolute;inset:-7px}
.abox .sendbtn svg{display:block;flex:none}.abox .sendbtn[aria-busy=true] svg{display:none}
/* the brief's footer (ui/brief_assets.py) pads itself, so its box takes no margin of its own; on the item page the label before the box is not drawn, and the box keeps the gap above it */
.bitem form.ianswer label+.abox{margin-top:0}
/* a field's name for a screen reader, not drawn: the composer has no helper text, no placeholder and no label (an instruction is a click-open "?" or nothing) */
form.hanswer .avh,form.ianswer .avh{position:absolute;width:1px;height:1px;margin:-1px;padding:0;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap;border:0}
/* a step form: the step's chip (and its ?) sits at the LEFT of the box in the box's row, bottom-aligned with it, and the box is shortened to make room (it follows the box in the markup, so the box's Send is the form's first act button).
   A grid: the chip is column 1 and the box column 2 of row 1; the error line and the file chips take a full row under. Only where the form is under 300 px wide would the input be too narrow (a phone's form is about 318 px at 390 px wide, with the input about 40% of it, and the panel's default about 528 px, both keep the chip at the left), so the chip stacks above-left of the box instead. */
form[data-step]{display:grid;grid-template-columns:auto minmax(0,1fr);align-items:end;column-gap:8px;container-type:inline-size}
form[data-step]>*{grid-column:1/-1}
form[data-step]>.abox{grid-column:2;grid-row:1}
form[data-step]>.astepdone{grid-column:1;grid-row:1;align-self:stretch}
/* the side button of a composer row (the step's chip, a decision's Send): a plain .b of normal height (32 px, 44 on a coarse pointer, as the copy button and the chips), centred on the row (the holder spans the box's height), its label never wrapping */
.aside{display:flex;align-items:center;gap:4px;margin-top:8px;flex:none}
.aside>.b{white-space:nowrap;flex:none}
/* a decision form: [Send] [box] in one row (.alead) under the cards, the chip after the box in the markup (so the box's arrow stays the form's first act button) and drawn at its left, stacked the same way under 300 px as the step form's */
form.hanswer{container-type:inline-size}
.alead{display:flex;align-items:stretch;gap:8px}.alead>.abox{flex:1;min-width:0}.alead>.aside{order:-1}
@container (max-width:299px){form[data-step]>.abox{grid-column:1/-1;grid-row:2}form[data-step]>.astepdone{grid-column:1/-1;grid-row:1;justify-self:start;align-self:start}form.hanswer .alead{flex-direction:column;gap:0}form.hanswer .alead>.aside{align-self:flex-start}}
""".replace("__MVH__", str(_ABOX_MAX_VH))
_MFILES_CSS = ".mfiles{margin-top:4px}.mfile{margin-right:10px;display:inline-block}.mimg img{display:block;max-height:160px;max-width:min(100%,320px);border:1px solid var(--line);border-radius:6px}"      # the files under a note in the History (Board.files_html)
# The answer box's option cards (board answer box rebuilt on the root UI only, from the approved mockup v3). One card per option, a radio input styled as a card, so the form posts the same
# `choice` field and works with the script off: the card shows the option's label and its whole text; a question with three or more options letters them A, B, C and posts
# "B · <label>" (the server keeps the letter beside the label); two options carry no letters. The signals have a channel each: selection = filled circle + 2 px accent border + tint;
# recommendation = the "recommended" badge only. One Send is the only way to send; the script (_CARDS_JS) greys it, with the hint beside it, until a card is picked or the note has text,
# and lets a second tap on the picked card clear it.
_CARDS_CSS = """
:root{--selbg:color-mix(in srgb,var(--orange) 8%,var(--card));--keybg:#f1f0ec}
@media(prefers-color-scheme:dark){:root:not([data-theme=light]){--keybg:#2a2a2d}}:root[data-theme=dark]{--keybg:#2a2a2d}
.acards{display:grid;gap:8px;margin:4px 0 0;min-width:0}
.acards .acard{position:relative;margin:0;display:grid;grid-template-columns:20px minmax(0,1fr);gap:0 10px;align-items:start;box-sizing:border-box;text-align:left;font:inherit;color:var(--fg);background:var(--card);border:1px solid var(--ibd);border-radius:8px;padding:10px 12px;cursor:pointer;-webkit-tap-highlight-color:transparent}
.acards .acard input{position:absolute;opacity:0;width:1px;height:1px;margin:0;pointer-events:none}
.acards .acard:has(input:checked){border:2px solid var(--acc);background:var(--selbg);padding:9px 11px}
.acards .acard:has(input:focus-visible){outline:2px solid var(--acc);outline-offset:2px}
.acards .acard:has(input:disabled){opacity:.5;cursor:default}
.adot{width:18px;height:18px;border-radius:50%;border:2px solid var(--ibd);box-sizing:border-box;margin-top:2px;display:grid;place-items:center}
.acards .acard:has(input:checked) .adot{border-color:var(--acc)}.acards .acard:has(input:checked) .adot::after{content:"";width:8px;height:8px;border-radius:50%;background:var(--acc)}
.abody{min-width:0;overflow-wrap:anywhere}.alab{font-weight:600;font-size:15px}
.akey{display:inline-block;min-width:20px;padding:0 3px;text-align:center;font-weight:700;font-size:13px;line-height:20px;border-radius:4px;background:var(--keybg);color:var(--fg);margin-right:6px;vertical-align:1px}
.acards .acard .badge{margin:0 0 0 4px;vertical-align:1px}
.adesc{display:block;color:var(--fg);font-size:14px;margin-top:2px;line-height:1.5;white-space:pre-line}
label.anote{display:block;color:var(--mut);font-size:13px;margin:10px 0 4px}
.abtns-send{display:flex;flex-wrap:wrap;align-items:center;gap:8px 12px;margin-top:8px}
form.hanswer[data-cards] .acards{margin-top:0}form.hanswer .acard{padding:8px 10px}form.hanswer .acard:has(input:checked){padding:7px 9px}form.hanswer .alab{font-size:14px}form.hanswer .adesc{font-size:13px}
""" + _ui_canvas.CARRIED_CSS + "\n"

_MACH_CSS = """
.pc.mach{grid-template-columns:minmax(0,max-content) minmax(0,max-content) minmax(0,1fr);min-width:0}.pc.mach .mh{grid-column:1/-1;display:block;margin:0;padding:0;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.mr{grid-column:1/-1;display:grid;grid-template-columns:minmax(0,max-content) minmax(0,max-content) minmax(0,1fr);grid-template-columns:subgrid;column-gap:8px;align-items:baseline;min-width:0}.mr>*{min-width:0;overflow-wrap:anywhere}
.mr .lbl{font-size:12px;color:var(--mut)}.mr a.lbl{text-decoration:none}.mr a.lbl:hover{color:var(--fg);text-decoration:underline}.mr .val{font-size:12px;color:var(--mut);font-variant-numeric:tabular-nums}
.mr .st{font-size:12px;color:var(--mut);min-width:0;overflow-wrap:anywhere}.mr .st.ok{color:var(--ok);font-weight:600}.mr.update .st{color:var(--fg);font-weight:600}.mr.offline{opacity:.6}
#machines .matrix{grid-template-columns:repeat(auto-fill,minmax(250px,1fr))}
.fl-stale{color:var(--call)}.fl-nr{overflow-wrap:anywhere}
.pc.mach>.mf{grid-column:1/-1;display:block;min-width:0;white-space:normal;overflow:visible;text-overflow:clip;overflow-wrap:anywhere;cursor:help}
"""   # the Machines panel's machine cards, appended after the main sheet so that its #machines .matrix wins over the old 128px columns; the panel's own one-column rule is more specific and still applies

_AUDITS_CSS = """
main.audits-page .atop{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:8px 16px}main.audits-page .atop h1{margin:0}
main.audits-page .atop .atbtn{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
main.audits-page .apmsg{font-size:13px;color:var(--fg);overflow-wrap:anywhere}main.audits-page .apmsg:empty{display:none}main.audits-page .apmsg.warn{color:var(--warn);font-weight:600}
main.audits-page .asub{margin:4px 0 16px;color:var(--mut)}
main.audits-page .apaces{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px;margin:0 0 22px}
@media(max-width:520px){main.audits-page .apaces{grid-template-columns:minmax(0,1fr)}}
main.audits-page .apace{min-width:0;padding:8px 12px;border:1px solid var(--line);border-radius:10px;background:var(--card)}main.audits-page .aph{display:flex;align-items:center;column-gap:4px}main.audits-page .apace b{display:block;min-width:0;font-weight:600}main.audits-page .apace span{font-size:13px;color:var(--mut);overflow-wrap:anywhere}
main.audits-page h2{margin:22px 0 8px;font-size:17px}main.audits-page h2 small{font-size:13px;font-weight:400;color:var(--mut)}
main.audits-page .agroups,main.audits-page .afeed{display:flex;flex-direction:column;gap:8px}
.agw{display:flex;align-items:flex-start;gap:2px}.agw>details.audg{flex:1;min-width:0}.agw>.xp{flex:none;margin:0}
details.audg{border:1px solid var(--line);border-radius:10px;background:var(--card)}
details.audg>summary{display:grid;grid-template-columns:minmax(0,1fr) auto auto;gap:12px;align-items:baseline;padding:8px 12px;cursor:pointer;list-style:none}
details.audg>summary::-webkit-details-marker{display:none}details.audg>summary:focus-visible{outline:2px solid var(--acc);outline-offset:2px;border-radius:10px}
@media(max-width:420px){details.audg>summary{grid-template-columns:minmax(0,1fr) auto}details.audg>summary .agn{grid-column:1/-1}}
details.audg .agn b{display:block;font-weight:600}details.audg .agn b::before{content:'▸';display:inline-block;margin-right:6px;color:var(--mut)}details.audg[open] .agn b::before{transform:rotate(90deg)}#audit-now-page[hidden]{display:none}
main.audits-page .anum{font-size:13px;color:var(--mut);white-space:nowrap;font-variant-numeric:tabular-nums}main.audits-page .anum.hit{color:var(--orange);font-weight:600}
details.audg ul.aaud{margin:0;padding:0 12px 10px;list-style:none;border-top:1px solid var(--line)}
details.audg ul.aaud li{display:flex;flex-wrap:wrap;justify-content:space-between;gap:2px 12px;padding:5px 0;border-bottom:1px solid var(--line);font-size:13px}details.audg ul.aaud li:last-child{border-bottom:0}
details.audg ul.aaud li span{color:var(--mut)}details.audg ul.aaud li span.shadow{color:var(--orange)}
main.audits-page .af{min-width:0;padding:7px 12px;border:1px solid var(--line);border-radius:10px;background:var(--card);font-size:13px;overflow-wrap:anywhere}main.audits-page .af .am{font-size:12px;color:var(--mut)}
main.audits-page .aempty{margin:0;padding:8px 12px;border:1px solid var(--line);border-radius:10px;background:var(--card);color:var(--mut)}
main.audits-page .atw{overflow-x:auto;border:1px solid var(--line);border-radius:10px;background:var(--card)}
main.audits-page .atw table{border-collapse:collapse;width:100%;font-size:13px;font-variant-numeric:tabular-nums}main.audits-page .atw th,main.audits-page .atw td{padding:6px 12px;border-bottom:1px solid var(--line);text-align:left;white-space:nowrap}
main.audits-page .atw th{font-weight:400;color:var(--mut)}main.audits-page .atw tr:last-child td{border-bottom:0}main.audits-page .atw td.warn{color:var(--warn);font-weight:600}
@media(max-width:520px){main.audits-page .atw th,main.audits-page .atw td{padding:6px 8px}}
main.audits-page .anote{max-width:70ch;margin:16px 0 0;font-size:13px;color:var(--mut)}main.audits-page>.anote:last-child{padding-right:56px}
"""   # the Audits page (GET /audits): the paces, the audit groups (a native details each), the latest findings and the runs, on the theme's tokens, so light and dark need no rule of their own

_RUN_CSS = """
#runners{margin:0 0 4px}#runners h2.hdr{margin:32px 0 12px}
#audit-panel:has(#audit[hidden]):not(:has(#ghcalls)){display:none}
#panel #machines .matrix{grid-template-columns:minmax(0,max-content) minmax(0,max-content) minmax(6em,1fr)}#panel #machines .mcol{grid-column:1/-1;grid-template-columns:subgrid}#panel #machines .mcol>.pc{grid-column:1/-1}#panel #machines .pc.mach{grid-template-columns:subgrid}#panel #machines .mr>:not(.st){overflow:hidden;text-overflow:ellipsis}#panel #machines .mr .st{white-space:normal}#panel #machines .mr.update .st{white-space:nowrap}
.mr.unknown{opacity:.6}.mr.unknown .val{font-style:italic}
#panel .rlist{display:grid;gap:8px}#panel .pc.rc{display:flex;align-items:baseline;gap:8px;color:var(--fg)}#panel .pc.rc .rn{flex:1 1 auto;min-width:0;font-weight:700;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#panel .pc.rc .rv{flex:none;font-variant-numeric:tabular-nums;color:var(--mut)}#panel .pc.rc .rv.busy{color:var(--fg);font-weight:700}#panel .pc.rc .rv.full{color:var(--warn);font-weight:700}#panel .pc.rc .rv.off{color:var(--warn);font-weight:600}#panel .pc.rc .go{flex:none;color:var(--mut)}
#panel a.pc.rc:hover{border-color:var(--acc)}#panel a.pc.rc:hover .go{color:var(--acc)}
tr.scope{scroll-margin-top:calc(var(--hdr,0px) + 12px)}
#panel :is(.audit,.ghc)>.mh{grid-column:1/-1;display:flex;justify-content:space-between;align-items:center;gap:8px;overflow:visible;text-overflow:clip}
#audit-now{position:relative;flex:none;margin:0;padding:0;border:0;border-radius:2px;background:none;font:inherit;font-weight:400;line-height:inherit;color:var(--acc);text-decoration:none;cursor:pointer}
#audit-now::after{content:'';position:absolute;left:-8px;right:-8px;top:-6px;bottom:-6px}
@media(hover:hover){#audit-now:hover:not(:disabled){text-decoration:underline}}
#audit-now:focus-visible{outline:2px solid var(--acc);outline-offset:2px;text-decoration:underline}
#audit-now:disabled{color:var(--mut);text-decoration:none;cursor:not-allowed}
@media(pointer:coarse){#audit-now::after{bottom:auto;height:44px}}
#audit{grid-template-columns:minmax(0,1fr) auto auto;column-gap:12px}
#audit .mh a.nm{color:var(--fg)}#audit .mh a.nm:hover{color:var(--acc)}
#panel .audit .a-h{font-size:11px;line-height:1.4;color:var(--mut);text-align:right}
#audit .a-n{text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums}#audit .a-n.hit{color:var(--orange);font-weight:600}
#panel .audit .a-cn{grid-column:1/-1;margin-top:4px;font-size:11px;line-height:1.4;color:var(--mut);white-space:normal}#audit .a-none{text-decoration:underline dotted;text-underline-offset:3px;cursor:help}
#panel .ghc{margin-top:8px;font-size:12px}#panel .ghc .val{color:var(--fg)}#panel .ghc .val .cap{color:var(--mut)}
"""   # the Runners panel's cards (one line each, the count busy/online and a ↗, since an earlier change): the Machines cards' look, one to a row in the side panel; the Audit section: the daily audit's card, its name row with the Audit now text link beside the name, and the GitHub calls card, the section hidden when the audit is off and there is no calls card; every panel section on the Anchor hub's card spacing (8px between cards, 6px 10px inside a card, 2px between lines) and the Machines and Runners cards on the same three columns (subgrid: the matrix owns them, so "latest" lines up from card to card)
