# Notes on the maintenance scripts

What this page covers: the module notes of the scripts under `tools/` named below. Back to the [README](../README.md).

## tools/clean_text.py

tools/clean_text.py: commit messages, branch names, PR titles and PR bodies carry none of the instance owner's data.

Standard library only (Python 3.12+). CI runs it on every pull request (.github/workflows/clean-text.yml, which runs the base branch's copy, so a change to
it takes effect there once merged; so does tools/title_check.py); a person or a
commit-msg hook can run it on a message file or a branch name. CONTRIBUTING.md ("Commit and PR text") states the rule.

What is checked, line by line:
```text
  * generic patterns built in (they are no one's data): a board item id (board#N, board-tmp-<name>#N, and <board name>#N for the names in board_names()), a link to a
    board site's items/<n> path or its `/?item=<board>/<n>` address (a URL with a host);
  * attribution lines, which this public repository refuses (a push cannot be taken back, and GitHub keeps every pull
    request ref): a `Co-Authored-By:` trailer of any author, a `Claude-Session:` trailer, a claude.ai/claude.com session
    URL, and the "Generated with/by/using Claude" footer. A hit prints its kind and line number and does not repeat the line;
  * the deny list: Python regexes, one per line, case-insensitive, read from the environment variable CLEAN_TEXT_DENY
    (in CI the repository secret of that name, given to this one step only: a secret is masked in the logs, a variable
    is not), else the per-user file ${XDG_CONFIG_HOME:-$HOME/.config}/stackshot/clean-text-deny (for the git hooks and a
    person running the check). The list names the instance's machines, sessions, domains and owner, so it is the owner's
    data and is never written into the repository. Neither one (a fork's pull request gets no secret): only the generic
    patterns run, and the output says so in one line (not a failure). A deny pattern is never printed, and neither is the
    text of a line it hit: a hit names the field, the line number and the pattern's line number in the list ("deny pattern 3").
```
No line is exempt: every line of every field is read by the generic patterns, the attribution patterns and the deny list
alike. The one exception is the four commits of ATTRIBUTION_EXEMPT_SHAS (old commits on main with a Co-Authored-By line, met
only when a push walks all history), exempt from the attribution patterns alone. In CI only the pull request's own commits are
read (base..head), so older commits on main are never looked at.
The standard merge subjects ("Merge branch 'main' into \<branch>", "Merge pull request #N from \<owner>/\<branch>", and
`git pull`'s "Merge branch '\<x>' of \<url> into \<branch>") are skipped as the first line of a commit message, except that
the branch names in them are checked as branch names (the owner and the URL are not) and that the attribution patterns
read the whole subject.

```text
    python3 tools/clean_text.py --message-file F [--message-file G ...]   # a commit message file
    python3 tools/clean_text.py --message-stdin                            # a commit message on standard input
    python3 tools/clean_text.py --branch NAME                              # a branch name
    python3 tools/clean_text.py --title TEXT --body-file F                 # a PR title and body, before opening the PR
    python3 tools/clean_text.py --commits BASE..HEAD                       # every commit message of a range (git is run in the cwd)
    python3 tools/clean_text.py --new-commits SHA [--remote NAME]          # commits of SHA that remote NAME lacks (no NAME: all of them)
    python3 tools/clean_text.py --from-env                                 # CI: PR_TITLE, PR_BODY, PR_BRANCH, BASE_REV, HEAD_SHA
```
The git hooks in .githooks/ (core.hooksPath, see CONTRIBUTING.md) run it before a commit is made and before a push (and also run the machine-wide hook of the same name, when one is installed: the global core.hooksPath first, then the XDG hooks directory).
The modes combine. Exit 0: clean; 1: something matched; 2: the call itself is wrong (a bad deny pattern, an unreadable file,
a git failure).

## tools/deploy_unit.py

tools/deploy_unit.py: the fixed deploy step, run by units/stackshot-deploy.service from the server's own checkout (docs/deploy-unit.md).

```text
    python3 tools/deploy_unit.py                                  the unit: no arguments. Reads the deploy request from GitHub, deploys it, writes the records.
    python3 tools/deploy_unit.py write <target> <rollback|-> [<checkout>]  release.sh: write the request ref from <checkout> (default: the one this file is in). Prints the request id.
    python3 tools/deploy_unit.py result <id>                      release.sh: what the unit did with that request. Prints its output, exits with its status.
```

The request is a commit (empty tree, no parent) at the ref REF on origin. Its message is exactly

```text
    stackshot deploy request 1

    target <full commit id>        the commit to deploy
    rollback <full commit id | ->  where to go back to when that deploy fails; equal to target, the checkout elsewhere: go back to it now
    nonce <32 hex>
```

Whoever can push the ref can write a request, so the unit trusts it for nothing but a choice: the target and the rollback must be on origin/main's own line (its first parents, not a commit inside a merged branch), and before anything
moves each of them is either a commit this server knows as good (its HEAD, or its last-good record) or one on which the unit asks GitHub itself whether main's run passed (with the server's token where it has one). Anything else, an answer it cannot get included, is refused
and recorded. Standard library only.

