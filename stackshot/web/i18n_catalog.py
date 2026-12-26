"""i18n_catalog.py — the English strings of the board pages, by area (the data half of i18n.py, which holds the mechanism).

One flat dict, `CATALOG`, of dotted key -> `str.format` template, kept in i18n_catalog.json beside this file (a copy-only change edits that file and no Python; tools/i18n_catalog_check.py checks it). This module only loads it. The areas:

    state.*    the state words (Your move, On agent, ...), also the home page's headings and count cards
    panel.*    the side panel: its chrome, its sections and their cards, the audit card, the language switch
    home.*     the home page: count cards, lists, rows, waits, the answer and copy boxes, the connection notice
    frame.*    the answer frame: the lines and links around an item's answer block in a frame on another site
    item.*     the item page: its state line, checklist, ask, sidebar, folds and the History's lines (item.log.*)
    wait.*     the item page's wait block (what it waits on, who watches, the chases) and the words that describe a wait
    answer.*   the item page's answer and comment boxes
    brief.*    the item brief: the home page's panel and the item's brief page; js.brief.* are the words its script says
    watch.*    the board's For you section heading (the item page has no For you block)
    more.*     the item page's More details fold
    link.*     the short labels of a bare address
    js.*       words only a page script says (copy, theme, receiver states, sent notes)
    chrome.*   the fixed buttons every page carries (reload, back to top)
    canvas.*   the shell a canvas is read in: the way back, its name, the current page, its versions and the bar that offers a newer one
    search.*   the search page: its filters, summary lines, notes and result rows
    runners.*  the CI runners page: its cards, table, machine lines, switch buttons and as-of lines (js.runners.* are the words its script says)
    wait_ask.* the questions the server puts on a waiting item, and their three buttons (web/wait_words.py)
    consent.*  the consent question a member is asked on an item that waits on their personal source, its answers and the source's name (web/consent_words.py)
    page.*     small words several pages share (Archived, none)
  menu.*     the left menu of a member without sala and its not-set-up page (ui/member_menu.py, routes/member_menu.py); a row's key is menu.<row id of shared/sala-menu.json>
    shell.*    the English names of the pages a shell can mount as fragments, for the route list (ui/fragment.py PAGES); a page that has a heading key of its own uses that one
    glossary.* the reply line of a save whose text holds a word that stands for several glossary terms (model/glossary_words.py)
    explain.*  the "?" control that holds a page's explainer text (ui/explain.py): its button's name
    sessions.* the sessions list: its group headings, the session flags and their hovers
    signins.*  the page a person registers their scheduled jobs' sign-ins on (routes/signins.py)
    join.*     the setup page an invite's link names (routes/join.py), open to anyone
    invite.*   the invite mail the invite tool's reply hands the admin's agent
    foryou.*   the For you list on the home page
    sent.*     the notices a session sent, in the home page's rows
    said.*     the said tags (who said it, checked or not)
    routing.*  a project's routing page: notices, sessions, anchors and their table heads
    closed.*   the Closed page and the Completed section's pager; js.closed.* are the words its script says
    projects.* the Projects page and its table
    open.*     the Open items page: its heading (its tabs and empty lines are the home page's own words, state.* and home.empty.*)
    audit.*    the Audits page: its headings, groups (audit.desc.*), paces (audit.pace.*), modes (audit.mode.*), sources (audit.source.*), the findings feed and the run table
    js.colors.*  the three lines of the colour tool that name the app and the words of its preview strip (the tool's own panel words are in shared/colortool.js, which another app pins and which has no table)

(`date.*` and the age forms `age.now`, `age.min`, `age.hour`, `age.day` and `age.span_*` are in i18n.py beside the code that fills them. The other `age.*` keys are in this file: `age.dur_*`, the duration a card's age shows, and `age.label.*`, the lines that say what the age counts.)

Notes on keys that the JSON file cannot hold (it takes no comments):

  * home.new_fmt / home.new_word: the Closed card's "N new" badge. new_fmt puts the count and the word together ({word} is new_word, drawn in the badge's <em>); new_word carries its own leading space, which is the gap
    after the count (the card's width rules read the word without it). A language that writes the word before the count or with no gap changes these two together.
  * age.label.* and age.dur_*: a card's age says what it counts (ui/render_home.py home_row, ui/render_lookup.py Board.stamp, the page scripts' tick and lact); the duration is `{age}`: a span as age.dur_* writes it, or the activity's own (age.span_*, in i18n.py).
    The age.* keys are in the table every page carries.
  * js.attach.*: the words of the attachment module (shared/attach.js) in a note box: the module's own keys after "js.attach.".

A template's `{name}` fields are the ones the page fills in; a translation may leave a field out and may not name another (i18n.validate). A value with markup in it (`<em>`) is a field the page supplies, never
part of the text. A new page string goes in here, with its English text, in the same change that routes the page through `t()` (CONTRIBUTING.md); the file for another language is kept outside this repository.
"""
from __future__ import annotations

import json
from pathlib import Path

CATALOG: dict[str, str] = json.loads(Path(__file__).with_name("i18n_catalog.json").read_text(encoding="utf-8"))
