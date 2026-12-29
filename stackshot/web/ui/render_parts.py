"""ui/render_parts.py — the tables and small helpers the page modules share: the list order and age labels, the mention patterns, the panel sizes, the option cards, the in-place update's fingerprints and the sent-notice tables. They are re-exported by render.py under the names it always had; this module imports no page module."""
import re
from stackshot.web.ui.render_state import RELEASE_LIST, mockup_url
from stackshot.web.ui.render_js import _ABOX_JS, _ANSWER_JS, _CARDS_JS, _COPY_JS, _HOME_JS, _LACT_JS, _SENDKEY_JS, _TICK_JS
from stackshot.model import ask_ref as _askref, last_activity as _lastact
from stackshot.web.ui import attach as _attach
from stackshot.web.ui.render_chrome import _every_m
from stackshot.web import home as _home, i18n as _i18n, runners as _runners
from stackshot.web.i18n import t as _t
from stackshot.web.ui.render_text import esc
from stackshot.web.render import FONT_FAMILY, FONT_SLICES, font_href
from stackshot.model.item import meta_of


_AGE_LABEL = {_home.YOUR_MOVE: "age.label.mine", _home.AGENTS: "age.label.agent_since", _home.IDLE: "age.label.agent_since", RELEASE_LIST: "age.label.release", _home.WAITING: "age.label.wait"}      # what each list's age counts (the string table's keys); Waiting's slot is its end date and the age is its hover, so its label shows only where another member's move has no slot
# a Queued for release row's words by its release's stage (core/release_stage.py STAGES); "" is a stage that cannot be told
_RELEASE_AGE_LABEL = {"": "age.label.release",
                      "pr_tests": "age.label.release_pr_tests", "queue": "age.label.release_queue",
                      "merged": "age.label.release_merged", "main_tests": "age.label.release_main_tests",
                      "deploy_wait": "age.label.release_deploy_wait", "deploying": "age.label.release_deploying",
                      "deployed": "age.label.release_deployed", "live_check": "age.label.release_live_check"}

LIST_ORDER = (_home.YOUR_MOVE, _home.AGENTS, _home.IDLE, RELEASE_LIST, _home.WAITING)      # the lists in the order the home page and the project page draw them

def fleet_names():
    """letter → fleet name: session-names.tsv first (a box with no fleet state yet), then the fleet state's own `fleet` name (fleet.names)."""
    from stackshot.fleet import fleet as _fl
    return _fl.names()

# what a mention never reaches in escaped HTML (Board.mentions): an existing link, code, a tag (its attributes, an href), a
# `backticked` span (within one text run: a stray backtick never pairs across cells) and an entity (&#x27; would read as the
# id x27); left to right, so the first match wins
_MSKIP = r"<a\b[^>]*>.*?</a>|<(?P<raw>code|pre|script|style)\b[^>]*>.*?</(?P=raw)>|<[^>]*>|`[^`<>\n]+`|&#?\w+;"

_BOARD_MENTION = r"board-tmp-[a-z0-9-]*[a-z0-9]#[1-9]\d*|<B>#[1-9]\d*"   # an issue-numbered or temporary id as a person writes it (<B>: board or this board's own name, ghsync.id_word)

_AFLAG = {"unlisted": ("sessions.flag_unlisted", "sessions.flag_unlisted_tip"),      # the flag the index computes → (its label's key, its tooltip's key)
          "no session": ("sessions.flag_nosession", "sessions.flag_nosession_tip")}

_KIND_ORDER = ["Slack", "Notion", "Gmail", "Drive", "GitHub", "Link"]

_ROLE_TIP = {"background": _i18n.EN["projects.role_background"]}      # the English view; projects_table draws it through projects.role_background

_D2_FACE = "".join(f'@font-face{{font-family:"{FONT_FAMILY}";src:url("{font_href(n)}") format("woff2");font-weight:400;font-style:normal;'
                   f'font-display:swap;unicode-range:{r}}}' for n, r in FONT_SLICES.items())