## tools/docs_parts.py

tools/docs_parts.py: the docs that many pull requests edit are written in parts, and the page at the old path is generated from them.

docs/\<name>/NN-\<slug>.md are the parts of docs/\<name>.md: the header part (number 0, `00-header.md`, or `000-header.md` where the numbers are three digits) holds the H1 and
the intro, every other part is one unit (one bullet of a list page, one section of a headed page). The page is the parts joined in file-name order with nothing added or
removed, so each part keeps its own trailing blank line, and a part ends with a newline. Two pull requests that change two units change two files and no longer conflict.

The number of a part is its place in the page, and it is the only thing two pull requests that each add a part could share. The rule for a new part's number:
- Take a free number between the two parts the unit goes between, never "the next number": two pull requests that both take the next one collide. `front-door/` is
  numbered in steps of 10 (`010`, `020`, ...), so a unit between `120` and `130` is `125-<slug>.md`, and a second one `127-<slug>.md`.
- A number is 2 or 3 digits, the same width for every part of a doc, optionally followed by one letter (`NNa-<slug>.md`, which sorts after `NN-` and before `NN+1`: `-`
  sorts before a letter). The slug is lowercase letters, digits and hyphens.
- Every doc has its header part (number 0, `00-header.md` or `000-header.md`): this tool refuses a doc with none (the check below, and `--check`).
- No two parts of a doc have the same number: this tool refuses a doc where they do (the check below, and `--check`), and so does the build.
The page's text and headings are the parts' text: a link, an anchor or a test that reads docs/\<name>.md reads the generated page.

```text
    python3 tools/docs_parts.py [NAME ...]               write docs/<name>.md for each NAME (default: every split doc)
    python3 tools/docs_parts.py --check [NAME ...]       exit 1 when a page is not what its parts make (a part changed without regenerating, or the page edited by hand)
    python3 tools/docs_parts.py --out DIR [NAME ...]     write the pages into DIR instead of docs/ (a scenario compares them with the committed ones)
```

The pages are listed in `.github/single-writer-files`, so a pull request that edits one passes only when it is what this command writes (tools/single_writer.py).
Standard library only.

## tools/example_toml_parts.py

tools/example_toml_parts.py: stackshot.example.toml is the most edited file of the repo, so it is written in fragments and the file at the old path is generated from them.

stackshot.example.toml.d/NNN-\<table>.toml are the fragments of stackshot.example.toml: `000-header.toml` holds the comment header, every other fragment is one top-level
table in reading order, with its sub-tables ([github.moved], [runners.labels]) and its rows ([[members]], [[machines_panel.packages]]), the comment lines that go with a key
and the blank line that ends the table. The file is the fragments joined in file-name order with nothing added or removed, so each fragment keeps its own trailing blank
line, and a fragment ends with a newline. The numbers have three digits and run in steps of 10: a new table takes a free number between two (`015-x.toml` sits between
`010-` and `020-`), and the three digits keep the file-name order the numeric order. Two pull requests that change two tables change two fragments and no longer conflict.
The file's text is the fragments' text: a test, a regex patch or a reader of stackshot.example.toml (and the link tests/example_base.toml) reads the generated file.

```text
    python3 tools/example_toml_parts.py               write stackshot.example.toml
    python3 tools/example_toml_parts.py --check       exit 1 when the file is not what its fragments make (a fragment changed without regenerating, or the file edited by hand)
    python3 tools/example_toml_parts.py --out DIR     write the file into DIR instead of the repo root (a scenario compares it with the committed one)
```

