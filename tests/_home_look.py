"""tests/_home_look.py: the real board home on a loopback port, for the look check (tests/home_look_check.py) and the scenario that proves its rules (tests/home_rows_scenario.py).

Nothing here is a stub of the page. The server is the real app (`stackshot.web.server`, wrapped by the board's own address check, `BoardAddress`), started from a temporary config and store, with the front door's members
file behind it: two boards, `alpha` (this server's own, served at /harbor/ and shown as `harbor`) and `beta` (another server's: the stand-in below answers its home-rows read, the page draws its section from that). Two people:
`ada` is on both boards, `dee` on `alpha` alone. Korean is on for both, from a small locale folder of this file's own (ko.json with a value for each key the page draws, the js.* words said after an action aside: Korean strings live outside this repository). The browser is signed in
with the board's own cookie. Only the other board's pages and its answer-tokens route (an edge route, not this server's) are left to the caller to stand in.

    env = start(); env.base, env.cookie(who), env.kor (the Korean values), env.stop(); `english()` is the set of English texts the Korean values replace
"""
import json, logging, os, pathlib, re, socket, subprocess, sys, threading, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _env

ADA, DEE = "ada@example.invalid", "dee@example.invalid"
ADA_NAME = "Ada L"        # her members-file display_name: the title shows it, never her address; dee has none and is shown by her key, `dee`
OWN, OTHER = "alpha", "beta"            # board ids (the members file's)
OWN_NAME, OTHER_NAME = "harbor", "sidekick"      # the one name of each (board-addresses.json): the address, the label, the id of every row
# Korean for the keys the home uses (the live file's own wording is outside this repository; these are plain stand-ins of the same shape). Written as escapes so this file holds no Hangul (the repository's own text is English); `chr`-free, plain \u escapes of a string literal.
KOR = {
    "boards.signout": "\ub85c\uadf8\uc544\uc6c3",                 # Sign out
    "boards.account": "\uacc4\uc815",                              # Account
    "boards.title": "\ub0b4 \ubcf4\ub4dc",                         # My boards
    "boards.all": "\uc804\uccb4",                                  # all
    "home.step_done": "\uc644\ub8cc",                              # Done
    "home.confirm": "\ud655\uc778",                              # Confirm (a decision card's button)
    "home.send": "\ubcf4\ub0b4\uae30",                            # Send (the arrow's label for a screen reader)
    "home.recommended": "\ucd94\ucc9c",                          # recommended (the badge)
    "age.label.mine": "\ub0b4 \ucc28\ub840 {age}\uc9f8",             # your move for {age}
    "age.dur_min": "{n}\ubd84",                                   # {n}m
    "age.dur_hour": "{n}\uc2dc\uac04",                            # {n}h
    "age.dur_day": "{n}\uc77c",                                   # {n}d
    "home.confirmed": "\ud655\uc778 {time}",                       # Confirmed {time} (the Last activity row, when a confirm is newer than the last progress)
    # the rest of the keys the home page asks of the catalog (the scenario in tests/home_rows_scenario.py lists them from a real draw), so a Korean screenshot holds no English. Of the js.* words only the one a row shows with no action (no Send to be had)
    "age.day": "{n}\uc77c \uc804",   # {n}d ago
    "age.hour": "{n}\uc2dc\uac04 \uc804",   # {n}h ago
    "age.label.agent": "\ub9c8\uc9c0\ub9c9 \ud65c\ub3d9 {age} \uc804",   # last activity {age} ago
    "age.label.agent_since": "agent\uc5d0 \ub118\uae34 \uc9c0 {age}\uc9f8",   # on agent for {age}
    "age.label.release": "\ub9b4\ub9ac\uc2a4 \ub300\uae30 {age}\uc9f8",   # in the release queue for {age}
    "age.label.release_deploy_wait": "\uba38\uc9c0 \ud6c4, \ubc30\ud3ec \ub300\uae30 {age}\uc9f8",   # merged, deploy wait {age}
    "age.label.release_deployed": "\uba38\uc9c0 \ud6c4, \ubc30\ud3ec {age}\uc9f8",   # merged, deployed {age}
    "age.label.release_deploying": "\uba38\uc9c0 \ud6c4, \ubc30\ud3ec {age}\uc9f8",   # merged, deploying {age}
    "age.label.release_live_check": "\uba38\uc9c0 \ud6c4, \ud655\uc778 {age}\uc9f8",   # merged, live check {age}
    "age.label.release_main_tests": "\uba38\uc9c0 \ud6c4, main \ud14c\uc2a4\ud2b8 {age}\uc9f8",   # merged, main tests {age}
    "age.label.release_merged": "\uba38\uc9c0 \ud6c4 {age}\uc9f8",   # merged {age}
    "age.label.release_pr_tests": "\uba38\uc9c0 \uc804, PR \ud14c\uc2a4\ud2b8 {age}\uc9f8",   # not merged, PR tests {age}
    "age.label.release_queue": "\uba38\uc9c0 \uc804, \ub300\uae30\uc5f4 {age}\uc9f8",   # not merged, merge queue {age}
    "age.label.wait": "{age}\uc9f8 \ub300\uae30 \uc911",   # waiting for {age}
    "age.min": "{n}\ubd84 \uc804",   # {n}m ago
    "age.now": "\ubc29\uae08",   # just now
    "age.span_day": "{d}\uc77c {h}\uc2dc\uac04",   # {d}d {h}h
    "age.span_hour": "{h}\uc2dc\uac04 {m}\ubd84",   # {h}h {m}m
    "age.span_min": "{m}\ubd84",   # {m}m
    "age.span_now": "1\ubd84 \ubbf8\ub9cc",   # <1m
    "boards.tip_total": "\uac01 \uce74\ub4dc\ub294 \ub0b4\uac00 \uc18d\ud55c \ubcf4\ub4dc\ub4e4\uc774 \uc13c \uc218\ub97c \ud569\uce5c \uac12\uc774\uc5d0\uc694. \ub204\ub974\uba74 \ubaa8\ub4e0 \ubcf4\ub4dc\uc5d0\uc11c \uadf8 \ubaa9\ub85d\uc744 \uc5f4\uc5b4\uc694. \uc77d\uc9c0 \ubabb\ud55c \ubcf4\ub4dc\ub294 \ud569\uacc4\uc5d0 \ub4e4\uc5b4\uac00\uc9c0 \uc54a\uc544\uc694.",   # Each card adds up what the boards you are on count for it, and open...
    "brief.back_list": "\ubaa9\ub85d\uc73c\ub85c",               # Back to list
    "js.send.no_token": "\uc9c0\uae08\uc740 \uc5ec\uae30\uc5d0\uc11c \ubcf4\ub0bc \uc218 \uc5c6\uc5b4\uc694. \ud398\uc774\uc9c0\ub97c \uc0c8\ub85c \uace0\uccd0 \uc8fc\uc138\uc694.",   # Can't send from here now. Reload the page.
    "brief.close": "\ub2eb\uae30",   # Close
    "brief.full": "\uc804\uccb4 \ud654\uba74",   # Full screen
    "brief.next": "\ub2e4\uc74c \ud56d\ubaa9",   # Next item
    "brief.prev": "\uc774\uc804 \ud56d\ubaa9",   # Previous item
    "brief.resize": "\ud328\ub110 \ud06c\uae30 \uc870\uc808",   # Resize the panel
    "chrome.reload": "\uc0c8\ub85c\uace0\uce68",   # Reload
    "chrome.reload_tip": "\ud398\uc774\uc9c0 \uc0c8\ub85c\uace0\uce68",   # Reload page
    "chrome.totop": "\ub9e8 \uc704\ub85c",   # Back to top
    "date.day": "{n}\uc77c",   # {n}{ord}
    "date.full": "{month} {day} ({wd}) {hm}",   # {wd} {month} {day} {hm}
    "date.full_year": "{year}\ub144 {month} {day} ({wd}) {hm}",   # {wd} {month} {day} {year} {hm}
    "date.mon.1": "1\uc6d4",   # Jan
    "date.mon.10": "10\uc6d4",   # Oct
    "date.mon.11": "11\uc6d4",   # Nov
    "date.mon.12": "12\uc6d4",   # Dec
    "date.mon.2": "2\uc6d4",   # Feb
    "date.mon.3": "3\uc6d4",   # Mar
    "date.mon.4": "4\uc6d4",   # Apr
    "date.mon.5": "5\uc6d4",   # May
    "date.mon.6": "6\uc6d4",   # Jun
    "date.mon.7": "7\uc6d4",   # Jul
    "date.mon.8": "8\uc6d4",   # Aug
    "date.mon.9": "9\uc6d4",   # Sep
    "date.nohm": "{month} {day} ({wd})",   # {wd} {month} {day}
    "date.nohm_year": "{year}\ub144 {month} {day} ({wd})",   # {wd} {month} {day} {year}
    "date.ord.1": "",   # st
    "date.ord.2": "",   # nd
    "date.ord.3": "",   # rd
    "date.ord.n": "",   # th
    "date.wd.0": "\uc6d4",   # Mon
    "date.wd.1": "\ud654",   # Tue
    "date.wd.2": "\uc218",   # Wed
    "date.wd.3": "\ubaa9",   # Thu
    "date.wd.4": "\uae08",   # Fri
    "date.wd.5": "\ud1a0",   # Sat
    "date.wd.6": "\uc77c",   # Sun
    "explain.about": "\ub3c4\uc6c0\ub9d0: {what}",   # Help: {what}
    "home.act.active": "\ud65c\ub3d9 \uc911",   # active
    "home.act.idle": "1\uc2dc\uac04 \ub118\uac8c \ud65c\ub3d9 \uc5c6\uc74c",   # idle over 1 h
    "home.act.quiet": "\uc870\uc6a9\ud568",   # quiet
    "home.after_wait": "\ub300\uae30\uac00 \ub05d\ub098\uba74:",   # after the wait:
    "home.closed_tip": "\ucd5c\uadfc 14\uc77c \uc548\uc5d0 \ub2eb\ud78c \ud56d\ubaa9 (\uc644\ub8cc, \uc911\ub2e8, \ub300\uccb4\ub428)",   # Items closed in the last 14 days (done, dropped and superseded)
    "home.conn.down": "stackshot\uc5d0 \uc5f0\uacb0\ud560 \uc218 \uc5c6\uc5b4\uc694. {as_of} \uae30\uc900 \ubcf4\ub4dc\ub97c \ubcf4\uc5ec \ub4dc\ub824\uc694. \ub2e4\uc2dc \uc2dc\ub3c4\ud558\ub294 \uc911\u2026",   # Can't reach stackshot — showing the board as of {as_of}. Retrying…
    "home.conn.new": "\uc791\uc5c5\ud558\ub294 \uc0ac\uc774 \ubcf4\ub4dc\uac00 \ubc14\ub00c\uc5c8\uc5b4\uc694. \ubcf4\ub824\uba74 {btn}.",   # The board changed while you were working. {btn} to see it.
    "home.conn.out": "\ub85c\uadf8\uc544\uc6c3\ub410\uc5b4\uc694 \u2014 {link}",   # Signed out — {link}
    "home.conn.pill": "\uc0c8 \uc18c\uc2dd",   # New
    "home.conn.reload": "\uc0c8\ub85c\uace0\uce68",   # Reload
    "home.conn.signin": "\ub2e4\uc2dc \ub85c\uadf8\uc778",   # sign in again
    "home.counts": "\uac1c\uc218",   # Counts
    "home.draft.message": "\ubd99\uc5ec\ub123\uc744 \uba54\uc2dc\uc9c0",   # Message to paste
    "home.drawn_tip": "{when}\uc5d0 \uadf8\ub9b0 \ud654\uba74\uc774\uc5d0\uc694. \uc9c0\uae08 \ubcf4\ub4dc\ub97c \ubcf4\ub824\uba74 \uc0c8\ub85c\uace0\uce68\ud558\uc138\uc694",   # this page was drawn at {when}; reload for the current board
    "home.last": "\ub9c8\uc9c0\ub9c9: {what} {time}",   # Last: {what} at {time}
    "home.last_tip": "\ub9c8\uc9c0\ub9c9 \ud65c\ub3d9 {when} {tz}",   # last activity {when} {tz}
    "home.no_end": "\uc885\ub8cc\uc77c \uc5c6\uc74c",   # no end date
    "home.note_optional": "\uba54\ubaa8 (\uc120\ud0dd)",   # Note (optional)
    "home.options": "\uc120\ud0dd\uc9c0",   # Options
    "home.picks_up": "\uc774\uc5b4\ubc1b\ub294 \ucabd: {who}",   # {who} picks it up
    "home.queued_short": "\ub9b4\ub9ac\uc2a4 \ub300\uae30",   # Queued
    "home.queued_tip": "pull request\uac00 \ub9b4\ub9ac\uc2a4 \ub300\uae30\uc5f4\uc5d0 \uc788\ub294 \ud56d\ubaa9: \ub9b4\ub9ac\uc2a4\uac00 \uc2dc\uc791\ub410\uace0 \uc544\uc9c1 \ub05d\ub098\uc9c0 \uc54a\uc558\uc5b4\uc694",   # Items whose pull request is in the release queue: its release has s...
    "home.rendered_line": "\ud654\uba74 \uac31\uc2e0 {age}",   # rendered {age}
    "home.search.aria": "\ubcf4\ub4dc \uac80\uc0c9",   # Search the board
    "home.search.button": "\uac80\uc0c9",   # Search
    "home.search.hint": "\ud56d\ubaa9, \uae30\ub85d, \ud504\ub85c\uc81d\ud2b8, \uc138\uc158 \uac80\uc0c9",   # Search items, history, projects, sessions
    "home.search.hint_short": "\ubcf4\ub4dc \uac80\uc0c9",   # Search the board
    "home.step_done_hint": "\ud560 \ub9d0 \uc5c6\uc774 \ub2e8\uacc4\ub97c \ub9c8\uccd0\uc694. \ud560 \ub9d0\uc774 \uc788\uc73c\uba74 \uc0c1\uc790\uc5d0 \uc801\uace0 \ud654\uc0b4\ud45c\ub97c \ub204\ub974\uc138\uc694. \uba54\ubaa8\ub294 \ub2e4\uc74c mover\uc5d0\uac8c \uac00\uace0, \ub2e8\uacc4\ub97c \ub05d\ub0bc\uc9c0\ub294 mover\uac00 \uc815\ud574\uc694.",   # Finishes the step with nothing to say. To say something, write it i...
    "home.step_note_aria": "\ub2e4\uc74c mover\uc5d0\uac8c \ub0a8\uae30\ub294 \uba54\ubaa8 (\uc120\ud0dd)",   # Note for the next mover (optional)
    "home.theirs": "\uc774\uc5b4\ubc1b\ub294 \ucabd: {who} \u00b7 {name} \ucc28\ub840",   # {who} picks it up · on {name}'s move
    "home.wait.after": "{ids} \ub2e4\uc74c",   # After {ids}
    "home.waiting_since": "{at} {tz}\ubd80\ud130 \ub300\uae30 \uc911",   # waiting since {at} {tz}
    "home.watched_by": "\uc9c0\ucf1c\ubcf4\ub294 \ucabd: {who}",   # watched by {who}
    "home.watcher.server": "\uc11c\ubc84",   # the server
    "link.session_view": "\uc774 \uc138\uc158 \ud654\uba74 \uc5f4\uae30",   # open this session's view
    "menu.account": "\uacc4\uc815: {name}",
    "menu.fold": "\uba54\ub274 \ubcf4\uc774\uae30 \ub610\ub294 \uc228\uae30\uae30",
    "menu.language": "\uc5b8\uc5b4",
    "menu.language.failed": "\uc5b8\uc5b4\ub97c \uc800\uc7a5\ud558\uc9c0 \ubabb\ud588\uc5b4\uc694. \ub2e4\uc2dc \uc2dc\ub3c4\ud574 \uc8fc\uc138\uc694.",
    "menu.sign_out": "\ub85c\uadf8\uc544\uc6c3",
    "menu.theme": "\ud14c\ub9c8",
    "menu.theme.dark": "\uc5b4\ub461\uac8c",
    "menu.theme.light": "\ubc1d\uac8c",
    "menu.theme.system": "\uc790\ub3d9",
    "panel.audit.cue_failed": "\uc810\uac80\uc744 \uc694\uccad\ud558\uc9c0 \ubabb\ud588\uc5b4\uc694 (HTTP {n})",   # could not cue the audit (HTTP {n})
    "panel.audit.cue_signin": "\uc810\uac80\uc744 \uc694\uccad\ud558\uc9c0 \ubabb\ud588\uc5b4\uc694: \ub2e4\uc2dc \ub85c\uadf8\uc778\ud558\uc138\uc694",   # could not cue the audit: sign in again
    "panel.audit.cued": "\uc810\uac80 \uc694\uccad\ud568",   # audit cued
    "panel.audit.dash_help": "\ub300\uc2dc(-)\ub294 \uadf8 \uadf8\ub8f9\uc774 \ubc1c\uacac \uae30\ub85d\uc744 \ub0a8\uae30\uc9c0 \uc54a\ub294\ub2e4\ub294 \ub73b\uc774\uc5d0\uc694.",   # A dash means the group keeps no findings log.
    "panel.audit.group.dates": "\ub0a0\uc9dc",   # Dates
    "panel.audit.group.filing": "\ub4f1\ub85d",   # Filing
    "panel.audit.group.fleet": "\uba38\uc2e0\uacfc \uc11c\ube44\uc2a4",   # Fleet and services
    "panel.audit.group.pages": "\ud398\uc774\uc9c0\uc640 agent",   # Pages and agents
    "panel.audit.group.proof": "\uadfc\uac70\uc640 \ud328\ud134",   # Proof and patterns
    "panel.audit.group.silence": "\ubb34\uc751\ub2f5",   # Silence
    "panel.audit.group.text": "\uae00\uacfc \uaddc\uce59",   # Text and rules
    "panel.audit.group.wording": "\ud45c\ud604",   # Wording
    "panel.audit.h_audits": "\uc810\uac80",   # audits
    "panel.audit.h_found": "\ubc1c\uacac, 24\uc2dc\uac04",   # found, 24 h
    "panel.audit.http": "HTTP {n}",   # HTTP {n}
    "panel.audit.name": "\uc810\uac80 \u2197",   # Audits ↗
    "panel.audit.note.off": "\u2013 \ubc1c\uacac \uae30\ub85d \uaebc\uc9d0",   # – the findings log is off
    "panel.audit.note.unlogged": "\u2013 \ubc1c\uacac \uae30\ub85d \uc5c6\uc74c",   # – keeps no findings log
    "panel.audit.now": "\uc9c0\uae08 \uc810\uac80",   # Audit now
    "panel.audit.running": "\uc810\uac80 \uc911\u2026",   # Audit running…
    "panel.audit.running_since": "{at}\ubd80\ud130 \uc810\uac80 \uc911\u2026",   # Audit running since {at}…
    "panel.audit.unfinished": "\ub9c8\uc9c0\ub9c9 \uc810\uac80\uc774 \ub05d\ub098\uc9c0 \uc54a\uc558\uc5b4\uc694",   # Last audit did not finish
    "panel.audit.unreachable": "stackshot\uc5d0 \uc5f0\uacb0\ud560 \uc218 \uc5c6\uc5b4\uc694",   # could not reach stackshot
    "panel.button": "\uc694\uc57d \ud328\ub110",   # Summary panel
    "panel.close": "\uc694\uc57d \ud328\ub110 \ub2eb\uae30",   # Close summary panel
    "panel.grip_tip": "\ub04c\uc5b4\uc11c \uc62e\uae30\uace0, \ub20c\ub7ec\uc11c \uc774\ub3d9 \uba54\ub274 \uc5f4\uae30",   # Drag to move; click for the move menu
    "panel.hide": "\uc694\uc57d \ud328\ub110 \uc228\uae30\uae30",   # Hide summary panel
    "panel.move.bottom": "\ub9e8 \uc544\ub798\ub85c",   # Move to bottom
    "panel.move.down": "\uc544\ub798\ub85c",   # Move down
    "panel.move.top": "\ub9e8 \uc704\ub85c",   # Move to top
    "panel.move.up": "\uc704\ub85c",   # Move up
    "panel.move_for": "{label} \uc62e\uae30\uae30",   # Move {label}
    "panel.move_menu": "\uc139\uc158 \uc62e\uae30\uae30",   # Move section
    "panel.move_section": "{label} \uc139\uc158 \uc62e\uae30\uae30",   # Move {label} section
    "panel.moved": "{label} \uc704\uce58: {n}\uac1c \uc911 {pos}\ubc88\uc9f8",   # {label} moved to position {pos} of {n}
    "panel.order_failed": "\uc774 \ud398\uc774\uc9c0\uc5d0\uc11c\ub294 \uc21c\uc11c\uac00 \ubc14\ub00c\uc5c8\uc9c0\ub9cc \uc800\uc7a5\ub418\uc9c0 \uc54a\uc558\uc5b4\uc694. \uc5f0\uacb0\uc744 \ud655\uc778\ud558\uace0 \ub2e4\uc2dc \uc62e\uaca8 \ubcf4\uc138\uc694.",   # The order is changed on this page but was not saved. Check the conn...
    "panel.order_signin": "\uc774 \ud398\uc774\uc9c0\uc5d0\uc11c\ub294 \uc21c\uc11c\uac00 \ubc14\ub00c\uc5c8\uc9c0\ub9cc \uc800\uc7a5\ub418\uc9c0 \uc54a\uc558\uc5b4\uc694. \uc720\uc9c0\ud558\ub824\uba74 \ubcf4\ub4dc\uc5d0 \ub85c\uadf8\uc778\ud558\uc138\uc694.",   # The order is changed on this page but was not saved: sign in to the...
    "panel.pin": "\uc694\uc57d \ud328\ub110 \uace0\uc815",   # Pin summary panel
    "panel.projects.many": "\ud504\ub85c\uc81d\ud2b8 {n}\uac1c",   # {n} projects
    "panel.projects.one": "\ud504\ub85c\uc81d\ud2b8 {n}\uac1c",   # {n} project
    "panel.runners.unused": "\uc774 \ubcf4\ub4dc\uc5d0\uc11c\ub294 \uc4f0\uc9c0 \uc54a\uc544\uc694",   # not used on this board
    "panel.sec.audit-panel": "\uc810\uac80",   # Audit
    "panel.sec.machines": "\uba38\uc2e0",   # Machines
    "panel.sec.projects-panel": "\ud504\ub85c\uc81d\ud2b8",   # Projects
    "panel.sec.runners": "Runners",   # Runners
    "panel.show": "\uc694\uc57d \ud328\ub110 \ubcf4\uc774\uae30",   # Show summary panel
    "panel.title": "\uc694\uc57d",   # Summary
    "sent.askwaits_home": "\ubcf4\ub0b4\uc9c0 \ubabb\ud588\uc5b4\uc694: \uc774 \ud56d\ubaa9\uc5d0 \uc5f4\ub9b0 \uc9c8\ubb38\uc774 \uc788\uc5b4\uc11c \uc544\uc9c1 \uc644\ub8cc\ub85c \uae30\ub85d\ud560 \uc218 \uc5c6\uc5b4\uc694. \ud56d\ubaa9\uc744 \uc5f4\uc5b4 \uba54\ubaa8\ub97c \ub0a8\uae30\uc138\uc694.",   # Nothing sent: a question on this item is still open, so Done cannot...
    "sent.closed": "\ubcf4\ub0b4\uc9c0 \ubabb\ud588\uc5b4\uc694: \ud56d\ubaa9\uc774 \ub2eb\ud614\uc5b4\uc694.",   # Nothing sent: the item is closed.
    "sent.closednote": "\ub313\uae00\ub85c \ubcf4\ub0c8\uc5b4\uc694: \ud56d\ubaa9\uc774 \ub2eb\ud600 \uc788\uc5b4\uc11c \uba54\ubaa8\ub294 \ub313\uae00\ub85c \ub0a8\uc558\uc5b4\uc694.",   # Sent as a comment: the item is closed, and your note is on it.
    "sent.comment": "\ubcf4\ub0c8\uc5b4\uc694: \ub313\uae00\uc774 \ud56d\ubaa9\uc5d0 \ub2ec\ub838\uace0 \ud56d\ubaa9\uc758 agent\uc5d0\uac8c \uc54c\ub838\uc5b4\uc694.",   # Sent: your comment is on the item and the agent on it has been told.
    "sent.decision": "\ubcf4\ub0c8\uc5b4\uc694: \ub2f5\uc774 \ud56d\ubaa9\uc5d0 \ub0a8\uc558\uace0, \ub0b4 \ucc28\ub840\uc5d0\uc11c \ube60\uc84c\uace0, \ud56d\ubaa9\uc758 agent\uc5d0\uac8c \uc54c\ub838\uc5b4\uc694.",   # Sent: your answer is on the item, it has left your queue, and the a...
    "sent.done": "\uc644\ub8cc: \ud56d\ubaa9\uc774 \ub2e4\uc74c mover\uc5d0\uac8c \ub118\uc5b4\uac00\uc694.",   # Done: the item goes on to its next mover.
    "sent.donenote": "\uc644\ub8cc: \ud56d\ubaa9\uc774 \ub2e4\uc74c mover\uc5d0\uac8c \ub118\uc5b4\uac00\uace0 \uba54\ubaa8\ub3c4 \ud568\uaed8 \uac14\uc5b4\uc694.",   # Done: the item goes on to its next mover, and your note went along.
    "sent.empty": "\ubcf4\ub0b4\uc9c0 \ubabb\ud588\uc5b4\uc694: \uc0c1\uc790\uc5d0 \ub0b4\uc6a9\uc744 \uc4f0\uac70\ub098 \uc120\ud0dd\uc9c0\ub97c \uace0\ub974\uc138\uc694.",   # Nothing sent: write something in the box, or pick an option.
    "sent.emptynote": "\ubcf4\ub0b4\uc9c0 \ubabb\ud588\uc5b4\uc694: \uba54\ubaa8\ub97c \uc368\uc57c \ubcf4\ub0bc \uc218 \uc788\uc5b4\uc694.",   # Nothing sent: write a note to send it.
    "sent.keyitem": "\ubcf4\ub0b4\uc9c0 \ubabb\ud588\uc5b4\uc694: \ud0a4\uc5d0 \uad00\ud55c \uc9c8\ubb38\uc5d0\ub294 \uc9c8\ubb38\ubc1b\uc740 \uc0ac\ub78c\ub9cc \ub2f5\ud558\uac70\ub098 \ub313\uae00\uc744 \ub2ec \uc218 \uc788\uc5b4\uc694.",   # Nothing sent: only the person asked can answer or comment on a question about a key.
    "sent.nomover": "\ub2e4\uc74c\uc5d0 \uc774\uc5b4\ubc1b\uc744 \ucabd\uc774 \uc815\ud574\uc9c0\uc9c0 \uc54a\uc544 \uc544\ubb34\uac83\ub3c4 \uae30\ub85d\ud558\uc9c0 \ubabb\ud588\uc5b4\uc694. \ub313\uae00\uc744 \ub0a8\uae30\uc138\uc694.",   # Nobody is set to take this item next, so nothing was recorded. Writ...
    "sent.nostep_home": "\ubcf4\ub0b4\uc9c0 \ubabb\ud588\uc5b4\uc694: \ud56d\ubaa9\uc5d0 \ub354\ub294 \ub0b4 \ub2e8\uacc4\uac00 \uc5c6\uc5b4\uc694. \ud56d\ubaa9\uc744 \uc5f4\uc5b4 \ub2e4\uc2dc \uc77d\uc5b4 \ubcf4\uc138\uc694.",   # Nothing sent: the item has no step for you any more; open the item ...
    "sent.notyours_home": "\ubcf4\ub0b4\uc9c0 \ubabb\ud588\uc5b4\uc694: \ub2e4\ub978 \uba64\ubc84\uc5d0\uac8c \ubb3c\uc740 \uc9c8\ubb38\uc774\uc5d0\uc694. \ud56d\ubaa9\uc744 \uc5f4\uc5b4 \uba54\ubaa8\ub97c \ub0a8\uae30\uc138\uc694.",   # Nothing sent: this is asked of another member; open the item to lea...
    "sent.partdone": "\uc644\ub8cc: \ub0b4 \ub2e8\uacc4\uc5d0 \uccb4\ud06c\ud588\uc5b4\uc694. \uc5f4\ub9b0 \ub2e8\uacc4\uac00 \ub0a8\uc544 \uc788\uc5b4\uc11c \ud56d\ubaa9\uc740 \uadf8\ub300\ub85c \uc788\uc5b4\uc694.",   # Done: your step is ticked. The item stays where it is for the steps...
    "sent.stale_home": "\ubcf4\ub0b4\uc9c0 \ubabb\ud588\uc5b4\uc694: \ub2f5\uc774 \ub3c4\ucc29\ud558\uae30 \uc804\uc5d0 \uc9c8\ubb38\uc774 \ubc14\ub00c\uc5c8\uc5b4\uc694. \ud56d\ubaa9\uc744 \uc5f4\uc5b4 \ub2e4\uc2dc \uc77d\uc5b4 \ubcf4\uc138\uc694.",   # Nothing sent: the ask changed before your answer arrived; open the ...
    "sent.stalenote_home": "\ub313\uae00\ub85c \ubcf4\ub0c8\uc5b4\uc694: \ub2f5\uc774 \ub3c4\ucc29\ud558\uae30 \uc804\uc5d0 \uc9c8\ubb38\uc774 \ubc14\ub00c\uc5b4\uc11c \uba54\ubaa8\ub294 \ud56d\ubaa9\uc5d0 \ub313\uae00\ub85c \ub0a8\uc558\uc5b4\uc694. \ud56d\ubaa9\uc744 \uc5f4\uc5b4 \ub2e4\uc2dc \uc77d\uc5b4 \ubcf4\uc138\uc694.",   # Sent as a comment: the ask changed before your answer arrived, so y...
    "sent.stepreply": "\ubcf4\ub0c8\uc5b4\uc694: \uba54\ubaa8\uac00 \ud56d\ubaa9\uc5d0 \ub0a8\uc558\uace0 \ub2e4\uc74c mover\uac00 \ubc1b\uc558\uc5b4\uc694. \ub2e8\uacc4\ub97c \ub05d\ub0bc\uc9c0\ub294 mover\uac00 \uc815\ud558\uace0, \uc9c8\ubb38\uc774\uc5c8\ub2e4\uba74 \ud56d\ubaa9\uc744 \ub0b4\uac8c \ub3cc\ub824\uc918\uc694.",   # Sent: your note is on the item and its next mover has it. It decide...
    "sent.toolong": "\ubcf4\ub0b4\uc9c0 \ubabb\ud588\uc5b4\uc694: \uae00\uc774 \ub108\ubb34 \uae38\uc5b4\uc694.",   # Nothing sent: the text is too long.
    "state.agent": "agent \uc791\uc5c5 \uc911",   # On agent
    "state.closed": "\ub2eb\ud798",   # Closed
    # the Closed page and the item brief (the review page, the panel and an old item link's sheet): the live file's wording, so a Korean screenshot of them holds no English
    "closed.new": "\uc2e0\uaddc",   # New
    "closed.new_none": "\uc5d0\uc774\uc804\ud2b8\uac00 \uc644\ub8cc\ud55c \ud56d\ubaa9 \uc911 \ud655\uc778\ud560 \uac83\uc774 \uc5c6\uc5b4\uc694.",   # Nothing an agent closed is waiting here.
    "closed.new_help": "\uc5d0\uc774\uc804\ud2b8\uac00 \uc644\ub8cc\ud55c \ud56d\ubaa9\uc774\uc5d0\uc694. \ucd5c\uc2e0\uc21c\uc774\uace0, \uc9c0\uc6b8 \ub54c\uae4c\uc9c0 \uc774 \ud398\uc774\uc9c0\uc5d0 \ub0a8\uc544\uc694.",   # What agents closed, newest first. An entry stays on this page until you clear it.
    "closed.last14": "\ucd5c\uadfc 14\uc77c",   # Last 14 days
    "closed.last14_note": "\ucd5c\uadfc 14\uc77c \ub3d9\uc548 \uc644\ub8cc\ub41c \ud56d\ubaa9\uc774\uc5d0\uc694. \ucd5c\uc2e0\uc21c\uc774\uc5d0\uc694.",   # Items closed in the last 14 days, newest first.
    "closed.clear_all": "\ubaa8\ub450 \uc9c0\uc6b0\uae30",   # Clear all
    "closed.showing": "\uc804\uccb4 {n}\uac74 \uc911 {first}~{last}\ubc88\uc9f8\ub97c \ubcf4\uc5ec\uc918\uc694.",   # Showing {first} to {last} of {n}.
    "closed.pager": "\ucd5c\uadfc 14\uc77c \ud398\uc774\uc9c0",   # Last 14 days pages
    "closed.newer": "\ucd5c\uc2e0",   # Newer
    "closed.older": "\uc774\uc804",   # Older
    "closed.page_of": "{pages}\ucabd \uc911 {page}\ucabd",   # Page {page} of {pages}
    "boards.closed.title": "\uc644\ub8cc",   # Closed
    "boards.closed.open": "\uc774 \ubcf4\ub4dc\uc758 \uc644\ub8cc \ud398\uc774\uc9c0\ub97c \uc5f4\uc5b4 \ud655\uc778\ud558\uace0 \ube44\uc6c1\ub2c8\ub2e4",   # Open this board's Closed page to review and clear
    "boards.closed.older": "\ub354 \uc774\uc804\uc5d0 \uc644\ub8cc\ub41c \ud56d\ubaa9\uc740 \uc774 \ubcf4\ub4dc\uc758 \uc644\ub8cc \ud398\uc774\uc9c0\uc5d0\uc11c \ubcfc \uc218 \uc788\uc2b5\ub2c8\ub2e4",   # Older closes are on this board's Closed page
    "menu.name": "\uba54\ub274",   # Menu
    "menu.show": "\uba54\ub274 \uc5f4\uae30",   # Show the menu
    "menu.search": "\uac80\uc0c9",   # Search
    "menu.chat": "\ucc44\ud305",   # Chat
    "menu.group.board": "\ubcf4\ub4dc",   # Board
    "menu.open": "\uc5f4\ub9b0 \ud56d\ubaa9",   # Open items
    "menu.done": "\uc644\ub8cc",   # Closed
    "menu.projects": "\ud504\ub85c\uc81d\ud2b8",   # Projects
    "menu.canvas": "\uce94\ubc84\uc2a4",   # Canvas
    "menu.group.sessions": "\uc138\uc158",   # Sessions
    "menu.overview": "\uac1c\uc694",   # Overview
    "menu.jobs": "\uc608\uc57d \uc791\uc5c5",   # Scheduled jobs
    "menu.shell": "\uc178",   # Shell
    "menu.soon": "{name} \ud654\uba74\uc740 \uc544\uc9c1 \uc124\uc815\ub418\uc9c0 \uc54a\uc558\uc5b4\uc694. \ubcf8\uc778 \uba38\uc2e0\uacfc \ud568\uaed8 \uc81c\uacf5\ub3fc\uc694.",   # {name} is not set up yet. It comes with your own machine.
    "page.none": "\uc5c6\uc74c",   # none
    "item.no_outcome": "\uacb0\uacfc \uae30\ub85d \uc5c6\uc74c",   # no outcome recorded
    "state.dropped": "\ucde8\uc18c",   # Dropped
    "state.superseded": "\ub300\uccb4\ub428",   # Superseded
    "item.ask.decide": "\uacb0\uc815",   # Decide
    "item.ask.recommend": "\ucd94\ucc9c",   # Recommend
    "item.ask.stakes": "\uc601\ud5a5",   # Stakes
    "item.ask.by": "\uae30\ud55c",   # By
    "home.pick_hint": "\uc120\ud0dd\uc9c0\ub97c \uace0\ub974\uac70\ub098 \uba54\ubaa8\ub97c \uc4f0\uc138\uc694",   # Pick an option or write a note
    "brief.help": "\uc704\uc5d0\uc11c\ubd80\ud130 \ubaa9\ud45c, \uc9c0\ub09c \uc77c, \uc9c0\uae08 \ud560 \uc77c\uc774\ub098 \uacb0\uacfc, \ub2e4\uc74c \uc21c\uc11c\uc785\ub2c8\ub2e4. \uadf8\ub9bc\uc774 \ud544\uc694\ud55c \ud56d\ubaa9\uc774\uba74 \uc120\ud0dd\uc9c0 \uc704\uc5d0 canvas\uac00 \ub098\uc635\ub2c8\ub2e4. \uc804\uccb4 \uae30\ub85d\uc740 \uc81c\ubaa9\uc744 \ub204\ub974\uba74 \ub098\uc635\ub2c8\ub2e4.",   # This is the brief of one item, from the top...
    "brief.box.todo": "\ud574 \uc8fc\uc2e4 \uc77c",   # Your to-do
    "brief.box.decide": "\uacb0\uc815\ud574 \uc8fc\uc138\uc694",   # Please decide
    "brief.box.now": "\uc9c0\uae08",   # Now
    "brief.part.question": "\uc9c8\ubb38",   # Question
    "brief.part.recommendation": "\ucd94\ucc9c",   # Recommendation
    "brief.part.next": "\ub2e4\uc74c",   # Next
    "brief.part.risk": "\uc704\ud5d8",   # Risk
    "brief.part.now": "\uc9c0\uae08",   # Now
    "brief.part.check": "\ud655\uc778",   # How to check
    "brief.part.said": "\ucc98\uc74c \ub9d0\ud55c \uacf3",   # First said
    "brief.part.answer": "\ub2f5",   # Answer
    "brief.result": "\uacb0\uacfc",   # Result
    "brief.result.done": "\uacb0\uacfc \u00b7 \ud574\uacb0\ub428",   # Result · Resolved
    "brief.result.dropped": "\uacb0\uacfc \u00b7 \ucde8\uc18c",   # Result · Dropped
    "brief.result.superseded": "\uacb0\uacfc \u00b7 \ud569\uccd0\uc9d0",   # Result · Merged
    "state.done": "\uc644\ub8cc",   # Done
    "state.release": "\ub9b4\ub9ac\uc2a4 \ub300\uae30",   # Queued for release
    "state.wait": "\ub300\uae30 \uc911",   # Waiting
    "state.you": "\ub0b4 \ucc28\ub840",   # Your move
}


