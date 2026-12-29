#!/usr/bin/env python3
"""Which browser checks a pull request needs (the `plan` job of .github/workflows/browser.yml).

Standard library only. The checks are the ones that need a Chromium download, so they run in their own workflow and only when what
they cover can have changed; FILTERS is what each check's own workflow listed under `paths:` before they were joined, kept as it was.

    printf '%s\\n' <changed path>... | EVENT=pull_request python3 tools/browser_plan.py     -> one `<check>=true|false` line per check

EVENT is the workflow's event name. pull_request: a check runs when a changed path matches its filter, and every check runs when the
workflow, its setup or this file changed. workflow_dispatch: every check runs, or none when CHECK names one check to try (that run
is the workflow's `one-check` job). merge_group: only `brief`, as brief.yml did (a merge-queue entry has no pull request diff, and
the other checks gate nothing there). The paths are on stdin, one per line."""
import os, re, sys

COMMON = ("stackshot.example.toml", "tests/_*.py", "tests/run-suite", "pyproject.toml", "uv.lock")
FILTERS = {
    "account_pages": ("stackshot/web/**", "tests/account_pages_check.py", "tests/runners_hold_check.py", "tests/runners_graph_check.py", "tests/runners_slots_check.py") + COMMON,      # Runners and Audits at 1280 and 390 px, light and dark: the account title, no board counts or chips, no sideways scroll
    "all_boards": ("stackshot/web/**", "shared/**", "tests/all_boards_check.py", "tests/down_board_check.py", "tests/item_address_check.py", "tests/header_search_check.py", "tests/live_redraw_check.py") + COMMON,
    "answer_frame": ("stackshot/**", "tests/answer_frame_check.py", "tests/answer_frame_stub.py") + COMMON,
    "brief": ("stackshot/**", "tests/brief_check.py", "tests/brief_perf_check.py") + COMMON,
    "canvas": ("stackshot/**", "tests/embedded_links_check.py", "tests/canvas_check.py", "tests/decision_block_check.py") + COMMON,
    "explain": ("stackshot/web/**", "shared/**", "tests/explain_check.py") + COMMON,
    "fragment": ("stackshot/web/**", "tests/fragment_check.py") + COMMON,      # the board root and the item page as content-only fragments for a shell (docs/board-ui.md), and the init entry
    "font_slices": ("stackshot/web/**", "fonts/**", "tests/font_slices_check.py") + COMMON,      # which slices of the code font an item page downloads at 390 px, and which face draws it
    "home_look": ("stackshot/web/**", "stackshot/core/**", "shared/**", "tests/home_look_check.py", "tests/dark_default_check.py", "tests/hcard_height_check.py", "tests/home_step_command_check.py", "tests/home_step_send_check.py") + COMMON,
    "memo_box_attach": ("stackshot/web/**", "shared/**", "tests/memo_box_attach_check.py") + COMMON,      # the files of a note in a note box, at 1000 and 390 px
    "member_pages": ("stackshot/web/**", "shared/sala-menu.json", "tests/member_pages_check.py") + COMMON,      # home, Closed, a refusal and the left menu as a member of another board than the server's own, at 390 and 1280 px
    "invite_expiry": ("stackshot/web/**", "stackshot/core/**", "tests/invite_expiry_check.py") + COMMON,      # what a person reads at the web sign-in when their invitation has run out, at 390 and 1280 px
    "link_chips": ("stackshot/web/**", "stackshot/model/ref_links.py", "shared/**", "stackshot.example.toml.d/**", "tests/link_chips_check.py") + COMMON,      # the reference-link chips of a decision on the home row, the item page and the side panel, at 390 and 1280 px, light and dark
    "main_user": ("stackshot/web/**", "stackshot/core/**", "stackshot/service/**", "shared/**", "tests/main_user_check.py") + COMMON,
    "item_flows": ("stackshot/**", "shared/**", "tests/panel_order_check.py", "tests/rendered_line_check.py", "tests/panel_history_check.py", "tests/home_sent_notice_link_check.py", "tests/answer_back_check.py", "tests/home_send_folds_check.py") + COMMON,      # what a person does on an item and the home page: the panel, a send, the header
    "phone_width": ("stackshot/**", "shared/**", "tests/phone_width_check.py") + COMMON,      # the pages at phone and PC widths, light and dark: no sideways scroll, the order, the panel, the buttons
    "pending_buttons": ("stackshot/web/**", "stackshot/service/**", "shared/**", "tests/pending_buttons_check.py") + COMMON,
    "release_stage": ("stackshot/web/**", "stackshot/core/**", "stackshot/audit/busy_hold.py", "shared/**", "tests/release_stage_check.py") + COMMON,      # a Queued for release row's stage, at 390 and 1280 px, light and dark
}
ALL_TRIGGERS = (".github/workflows/browser.yml", ".github/actions/browser-setup/**", "tools/browser_plan.py", "tools/browser_lanes.py")   # a change to the workflow itself runs every check
API_FILE_CAP = 3000      # the pull request files API lists at most this many; a list that long may be cut, so every check runs


def glob_re(pattern):
    """GitHub's paths syntax: `**` crosses a slash, `*` does not."""
    out = []; i = 0
    while i < len(pattern):
        if pattern.startswith("**", i): out.append(".*"); i += 2
        elif pattern[i] == "*": out.append("[^/]*"); i += 1
        else: out.append(re.escape(pattern[i])); i += 1
    return re.compile("".join(out) + r"\Z")


def matches(path, patterns):
    return any(glob_re(p).match(path) for p in patterns)


def plan(event, files=(), check=""):
    names = list(FILTERS)
    if event == "workflow_dispatch": return {n: not check for n in names}
    if event == "merge_group": return {n: n == "brief" for n in names}
    if event != "pull_request": raise ValueError(f"no plan for the event {event!r}")
    files = list(files)
    if len(files) >= API_FILE_CAP or any(matches(f, ALL_TRIGGERS) for f in files): return {n: True for n in names}
    return {n: any(matches(f, FILTERS[n]) for f in files) for n in names}


def main():
    files = [l.strip() for l in sys.stdin.read().splitlines() if l.strip()]
    for name, run in plan(os.environ.get("EVENT", ""), files, os.environ.get("CHECK", "")).items():
        print(f"{name}={'true' if run else 'false'}")


if __name__ == "__main__":
    main()