The file is listed in `.github/single-writer-files`, so a pull request that edits it passes only when it is what this command writes (tools/single_writer.py).
Standard library only.

## tools/live_check.py

tools/live_check.py: the no-sign-in check of the public site, for after a release. Requests with no cookie, no redirect followed; one attempt takes under 30 s.

```text
    python3 tools/live_check.py --url https://board.example.org [--expect-sha SHA [--repo DIR]] [--auth-base https://auth.example.org] [--ui-open] [--retry-seconds 90] [--json]

    --url            the public base address (required)
    --expect-sha     /healthz?format=json must report this commit as running_commit (a short sha and the full one match when one starts with the other)
    --repo           a checkout of the project (with --expect-sha): a running_commit that is not --expect-sha is then judged by the rule of stackshot/tools/unit_freshness.py, not by equality. Behind --expect-sha it
                     fails only if a file that differs between the two is one deploy.sh restarts stackshot.service for (a release of docs or tests restarts nothing, so the server still runs the older commit);
                     ahead of it (a later release deployed past it) it passes. When git or deploy.sh cannot answer, or the two commits are not in one line of history, it fails and the line says why. Without --repo: equality only.
                     A running_commit (or --expect-sha) that is not hex of 4 to 64 characters is never given to git: the line says it is not a commit. --repo without --expect-sha is ignored: one
                     `note:` line says so (on stdout; on stderr with --json, so stdout stays one object) and the exit status is the checks' as usual
    --auth-base      the address of the sign-in's host ([auth] base_url): the Location of /ui/login must start with <it>/authorize; without it only the path (ends /authorize) and S256 are read
    --ui-open        the site's config says [auth] ui_open: nothing asks for a sign-in, so checks 2, 3, 4 and 6 expect no sign-in wall
    --retry-seconds  a slow first answer (a server still starting) must not fail the check: the whole run is repeated every 5 s until it passes or this many seconds
                     have passed (default 90, 0 = one attempt); only the last attempt is judged and printed
    --json           one JSON object instead of one line per check
```

One line per check: `ok` or `FAIL`, `HARD` or `SOFT`, the check's number, what it saw; then `live_check: PASS|SOFT|HARD`. The seven checks:
```text
    1 health (HARD)   /healthz is 200 and ok; /healthz?format=json reports --expect-sha as running_commit (with --repo: or an older commit that no restart-worthy file separates from it, or a newer one)
    2 home (SOFT)     / opened as a page, signed out: 302 to /ui/login?next= (200 with --ui-open)
    3 sign-in (SOFT)  /ui/login: 302 to the authorize address with S256 and a stackshot_ui_flow cookie (302 to / with --ui-open)
    4 script (SOFT)   /ui/login asked as a script (Sec-Fetch-Mode: cors): 401 (302 to / with --ui-open)
    5 static (SOFT)   the icons, manifest, font and robots.txt: 200, not empty, right content type
    6 boards (SOFT)   /boards asked as a script shows nothing: 401, 404 or 302 to / (what web/routes/my_boards.py answers; with --ui-open anything but 401 and a 5xx)
    7 no 5xx (HARD)   no answer of the attempt was a 5xx
```
Exit 0: PASS. Exit 1: HARD, a HARD check failed (the site is down, sick or not the release). Exit 2: SOFT, the site is up and no HARD check failed, but a SOFT one did.
A usage error exits 64. Standard library only.

## tools/live_guard.py

tools/live_guard.py: after the release of a fast-lane change, read the live board for the changed copy or color; when it does not
show, open a pull request that reverts the merge. It never merges. (CONTRIBUTING.md, "The fast lane".)

```text
    live_guard.py --pr N --merge SHA --repo OWNER/NAME --url BOARD_URL [--repo-dir DIR] [--cookie FILE] [--remote origin]
                  [--retry-seconds 30] [--dry-run]
```

WHICH MERGES: the ones whose own diff (first parent to merge) passes the fast lane's rules (tools/fastlane.py). Any other merge is left alone.