# The renderings the look check opens and the scenario fetches: (scope name, person, address, whether the page's title names the chips' selection: a person on several boards).
# `/?board=harbor` is one name in `?board=`, the board's place in the one home; `/harbor/` and the bare `/harbor` redirect to it (they must answer, not "not found"); the solo person is on one board.
SCOPES = (
    ("all", ADA, "/", True),
    ("one", ADA, "/?board=harbor", True),
    ("two", ADA, "/?board=harbor,sidekick", True),
    ("board", ADA, "/harbor/", True),
    ("bare", ADA, "/harbor", True),
    ("solo-all", DEE, "/", False),
    ("solo-board", DEE, "/harbor/", False),
)
NAV = {"accept": "text/html", "sec-fetch-mode": "navigate", "sec-fetch-dest": "document", "sec-fetch-site": "none"}      # what a browser sends to open a page


def edge(path: str) -> bool:
    """Whether `path` is the other board's address: the edge (a proxy in front of the servers) routes it to that board's server, so this one does not answer it; a check stands in for it."""
    return re.match(rf"^/{OTHER_NAME}(/|$|\?)", path) is not None


def _held_port() -> socket.socket:
    """A socket bound to a port of its own, handed to its server later: no other server can take the port."""
    s = socket.socket(); s.bind(("127.0.0.1", 0)); return s