# The last activity of an On agent row, kept current in script: every [data-at] (epoch seconds of the activity) is redrawn every 30 s. The age (.ir-age) says it as i18n.fmt_span does ("<1m", "46m", "1h 44m", "2d 3h", the age.span_* keys), the
# pill (.ir-pill) as the band says (its data-w-ok, data-w-warn and data-w-bad, the words in the person's language: they are on the element, not in the string table every page carries), and both take the band in data-b: ok under 45 minutes, warn from 45 up to and including 60, bad only past 60 minutes
# (model/last_activity.py BAND_* and band(); keep them in step: the script bands the age in seconds, as the model does, so that exactly an hour is amber and one second more is red). data-at is whole seconds, the same value the server banded by. A time ahead of the page's clock by more than
# SKEW_S is no record: the script leaves that element as the server drew it (never "<1m" for a time that has not come); Elements with no data-at are left alone.
_ACT_WORD = {_lastact.OK: "home.act.active", _lastact.WARN: "home.act.quiet", _lastact.BAD: "home.act.idle"}      # the pill's words by band (the string table's keys)

# The summary panel (open by default, and open or closed on a wide screen as the signed-in person last left it, on every page): a panel on the
# right of the board, as sala's sidebar is on the left, holding what is not the day's work: the Tasks counts, Machines, Runners, Anchor hub, Audit and Projects.
# On a wide screen (800 px and up) the pointer on the strip along the page's right edge (#panel-edge) or on the title bar's button
# (#panel-open) PEEKS it: it slides in over the page, below the title bar, and leaving the three (strip, button, panel) takes it away
# after a short moment, so the way from the button to the panel does not shut it. A click on the button PINS it: it docks beside the
# page (the main column keeps its width, see the CSS) until the next click unpins it. Where it sits (the buttons fixed at the
# window's top right, the panel right under them in both open states; sala's sidebar mirrored to the right): on a wide screen the panel's button and the theme
# button are position:fixed at the window's top right on every page and in every state, in a _PANEL_TOP_PX band with the page background (body::before) so text
# scrolled under them stays readable; the panel is position:fixed at the window's right edge starting at _PANEL_TOP_PX, _PANEL_PX wide, peeking and pinned alike (pinned it sits at z-index 9, under the floating reload and Back to top buttons at 10, which float over its bottom padding as before; peeking it is over them);
# pinned, #layout leaves _PANEL_RESERVE_PX of room on its right for it. Nothing moves when the panel opens or pins. Under 800 px the drawer and the buttons in
# the page header are as they were. Below 800 px (a phone, a
# narrow tablet in portrait) the button opens it as a drawer from the right, closed by its × button, a tap on the scrim, Escape or a tap on a
# link to the main column. It is PINNED on a wide screen and a closed drawer on a narrow one. What a click on a wide screen leaves, pinned or unpinned, is the person's own and is kept on the server with
# their panel order (uiprefs.py `panel_open`; POST /prefs/panel-open, saved by _PANEL_JS), so it holds on every page, reload, browser and device; the default, nothing stored, is pinned. The drawer under 800 px is
# never stored and starts closed whatever is stored. Its sections (Machines,
# Runners, Anchor hub, Audit and Projects) render open and each keeps the person's own choice per browser (_FOLD_JS). The default
# is the page's own markup, so the first paint has it: every page is drawn with the body class panel-pin (the pin rules live inside the
# min-width:800px media query, so on a narrow screen the class changes nothing the eye sees) and the button aria-expanded="true" with the title "Hide summary panel"; the server then
# draws it closed for a person whose stored state is closed (apply_panel_open, on the way out like the section order: a bare <body> and the button "false" with "Show summary panel"), so the first paint is right on
# every page and nothing flashes. The script reads the class (pinned only when wide) and corrects the button on a narrow screen. Crossing 800 px sets that state again (the one the page was drawn with, or the
# one the person last chose here). The state is the body's classes (panel-peek, panel-pin, panel-open);
# the panel and its frame are outside the blocks the in-place update (_LIVE_JS) swaps, so a swap leaves them as they are, and the
# blocks swapped into it (overview, machines, anchorhub) take the folds' open state over as everywhere. A hash to something inside
# it (#machines, #anchorhub) opens it: pinned on a wide screen (nothing holds a peek open without the pointer), the drawer on a phone.
# The button's accessible name is fixed ("Summary panel"); aria-expanded alone carries the state (its title says what a click does).
# Whatever closes the drawer returns focus to the button, the one control that opens it, also after a tap on the scrim blurred focus to the body.
# The item, project, Landed and Search pages carry the same panel as home: the same body class, frame, button, script and blocks
# (Board.panel_blocks, Board.panel_tail), pinned by default the same way, the item page included, and kept the same way (one stored state for every page). Their folds in the
# panel are remembered like every other fold, by the same key on every page (a panel section's data-fold is its section id; panel_tail carries _FOLD_JS, every page's head _FOLD_HEAD). The Audit script's addresses are absolute (/audit/status, /audit/now),
# since those pages are not at the root.
# The item page's Details column (.iside) sits beside the main column (.imain) and moves above it, into the one-column strip it has under 768 px, whenever
# the pinned summary panel leaves too little room for both. The main column keeps the width the board measured usable (480 px, see
# _PANEL_DOCK_PX); the room it needs is that, the Details column and its gap beside it, then the panel, its gap and the body's side padding:
# 480 + 256 + 32 + 288 + 2 * 16 = 1088 px (288 is _PANEL_RESERVE_PX: the 280 px panel and 8 px beside the body's own 16 px padding, a 24 px gap). Below it, with the panel pinned (body.panel-pin, which only a viewport of _PANEL_DOCK_PX and up keeps),
# the strip rules apply; with the panel unpinned the item page has the whole width and the two columns stay down to 768 px.
_ITEM_MAIN_MIN_PX, _ITEM_SIDE_PX, _GRID_GAP_PX, _BODY_PAD_PX = 480, 256, 32, 32