WHAT IS LOOKED FOR, from that diff:
```text
  color  each custom property of stackshot/core/theme.css whose values the merge changed: every value the running commit gives it must be
         declared in a <style> of the pages read, and a value that starts with `#` must be a hex color (a browser drops one that is not).
         Only a page that declares more than half of the theme's properties counts: without such a page the check could not run.
  copy   each key of stackshot/web/i18n_catalog.json whose text the merge changed, looked up BY KEY in the English table the server writes
         into every page head for the page scripts (window.SSD; i18n.JS_PREFIXES says which keys are in it). The new text there is a pass,
         the old one a failure. Every other key is logged as not checked: its words in the rest of a page cannot be told from words a
         person wrote on the board (an item that asks for a rewording quotes the old text), and those never cause a revert.
  A docs page is not on the board: nothing to check. A key or color that a later merge changed again is left alone.
```

THE LIVE BOARD: everything is read at the site root of BOARD_URL; a path after the host (a board's name) is not part of the address.
/healthz?format=json must name a running commit that holds the merge (both files are read when the server starts), then the pages `/` and
`/closed` (PAGES) are read with the render cookie (docs/render-cookie.md): ~/.config/stackshot/render-cookie, or render-cookie.\<name> when
BOARD_URL's first path segment names such a file. The value is sent and never printed. No redirect is followed. A page that does not
answer 200, or answers without the copy table or the theme, is named in the log.

A check that cannot run (no answer, a sign-in redirect, a refused cookie, another status, no page that carries the copy table or the theme,
an older commit running) is not a failed change: nothing is opened and the log says why.

THE REVERT: branch fix/revert-pr-N, `git revert` of the merge commit, title `revert: PR #N failed the live check`, a body ending
`Release: auto`. One per merge: a pull request from that branch in any state, or the branch itself on the remote, means no second one. A merge
that is itself such a revert is never reverted.

Every line printed starts `live guard:`. Exit: 0 passed, not checked (the line names what), left alone, a revert exists already, or
--dry-run; 10 a revert pull request was opened; 11 the change failed and no revert was opened (the line says why); 12 the check could not
run; 64 wrong usage.

## tools/registry_provision.py

tools/registry_provision.py: create the registry's database and role in a Postgres cluster, and (with --migrate) its tables.

```text
    uv run --locked --extra server python tools/registry_provision.py --admin-dsn "host=/var/run/postgresql port=5434 dbname=postgres user=postgres" \
        --password-file PATH [--migrate] [--dry-run]
```

--admin-dsn is a superuser connection (libpq connection string; it may not hold a password: use a socket, a PGPASSFILE or the like). It makes
```text
  * the role `registry`: LOGIN, no superuser, no create-database, no create-role, no replication, no row-security bypass; it gets the password of --password-file when it is created;
  * the database `registry`, owned by that role, and nobody else's CONNECT on it (PUBLIC's is revoked).
```
The role owns that one database and nothing else, and has no grant on any other. (Whether it can connect to another database is the cluster's own rule: PUBLIC's CONNECT and pg_hba.conf; what it
can read or make there is nothing.) Run again, it changes nothing: each statement is guarded or says what is already so.

--password-file is a regular file only its owner can read (a mode with any group or other bit is refused), whose first line is the password (at least 16 characters, no control
character). The password is never printed, never taken from the command line and never written anywhere.

--migrate then connects as the role to the `registry` database and applies the numbered migrations (stackshot/registry/db.py); the tables are empty and nothing reads them yet.

--dry-run connects to nothing, reads no password and prints exactly the statements that would run (the password appears as a placeholder).

## tools/review_gate.py

tools/review_gate.py: a change to the code that decides who reads a member's data is released only with a recorded second review.

```text
    python3 tools/review_gate.py PR HEAD OWNER/REPO [--server]        in the checkout that is released
```

The sensitive paths are `.github/second-review-paths` as origin/main has it. When the diff `origin/main...HEAD` changes one of them, the newest `verify:` comment on the
pull request by an allowed author must be a PASS for that diff:

```text
    verify: PASS patch-id=<40 hex> head=<40 hex>           (or PASS+NOTES)
```

For the deploy timer's `allow` (docs/deploy-timer.md) a PASS comment also needs a `reader: <session>` line below the verdict line.

`patch-id` is `git diff --full-index origin/main...<head> | git patch-id --verbatim`. The verdict stands for HEAD when HEAD's patch id is the verdict's, or when HEAD reaches the
verdict's head through clean merges of main alone. A comment by the pull request's own author does not count, unless that author is the shared bot account: builders and
verifiers that are sessions post through that one account, so what this can require of them is that a verdict is recorded, not who wrote it.