class Env:
    def __init__(self):
        self.kor = dict(KOR)
        self.base = ""
        self.tmp = ""
        self.opens = []         # (what, ...) of the stand-in's own requests, for the caller

    def cookie(self, who: str = ADA) -> dict:
        from stackshot.web.auth import signin as _signin
        return {"name": _signin._UI_COOKIE, "value": _signin._ui_sign(json.dumps({"email": who, "exp": time.time() + 3600})), "url": self.base}

    def stop(self) -> None:
        for s in self._stops:
            try: s()
            except Exception: pass


def start() -> Env:
    env = Env(); env._stops = []
    tmp = _scratch.mkdtemp(prefix="homelook-"); T = pathlib.Path(tmp); env.tmp = tmp
    server_sock, stand_sock = _held_port(), _held_port()
    server_port, stand_port = server_sock.getsockname()[1], stand_sock.getsockname()[1]
    env.base = f"http://127.0.0.1:{server_port}"
    SECRET = "[masked secret]" + "s" * 32
    (T / "members.json").write_text(json.dumps({"ada": {"boards": [OWN, OTHER], "emails": [ADA], "display_name": ADA_NAME}, "dee": {"boards": [OWN], "emails": [DEE]}}), encoding="utf-8")
    (T / "board-addresses.json").write_text(json.dumps({OWN: OWN_NAME, OTHER: OTHER_NAME}), encoding="utf-8")
    (T / "locales").mkdir()
    (T / "locales/ko.json").write_text(json.dumps(KOR, ensure_ascii=True), encoding="utf-8")
    for d in ("secrets", "store/a", "fleet/a", "state", "brain/projects", "touch"): (T / d).mkdir(parents=True, exist_ok=True)
    (T / "secrets/identity").write_text(SECRET)
    (T / f"secrets/{OTHER}-token").write_text("token-beta-" + "t" * 40)
    (T / f"secrets/{OWN}-token").write_text("token-alpha-" + "t" * 40)
    for f in (T / "secrets").iterdir(): f.chmod(0o600)
    # each person reads the pages in Korean
    (T / "state/ui-prefs.json").write_text(json.dumps({"users": {ADA: {"lang": "ko"}, DEE: {"lang": "ko"}}}), encoding="utf-8")

    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml = _instance.set_person(toml, "ada")
    board = f"http://127.0.0.1:{server_port}"
    for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[work] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{board}"'), (r'(?m)^base_url = "[^"]*"', f'base_url = "{board}"'),
                     (r'(?m)^emails = \[[^\]]*\]', f'emails = ["{ADA}"]'), (r'(?m)^ui_open = true', 'ui_open = false'), (r'(?m)^panel = true', 'panel = false')):
        toml, n = re.subn(pat, rep, toml); assert n == 1, pat
    assert re.search(r"(?m)^# locale_dir = ", toml), "the example config has no locale_dir line to turn on"
    toml = re.sub(r'(?m)^# locale_dir = "[^"]*"', f'locale_dir = "{tmp}/locales"', toml, count=1)
    toml += f'''
[behind_frontdoor]
members_file = "{tmp}/members.json"
board_name = "{OWN}"
identity_secret_file = "{tmp}/secrets/identity"

[frontdoor]
identity_header = "x-forwarded-user"
identity_secret_file = "{tmp}/secrets/identity"
members_file = "{tmp}/members.json"

[[frontdoor.backends]]
name = "{OWN}"
url = "http://127.0.0.1:{server_port}/mcp"
token_file = "{tmp}/secrets/{OWN}-token"

[[frontdoor.backends]]
name = "{OTHER}"
url = "http://127.0.0.1:{stand_port}/mcp"
token_file = "{tmp}/secrets/{OTHER}-token"
'''
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n", encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)

    BUILD = "00000000-0000-4000-8000-000000000001"
    now = time.time(); H = 3600; D = 86400
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "box-a", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({BUILD: {"name": "alpha-build", "machine": "a", "seen": now}}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "work", "tags": [], "type": "project", "session": "alpha-build",
        "agents": {"alpha-build": "builds it"}, "back_agents": {"alpha-build": "builds it"}, "status": "active", "board": [], "board_open": 0}}}))
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")

    def item(i, subject, age, confirmed_ago=None, **meta):
        meta = {"owner": BUILD, "project": "projects/alpha", **meta}
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": subject, "description": "- A fixture item.", "status": "open", "updated": now - age, "state_updated": now - age,
                                                        "confirmed": now - (age if confirmed_ago is None else confirmed_ago), "metadata": meta}))
    ASK = "Decide: {q}? · Recommend: yes · Stakes: low · By: Mon"
    item(1, "[work] harbor agent job one", 3 * H, mover="alpha-build", next="alpha-build: build it")
    item(2, "[work] harbor decision about the launch", 6 * D, needs=["decision"], ask=ASK.format(q="ship the launch"), next="ada: decide the launch")
    item(3, "[work] harbor decision about the copy", 1 * H, needs=["decision"], ask=ASK.format(q="ship the copy"), next="ada: decide the copy")
    item(4, "[work] harbor blocked item", 2 * D, after=["a1"], next="alpha-build: continue once a1 is done")
    item(5, "[work] harbor agent job two", 7 * H, mover="alpha-build", next="alpha-build: write it")
    item(6, "[work] harbor step to run", 5 * H, state="your-step", step="ada: run the deploy command", owner_step="ada: run the deploy command", next="ada: run the deploy command")
    # an agent item whose confirm (20 minutes ago) is newer than its last progress (two hours ago): its Last activity row says `Confirmed <time>` after the row's own words (the other items' confirm is as old as their update)
    item(8, "[work] harbor agent job confirmed after its last progress", 3 * H, confirmed_ago=20 * 60, mover="alpha-build", next="alpha-build: keep going", last_activity={"at": now - 2 * H, "kind": "update", "what": "the build is half done"})
    (T / "store/a/7.json").write_text(json.dumps({"id": "7", "subject": "[work] harbor shipped item", "description": "- A fixture item.", "status": "completed", "updated": now - 2 * D, "state_updated": now - 2 * D,
                                                  "confirmed": now - 2 * D, "metadata": {"owner": BUILD, "project": "projects/alpha", "outcome": "done", "reason": "the thing shipped", "needs": []}}))
    (T / "store/next-id").write_text("40"); (T / "store/anchors.json").write_text("{}")
    git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
    git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")
    logging.disable(logging.INFO)
    sys.path.insert(0, STACK)

    import uvicorn
    from starlette.applications import Starlette
    from starlette.responses import JSONResponse, PlainTextResponse
    from starlette.routing import Route
    from stackshot.web import server, all_boards as _ab, home_rows as _rows, publish as _web_publish
    from stackshot.core import frontdoor_identity as _ident
    from stackshot.service import store as _svcstore, writes as _writes
    from stackshot.web.auth import signin as _signin
    from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route
    _env.no_publish()
    _signin._ui_client_id = lambda: "test-client"
    _env.sign_in("google")
    with _writes.ITEM_LOCK:
        for k in ("1", "2", "3", "4", "5", "6", "7", "8"):
            _writes.save(f"a{k}", _svcstore._load(f"a{k}"))

    def other_board_rows(lang: str = "") -> dict:
        """The rows as the other board's own server draws them: the same renderer's rows, its own words in them, in the language asked for (as web/routes/door_home.py does)."""
        from stackshot.web import i18n as _i18n
        with _i18n.use(_i18n.norm(lang)):
            d = json.loads(json.dumps(_rows.read(_rows.viewer_of(ADA))).replace("harbor ", OTHER_NAME + " "))
        return d

    async def lists(request):
        who = _ident.verify(SECRET.encode(), request.headers.get(_ident.HEADER))
        if not who or request.headers.get("authorization") != "Bearer token-beta-" + "t" * 40:
            return PlainTextResponse("refused", status_code=403)
        env.opens.append(("home-rows", who))
        return JSONResponse(other_board_rows(request.query_params.get("lang", "")))

    def serve(app, sock):
        srv = uvicorn.Server(uvicorn.Config(app, log_level="critical", lifespan="auto"))
        th = threading.Thread(target=srv.run, kwargs={"sockets": [sock]}, daemon=True); th.start()
        for _ in range(200):
            if srv.started: break
            time.sleep(0.05)
        if not srv.started: raise SystemExit("a test server did not start")
        env._stops.append(lambda: (setattr(srv, "should_exit", True), setattr(srv, "force_exit", True), th.join(5)))

    serve(Starlette(routes=[Route("/frontdoor/home-rows", lists)]), stand_sock)
    _ab.TIMEOUT_SECONDS = 60.0      # the checks on this board are about what the page draws: a slow machine must not turn a board's rows into "slow" (tests/all_boards_scenario.py covers that)
    serve(server.mcp.http_app(), server_sock)
    from stackshot.web import ui as _ui
    assert _ui.PREFIX == "/" + OWN_NAME, f"the board's own address is not the prefix: {_ui.PREFIX!r}"
    return env


def english() -> set[str]:
    """The English text of each key the Korean values replace (the words that must not be left on a Korean page)."""
    from stackshot.web import i18n
    return {i18n.EN[k] for k, v in KOR.items() if i18n.EN.get(k) != v}


def other_board_section(n) -> bool:
    """A section the other board's server drew (the rows of `sidekick`): its words are that server's, not this page's language."""
    if n.tag == "details":      # a state section's sub-section for a board (`home.<state>.<board>`)
        fold = n.attrs.get("data-fold", "")
        parts = fold.split(".")
        return len(parts) == 3 and parts[0] == "home" and parts[2] not in ("", OWN_NAME)
    return n.tag == "section" and n.attrs.get("id", "").startswith("board-") and n.attrs.get("id") != "board-" + OWN_NAME