# Pinned or peeking, the panel's left border also runs up through the buttons' band to the top of the page (body::after, a 1 px line at the panel's left edge); the header's cards column is capped to what it is with the panel pinned (100cqw of the root element, which leaves a classic scrollbar out as the pinned layout does; 100vw would not), so the cards keep one size in every panel state.
_PANEL_PX, _PANEL_TOP_PX, _PANEL_RESERVE_PX = 280, 56, 288   # the panel's width, the top band the buttons own (the panel starts under it), and the room #layout leaves for a pinned panel

_ITEM_PIN_STRIP_PX = _ITEM_MAIN_MIN_PX + _ITEM_SIDE_PX + _GRID_GAP_PX + _PANEL_RESERVE_PX + _BODY_PAD_PX   # 1088: the strip below this width, panel pinned

def _card_order(opts, mockup=False):
    """The options in the order the answer box draws them. Three or more are drawn, and lettered, in the order the owner stored them, because a session writes its ask ("Recommend: B, …")
    in that order and the letter on a card has to agree with it; the recommended card keeps its badge wherever it sits. Two (Approve and Decline, Yes and No) carry no letters and keep the
    page's rule of the recommended one first. web/answers.py `_split_letter` derives the letter from the same stored order. With a mockup linked on the item (`mockup`, see _named_only) the stored order
    is kept for two as well: the session lists the options in its mockup's order."""
    return list(opts) if len(opts) >= 3 or mockup else sorted(opts, key=lambda o: not o["recommended"])

def _named_only(r):
    """True when the item links a mockup: the board then draws its options by name alone and in the stored order. A mockup names its designs by name, and the server cannot read it (a claude.ai
    page or a fleet tool's page), so a letter the board drew from the options' places could read as another design's letter; with names only, no letter exists to cross."""
    return bool(mockup_url(r))