Exit 0: no sensitive path, or a standing PASS. Exit 1: refused, with the reason on stdout. Whatever cannot be read is refused. release.sh runs it before it puts a pull
request into the merge queue, so it holds for a release by hand and for one a job starts. A merge made on GitHub itself does not pass through it. Standard library only.

**The server's verdicts.** Off by default. `[release] review_verdicts = true` in the config of the box that runs release.sh turns them on (release.sh then passes `--server`); off, the
server is never asked. On, a repository named in `[review_verdicts] repos` of the server's config is released only when the server also holds a PASS for it. That list is read on the server
(over ssh when `[release] deploy_ssh` names it). This only adds refusals: the comment above is still wanted for a sensitive path, and a comment alone releases nothing in a listed repository.

- **Counts:** a PASS in the server's record, which only the reviewer's key writes (`core/review_verdicts.py`). A FAIL or UNCLEAR for the head or its patch id refuses.
- **Bound to:** the repository, pull request and head (each row of an answer names `pr` and `head`; an answer with a row lacking either is refused), that head's patch id, and a base on
  main since which main changed none of the pull request's files.
- **Carries over:** to a later head that only merged main in cleanly, under the same base rule. A rebased head needs a new verdict.
- **Sensitive paths:** runs 1 and 2, each with such a PASS. Elsewhere one is enough.
- **Alarm (exit 3):** no usable PASS, the reviewer's cap (it leaves no PASS), a server that cannot be asked, a malformed answer, or no verdict record to ask. release.sh tells
  `[release] report_to`, and `[review_verdicts] alert_to` when the releasing box's config names it.
- **Merged:** every merged pull request is judged again, the merge commit against its first parent, after the merge and before the deploy, so a FAIL recorded while it was queued counts.
  A refusal pauses the release queue. release.sh notes each pull request it hands to a merge in `<state>/releases/review-owed`, and no release deploys one of those commits until it is
  judged and passes. A commit that will never pass (reverted on main, say) is taken out by deleting its line by hand. A merge release.sh on this box had no part in is not noted.
- A repository released with `--repo` is asked for the server's PASS alone, when listed.

## tools/scrub_step.py

tools/scrub_step.py: replace the text of a dropped or done checklist line on an item, so a value typed into it by mistake (a password, a token) is gone from the item.

```text
    python3 tools/scrub_step.py --board B --item 12 --line 3                          # a dry run (the default): what would change; writes nothing
    python3 tools/scrub_step.py --board B --item 12 --line 3 --dry-run                # the same, said out loud
    python3 tools/scrub_step.py --board B --item 12 --line 3 --line 5 --apply        # each named line's whole text becomes `[removed]`
    python3 tools/scrub_step.py --board B --item 12 --line 3 --replace "[scrubbed]" --apply
    python3 tools/scrub_step.py --board B --item 12 --line 3 --match "<literal text>" --apply     # only that text inside the line is replaced, the rest of the line stays; for text that is NOT a secret
    printf %s "$VALUE" | python3 tools/scrub_step.py --board B --item 12 --line 3 --match-stdin --apply      # a real secret: the literal comes in on stdin (one line), never in argv
    python3 tools/scrub_step.py --board B --item 12 --line 3 --match-file ~/secret.txt --apply          # or from a file that only its owner can read (mode 600 or 400)
```

A real secret is never given with `--match`: an argument shows in the shell history and in the process list. Use `--match-stdin` or `--match-file`; a literal that starts with a dash works there. The tool never prints the literal.

Why it exists: `update` refuses to reword, mark or drop a line that is already dropped, so a value that was written into a checklist (`next`) line and dropped later stays readable on the item. This is the tool for
that case. It is an operator tool run on the host that holds the board's data, not an MCP tool, and it takes no argument from an agent.

A board is named by `--board` as the path of its stackshot.toml, as the name of a folder of `[board_create] boards_dir` (`--boards-dir` to say another) or as the first board's own name (the same naming as
tools/move_item.py). `--item` is the item's number as the board shows it; `--line K` is the position in the checklist as `get` lists it (1-based; repeatable). `--replace` is the new text (default `[removed]`).
`--match` (or `--match-stdin`, `--match-file`) takes a literal substring, not a pattern, and replaces every occurrence of it inside each named line (it needs `--line`). A literal shorter than 4 characters is refused: it would be
found inside other text, so the read-back could never come out clean.

