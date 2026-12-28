"""The page CSS of ui/render.py: the stylesheet pieces that are plain text (the main sheet, built in Board._css, and the pieces it appends), each read from a file in ui/static/.
render.py imports every name below back, so `render._BTN_CSS` and the rest keep working."""
from stackshot.web.ui import asset

_ISTRIP_CSS = asset("item-strip.css")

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
_BTN_CSS = asset("buttons.css")
# The panel order's style: the grip at the right end of a section's header (28 px, 36 on a coarse pointer, laid over the section's top padding, --pt, so the header's height stays the title's),
# the drop line (--acc, the orange accent), the move menu and the live region (visually hidden).
_PORDER_CSS = asset("panel-order.css")

_ABOX_CSS = asset("answer-box.css").replace("__MVH__", str(_ABOX_MAX_VH))
_MFILES_CSS = asset("note-files.css")      # the files under a note in the History (Board.files_html)
# The answer box's option cards (board answer box rebuilt on the root UI only, from the approved mockup v3). One card per option, a radio input styled as a card, so the form posts the same
# `choice` field and works with the script off: the card shows the option's label and its whole text; a question with three or more options letters them A, B, C and posts
# "B · <label>" (the server keeps the letter beside the label); two options carry no letters. The signals have a channel each: selection = filled circle + 2 px accent border + tint;
# recommendation = the "recommended" badge only. One Send is the only way to send; the script (_CARDS_JS) greys it, with the hint beside it, until a card is picked or the note has text,
# and lets a second tap on the picked card clear it.
CARRIED_CSS = "form.ianswer.cvcarried.cvadopted>b,form.ianswer.cvcarried.cvadopted .acards{display:none!important}"      # a canvas whose script adopted the block draws the options, so the form's own cards are not drawn again; its note box, Send and notices stay as on every decision
_CARDS_CSS = asset("answer-cards.css") + CARRIED_CSS + "\n"

_MACH_CSS = asset("machines.css")   # the Machines panel's machine cards, appended after the main sheet so that its #machines .matrix wins over the old 128px columns; the panel's own one-column rule is more specific and still applies

_AUDITS_CSS = asset("audits.css")   # the Audits page (GET /audits): the paces, the audit groups (a native details each), the latest findings and the runs, on the theme's tokens, so light and dark need no rule of their own

_RUN_CSS = asset("runners-panel.css")   # the Runners panel's cards (one line each, the count busy/online and a ↗, since an earlier change): the Machines cards' look, one to a row in the side panel; the Audit section: the daily audit's card, its name row with the Audit now text link beside the name, and the GitHub calls card, the section hidden when the audit is off and there is no calls card; every panel section on the Anchor hub's card spacing (8px between cards, 6px 10px inside a card, 2px between lines) and the Machines and Runners cards on the same three columns (subgrid: the matrix owns them, so "latest" lines up from card to card)