def question_ref(r) -> str:
    """The reference (model/ask_ref.py) of the question an item shows, its mockup link included: what its answer forms carry and what the answer path compares a posted one with, read the one way for both."""
    return _askref.ref_of(meta_of(r), mockup_url(r))

def _ref_field(r) -> str:
    """The hidden field of a form that answers the item's question: the reference of the question as this page shows it, which the answer path compares with the one that stands when the form arrives."""
    return f'<input type="hidden" name="ref" value="{question_ref(r)}">'

def _cards_html(opts, named_only=False, press=False) -> str:
    """The option cards of the answer box: opts = [{"label", "line", "recommended"}] in the order drawn (_card_order). One label-wrapped radio (name=choice) per option,
    showing the label, the "recommended" badge on the recommended one and the whole text of the option; three or more options are lettered A, B, C by their place in the list and the radio's value is
    "B · <label>" (the server splits it again, web/answers.py `_split_letter`), two carry no letters and post the bare label. With `named_only` (the item links a mockup, _named_only) the badge is not drawn but three or more options still post "B · <label>": the server reads the card's place, never the look of a label. Nothing here is a button: the page script's Send is the only way to send. With `press` (the answer frame only, ui/answer_frame.py one_press) each option is instead a submit button named choice, with the same value and words: one press sends it."""
    lettered = len(opts) >= 3        # the value carries the place (A, B, C) from three options; a mockup's options are drawn by name, never with the letter (_named_only), but still post it
    cards = []
    for i, o in enumerate(opts):
        shown, line = o.get("shown", o["label"]), o.get("shown_line", o["line"])      # the server's wait buttons in the reader's language (wait_words.options); the value posts the stored label
        key = f'<span class="akey">{chr(65 + i)}</span>' if lettered and not named_only else ""
        val = (f"{chr(65 + i)} · {o['label']}" if o["label"] else chr(65 + i)) if lettered else o["label"]      # a label that was only its letter (option_labels) posts the letter alone
        body = (f'<span class="abody"><span class="alab">{key}{esc(shown)}</span>'
                + (f' <span class="badge rec">{esc(_t("home.recommended"))}</span>' if o["recommended"] else "") + (f'<span class="adesc">{esc(line)}</span>' if line else "") + '</span>')
        if press:
            cards.append(f'<button type="submit" class="acard apress{" arec" if o["recommended"] else ""}" name="choice" value="{esc(val)}" disabled>{body}</button>')
        else:
            cards.append(f'<label class="acard"><input type="radio" name="choice" value="{esc(val)}"><span class="adot" aria-hidden="true"></span>{body}</label>')
    return f'<div class="acards" role="{"group" if press else "radiogroup"}" aria-label="{esc(_t("home.options"))}">' + "".join(cards) + '</div>'


def row_scripts(after_cards: str = "") -> str:
    """The scripts a page needs to draw and use the home's rows (their answer forms, cards, note box, Done chip, Copy boxes, ages), the set the home page ends with, for a page that draws rows without the home's chrome (the all-boards page at `/`):
    the form's token is fetched from the board the form's `data-base` names (this server's when it has none), and the answer is sent to the form's own action."""
    return (_CARDS_JS + after_cards + _attach.bundle() + f"<script>{_HOME_JS}</script>" + _ANSWER_JS + f"<script>{_ABOX_JS}</script>" + _SENDKEY_JS + _COPY_JS
            + f"<script>(function(){{{_TICK_JS}\n{_LACT_JS}}})();</script>")