What it does, per named line:
```text
  * only a DROPPED or DONE line is scrubbed. An open line is refused (it is edited through `update`), and so is a line the checklist does not have or one that is stored open although `get` lists it as dropped. One refused line stops the run: nothing is written.
  * only the line's text, and the text of its status tag when it has one (a tag says where the step's session is with it and may quote the line), change: the whole text becomes the replacement, or with `--match` the
    literal is replaced in both. Who marked it, its state, its time, the tag's own state and time, its place in the checklist and every other part of the item stay as they were; the item's `updated` time is not moved.
  * a line that already holds the new text (no `--match`) or holds no match (`--match`) is "nothing to do": a second run writes nothing.
  * the item gets one History line per scrub that changed something, `step scrubbed: line 3 (by <operating-system user>)`, even when the last line says the same. The old text is never written there, and never printed or
    backed up by this tool; the tool writes no log of its own. The item keeps only its newest 8 History lines, so an older scrub note ages out as later lines come (the History view reads the item's git revisions, which keep it).
```

Dry run is the default and prints, per line, its number, state, its length before and after and (with `--match`) how many matches it holds: counts only, never the line. `--apply` writes, holding the item lock
(`<state>/item.lock`, the same flock the server's writes take; it holds nothing out when the server runs with `[locks] cross_process = false`, so stop writes to the board first in that case); it waits a few seconds
for it and, if it is still held, writes nothing and says how to retry. The item is read under the lock, never before it. After the write it reads the item back and prints `read-back: OK` or the number of
differences from what was meant (a count, never a text). With `--match` it also counts the literal in the stored file, the whole item over: `read-back: OK (literal left: 0)`. Anywhere left is a failure (exit 1;
the write has happened, and the run says so and does not call itself a scrub) and the places are named by field path (a field name the tool knows or a list index; any key that is data shows as `<key>`), never
by text. Without `--match` the old text of each line and tag is looked for the same way and a place left is reported as a `note:`, not failed (exit 0). An empty literal is refused (exit 2).

Exit 0 when everything asked was scrubbed, was nothing to do, or only a dry run; 1 when a line was refused or the read-back found a difference or a literal left; 2 for a board, an item or an argument that cannot
be used (a store that cannot be read included), or an item lock that could not be taken.

Not done here: a secret already in the git history of a board's store is not touched (earlier versions of the item's file hold the old text), and neither is a search index built before the scrub. This tool does not rewrite git; the run prints a reminder.

## tools/single_writer.py

tools/single_writer.py: a file one step writes is not edited by hand in a pull request.

Some files are generated from a source (tests/tool_text.snapshot/ from the tool texts, docs/item-model.md and three more pages from the parts in docs/\<name>/, stackshot.example.toml from the fragments in stackshot.example.toml.d/). Two PRs that change the source both rewrite the generated file and
conflict on it, and a hand edit of it drifts from the source. `.github/single-writer-files` lists such files, one path per line (blank lines and lines starting
with `#` are ignored). A file is listed only when GENERATORS below knows the command that tells whether it is what its generator writes.
A line that ends in `/` is a folder one generator writes: every file under it is listed by it.

```text
    python3 tools/single_writer.py --base SHA --head SHA [--repo DIR] [--list FILE] [--static]
```

For the change from the fork point of --base and --head to --head, in the checkout of --repo (the checkout is the tree the PR lands as, which is what CI has):
```text
    - a listed file added or modified passes when its generator's check passes (the file is what the generator writes), and fails otherwise: a hand edit;
    - a listed file deleted, or renamed away, fails (the generator is its only writer, and a PR does not remove the file); a file under a listed folder may go when the folder's check passes (the generator removes it);
    - a listed file the PR does not touch is not looked at, and neither is any unlisted file.
```
Exit 0 passes, 1 fails (the output names the file and the command that refreshes it), 2 cannot judge or is misconfigured: a listed path with no generator, an
unreadable repository, a generator check that could not run (it timed out, was killed, or exited with a code other than 0 and 1), or a crash here. A file found
wrong beside one that could not be judged exits 1. CI fails on any code but 0; the pre-push hook stops a push on 1 only. A repository with no list file, or an empty
list, passes.

`--static` runs no generator check, since each is a script in --repo and may import the tree's package. An edited generated file is not judged, the
last line names what was left, and CI's `single-writer` job, which runs without the flag, judges it. A deleted or renamed generated file is still
refused (a folder entry's files are left to CI). The pre-push hook and `tools/prepush` pass the flag, and the hook runs its own checkout's copy of
this script, not the pushed commit's. `tool_text.py touched` compares the two commits' snapshot files as text and imports nothing of the tree.

The flag keeps a builder's code off a host in one case only: a hook push, from a trusted checkout, of a commit that is not checked out. There
`clean_text.py` imports `stackshot.core.config` from the trusted checkout (main's copy, from the main checkout). With the pushed commit checked out,
the hook, `clean_text.py` and `tools/prepush` are the branch's own. `tools/prepush` always runs the checked tree's `tool_text.py` and
`single_writer.py`, so a host should not run it on a builder's branch at all.

## tools/snapshot_regen.py

tools/snapshot_regen.py — release.sh's mend for the one conflict that is no author's to resolve: a generated file (tests/tool_text.snapshot/, the four split docs, stackshot.example.toml).

When two PRs both change tool text, or both add a part of a split doc or a fragment of the example config, merging main into the later one conflicts on the generated file and
on nothing else, and the by-hand fix is always the same: merge main into the branch, take main's copy, run the file's generator, then its check, commit and push. release.sh calls this when `gh pr update-branch`
(or GitHub's mergeable check) says the PR conflicts with main:

```text
    python3 tools/snapshot_regen.py --repo DIR --branch NAME --head SHA [--base origin/main] [--remote origin]
```

It works in a temporary worktree of its own (a folder under $TMPDIR, locked with flock while it runs, removed with the worktree on every way out, a SIGTERM and a
SIGINT included), never in the checkout it is given:

```text
    1. merge --base into --head (no commit). A clean merge, or a head that already contains the base, is not this tool's job: declined.
    2. the conflicted paths (git's unmerged entries) must all be generated files: listed in .github/single-writer-files and with a command in GENERATORS of tools/single_writer.py
       (the one table; this tool has no list of its own). Any other path, too: declined, and the caller fails as it always did.
    3. take --base's copy of each (git checkout <base> -- <path>; for a listed folder, the whole folder as --base has it), run its generator, and nothing but those files may differ from the index after it.
    4. each file's check command must pass on the result.
    5. commit the merge ("Merge main into <branch>; regenerate the tool-text snapshot", or "... regenerate generated files" for any other) with no hooks, and push it to <remote> as refs/heads/<branch>: a plain push, never
       forced, so a branch that moved since --head (its author pushed) is refused and the caller fails as before. No GitHub API call is made: only git's own transport.
```

With `--list PATH` (release.sh --repo, [snapshot_mend] list) the generated files are the ones PATH names in --base's copy of it, so a PR cannot widen its own list: one path a line,
`#` and blank lines skipped, a folder naming every file under it. Step 3 then takes --base's copy of each conflicted file and runs nothing, and step 4 is not there; a copy that cannot
be taken (--base deleted the file) is declined.

stdout: one line, `pushed <sha>` (exit 0) or `declined: <why>` (exit 1); the details go to stderr. Exit 2: a bug (the traceback is on stderr). The caller treats anything but 0
as "not mended". tool_text.py's `update` and `check` need fastmcp and re-execute themselves through the tests' uv environment, so uv must be on PATH (the release unit's is).

## tools/sweep_queue_runs.py

tools/sweep_queue_runs.py: cancel the runs of merge-queue entries the queue has replaced.

```text
    python3 tools/sweep_queue_runs.py [--repo OWNER/REPO] [--dry-run]
```

GitHub's merge queue tests an entry on a branch `gh-readonly-queue/main/pr-<n>-<sha>` and starts the workflows on event `merge_group`. When the queue
rebuilds an entry (a PR ahead of it left), the old branch is deleted but its run keeps going, and on the free plan those dead runs hold the 20-job cap
while live entries wait. A run is dead when its event is merge_group, it is not finished, its head branch starts with `gh-readonly-queue/` and that
branch is no longer a ref under heads/gh-readonly-queue/. This tool cancels exactly those, one line each (`cancel <run id> <branch>`), then a summary.

--repo defaults to the origin remote of this checkout. --dry-run prints what would be cancelled and cancels nothing.
release.sh calls it while a release waits on the merge queue at most every 3 minutes on a box, however many releases wait there (a release that cannot write the shared stamp or its lock keeps the 3 minutes itself); it is also safe to run by hand.

Safety. The runs are listed FIRST and the refs AFTER: an entry created in between has its branch in the ref list, so its run is never taken for a dead one
(the other order would call a brand-new entry dead). A ref list that cannot be read, or is not a list, cancels nothing and exits 1: an API
hiccup must never read as "no live entries". Only event merge_group, only unfinished runs, only a head branch under gh-readonly-queue/.

Two guards against a wrong read. A run younger than 10 minutes by its createdAt (a missing or unreadable createdAt counts as young) is never cancelled. An empty live ref
list, with unfinished queue runs about, cancels nothing and says so in one line: a transient empty read must not take live entries, and a queue that really emptied loses at
most one sweep because those runs end by themselves. The cancel is GitHub's force-cancel, which also ends a run whose plain cancel leaves it queued. The run list holds the
newest 100 runs, finished ones included, so an older dead run can be missed.

Exit codes: 0 swept (including nothing to cancel), 1 GitHub could not be read or a cancel failed, 2 usage. Stdlib only, `gh` through subprocess.

## tools/sync_sala_composer.py

tools/sync_sala_composer.py — the pinned copy of sala's composer code, and the record that guards it. Stdlib only (Python 3.11+).

The reply box's attachment module (the paperclip, the chips, the uploads) is sala's code: sala is the source, stackshot keeps a pinned copy
(shared/attach.js, shared/attach.css) and the record shared/sala-composer.lock.json: for each copied file its path in sala, sala's commit, the sha256 of
sala's text and the sha256 of the copy, and the few marked blocks that are stackshot's own (the pin note at the top, a reworded comment). The copy may
differ from sala only in those blocks, which the record names with the text on both sides. docs/composer-pin.md says how to update and why CI never fetches sala.

```text
    python3 tools/sync_sala_composer.py [--sala ~/salamander] [--apply] [--allow-dirty]

  dry run (the default): per file, whether the copy is what sala's working tree gives (sala's text with the own blocks applied); exit 0 when every file
                         matches, 1 when one differs or an own block no longer applies. Changes nothing.
  --apply:               rewrites the copy and the record from sala's working tree. Refused when sala has a changed tracked file (an untracked file does not count)
                         or its HEAD is not on its main line (an ancestor of main or origin/main), unless --allow-dirty.
```

`verify(root)` is the check CI runs (tests/sala_composer_scenario.py): the record against the copy only, no network, no sala checkout.

## tools/text_check.py

tools/text_check.py — the reading pack for a tool-text change (run by hand; no workflow runs it, and it calls no model).

tools/tool_text.py `touched` is mechanical: it sees that a tool function or an output helper changed, and whether the snapshot changed with it. It cannot read
whether the words still say what the code now does. That reading is done before the merge by the maintainer's reviewer subagent (CONTRIBUTING.md, "The tool-text
gates", item 4). This script gathers what it reads, for a pull request that touches a tool function or an output helper: the tools the change reaches, the
functions with a changed body, whether the PR changed tests/tool_text.snapshot/, the current text of the reached tools (description, parameters, the labels
of the lines they return, all from the snapshot at the PR's head) and the diff of the watched files, the hunks of the changed functions first.

```text
    text_check.py pack --base SHA --head SHA     print the reading pack, or one `nothing to read: <why>` line
```

Also takes --repo (default: this checkout), --exact (compare --base itself, not its fork point with --head) and, for the size caps, --max-diff-chars and
--max-text-chars. The affected tools are those whose function changed (`@mcp.tool(name=…)`) or that list a changed function among their output helpers
(HELPERS in tool_text.py), the same watch `touched` keeps. The diff is cut to 60,000 characters and the cut is said in the pack; the tools' text is kept to 165,000 by leaving out whole tools, which the pack names (a tool is cut
in the middle only when it alone is longer than the cap).
Standard library only: no dependency, no lock, no network.