# The in-place update's fingerprints: the stackshot-blocks meta lists each top-level block of the board by its id with
# a hash of its HTML, what changes on every render without changing the board taken out: the age text of a time stamp (the
# page script redraws it from data-ts), the "waiting …" span's text (from data-wait) and the audit line (its own script keeps
# it current, and a swap keeps the live one). Two renders of the same board give a block the same hash; _LIVE_JS swaps only
# a block whose hash changed. The blocks' own markup carries nothing extra.
_VOLATILE = ((re.compile(r'(<span class="tip[^"]*" data-ts="\d+"[^>]*>)[^<]*(</span>)'), r"\1\2"),
             (re.compile(r'(<span class="[^"]*\bir-(?:age|pill)\b[^"]*" data-at="\d+") data-b="\w+"([^>]*>)[^<]*(</span>)'), r"\1\2\3"),      # the last activity's age, pill and band (the page script redraws them from data-at)
             (re.compile(r'(data-wait="\d+"[^>]*>)[^<]*'), r"\1"),
             (re.compile(r'<div id="audit".*?</div>', re.S), ""))   # the card's rows are spans, so its first </div> closes it

def _fp(html):
    """A short fingerprint of a piece of the page."""
    import hashlib
    return hashlib.sha256(html.encode("utf-8")).hexdigest()[:16]

def _blk_fp(html):
    """A top-level block's fingerprint for the stackshot-blocks meta: its HTML without the per-render text (_VOLATILE)."""
    for rx, sub in _VOLATILE: html = rx.sub(sub, html)
    return _fp(html)

def _num_ok(v):
    """The page script's num(): a finite number (not a bool)."""
    import math
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _run_stale_s(): return 3 * max(float(_runners.conf("panel_refresh_s")), _every_m() * 60)   # a snapshot older than this carries a "last read at" note in the Runners panel: three times the larger of the panel refresh and the publish interval, so the note never flips between two publishes and the block holds still (younger ones say nothing)


# The Board's class-level constants live here, at module level, and the class names them back (`Board.NAME is NAME`), so an edit of one binds that name
# and not the class (tests/suitemap.py picks the suites that read it, not every suite that ran a Board scope). Board's own methods read the module name.
NO_AGENT = "no agent"      # D7: the group of an open item that sits under no agent (it is the owner's and its `then` names none)

WATCH = {"bad": ("broken", "needs a person"), "wait": ("waiting", "a notice is waiting for its ruling"), "ok": ("ok", "all heard"),
         "none": ("—", "nothing watched")}

HISTORY_CAP = 50

HIST_NEXT_CLIP = 160

_SENT_KEYS = {"decision": ("ok", "sent.decision"),      # ?sent=<code> → (the notice's class, its key on the item page, its key on the home page when that differs: it has no "below" and no box to press again in)
              "comment": ("ok", "sent.comment"),
              "empty": ("warn", "sent.empty"),
              "emptynote": ("warn", "sent.emptynote"),      # the note arrow on a blank box (a decision form's blank Send is "empty": it asks for a note or an option)
              "toolong": ("warn", "sent.toolong"),
              "stale": ("warn", "sent.stale", "sent.stale_home"),
              "stalenote": ("ok", "sent.stalenote", "sent.stalenote_home"),
              "closednote": ("ok", "sent.closednote"),
              "closed": ("warn", "sent.closed"),
              "done": ("ok", "sent.done"),
              "donenote": ("ok", "sent.donenote"),      # Done pressed with a note in the box: the note went along
              "stepreply": ("ok", "sent.stepreply"),      # the item page names who: sent_html(taken_by=)
              "nomover": ("warn", "sent.nomover"),
              "nostep": ("warn", "sent.nostep", "sent.nostep_home")}

_SENT = {k: (v[0], *[_i18n.EN[x] for x in v[1:]]) for k, v in _SENT_KEYS.items()}      # the English view of the table above (what the tests read)

_SENT_SHARED = {"partdone": ("ok", "sent.partdone"),      # codes only a board of several members answers with, as above: left out of the home page's notices while the board has one member
                "notyours": ("warn", "sent.notyours", "sent.notyours_home"),
                "askwaits": ("warn", "sent.askwaits", "sent.askwaits_home"),
                "keyitem": ("warn", "sent.keyitem")}
