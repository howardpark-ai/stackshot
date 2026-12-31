# Canvases

What this page covers: a canvas, a page an agent shares with the board's owner: its addresses, what a reader sees, what keeps the page apart from the board, where it is kept, and the import that moves pages in. Back to the [README](../README.md).

The code is `stackshot/service/canvas.py` (the store and the import), `stackshot/service/canvas_write.py` (the commands), `stackshot/service/canvas_page.py` (what a page is checked for and given), `stackshot/web/tools/canvas.py` (the `canvas` tool), `stackshot/web/routes/canvas.py` (the read routes), `stackshot/web/ui/canvas.py` (the shell) and `stackshot/web/canvas_bar.py` (its script) and `stackshot/web/canvas_guard.py` (the headers). The tests are `tests/shared_pages_scenario.py` (the routes), `tests/canvas_write_scenario.py` (the commands), `tests/shared_pages_scenario.py` (the page checks) and `tests/canvas_check.py` (a browser; CI runs it).

The board reads canvases, takes them from another store and, once `[canvas] write` is true, creates and edits them with the `canvas` tool ([the commands](#the-canvas-tool)). Writes stay off until the import has moved the pages in, since two stores would give out the same numbers. That holds for a board that already holds canvases and is moving them in; a board with no canvases yet turns `[canvas] write` on and starts at 1. A canvas stays on its board: each board keeps its own store, no canvas crosses a board, and a page whose opening item link names an item of another board is refused. A create or an update whose text holds another board's canvas address ends its reply with a `notice:` line (`stackshot/service/elsewhere_address_note.py`), since no panel here draws it.

## Addresses

| Address | What it is |
|---|---|
| `/canvas` | [the list of the board's canvases](#the-list) |
| `/canvas/<n>` | the canvas on its current page |
| `/canvas/<n>/versions/<id>` | one version: the page as it was until the time its id names (`20261101T080000.000001Z`, UTC) |
| `/canvas/<n>/raw`, `/canvas/<n>/versions/<id>/raw` | the page itself, as saved, with [what it is given](#what-a-page-is-given) when it needs it |
| `/canvas/<n>/raw?lang=en` | the page as saved, to a reader whose language is Korean: without it that reader gets the board's Korean copy of the page when it has one ([item translation](item-translation.md)) |
| `/canvas/<n>/revision` | the current page's revision (the hash of its bytes) as plain text, which an open shell asks to learn that a newer page exists |

The address is written in one place, `PATH` in `service/canvas.py`. All of them are behind the board's [sign-in](asks-and-answers.md). A browser opening a shell signed out is sent to sign in and back. The raw and revision addresses answer a signed-out request with a plain 401, not a redirect to sign in, since a script or a frame reads it (the reload bar's script stops asking after a 401 or 404). Only GET and HEAD are answered; anything else is refused with 405 (503 on a [standby copy](read-only-standby.md), which serves the reads).

### The list

`/canvas` is a page of the board like Projects: one row for each canvas that has a current page, the one updated last first, with its number, title, the time of that update in the board's zone and the item it belongs to. The whole row opens `/<board>/canvas/<n>`. A record that cannot be read gets no row. It is behind the same guard as one canvas: a person not on the board and a signed-out browser get what `/canvas/<n>` gives them. It carries none of the canvas headers below. On a server that offers the `/` shell, `/<board>/canvas` is one 302 to `/canvas?board=<board>`, and `/canvas` with no board named is one 302 to `/`. The Canvas row of the [left menu](front-door.md) of a member without sala opens it.

### In the `/` shell

On a server that offers the [`/` shell](board-ui.md), a canvas opens inside it: `/?board=<board>&canvas=<n>` (and `&v=<id>` for a version), the same bar and the same one frame as the page below, with the bar's links (the board, the item, the current page, each version) the `/` shell's addresses. `/<board>/canvas/<n>` and `/<board>/canvas/<n>/versions/<id>` are one 302 to it, for a canvas the store has (a canvas it lacks is the same 404 as before); a board with no `/` shell keeps serving the page at that address. The links a page of the shell draws to a canvas (the one under an item's canvas) are the shell's form; a link already written into an item's text, a brief or a message keeps the old address and takes the one hop. Nothing else moves: the raw and revision addresses, `GET /client/canvases/<n>`, every POST and the sign-in are never redirected.

The isolation is unchanged. The page's bytes come only from the raw address under `/canvas`, which keeps the headers below; the frame is `<iframe sandbox="allow-scripts" src="/<board>/canvas/<n>/raw">`, the only frame the view holds. The `/` shell answer is a page of the board like the others and carries none of the canvas policies; it holds nothing of the stored page. The name in `?board=` is this server's board, which draws the canvas there. Another board of the person's keeps its canvases in its own server, so a well-formed number is one 302 to that board's own address (`/<board>/canvas/<n>?at=board`, `&v=<id>` as `/versions/<id>`), where `at=board` tells its server to draw the page and not send it back; that server answers 404 for a canvas it lacks. A board the person is not on and a board there is none of get the one 404, as does a canvas the store lacks. `tests/root_shell_scenario.py` holds this; `tests/main_user_check.py` opens an old canvas link in a browser (CI).

## A link to a Drive file

`/<board>/drive?id=<file id>&u=<account>#p=<percent-encoded local folder or file path>` is a board page (`stackshot/web/routes/drive.py`), signed in as any other, that a link in an item, a canvas or a chat points at. On Windows it offers **Open in Explorer on this PC**, a link to `<scheme>:open?id=<id>&p=<path>` that a program on that PC answers, and **Open in Drive** (`https://drive.google.com/open?id=<id>&authuser=<u>`). On any other device it goes to Drive at once, and with no file id it says there is nothing to open there. `id`, `u` and `p` may each be left out; the page offers only what can work. The scheme is `[ui] drive_scheme`; with none there is no Explorer link, and nothing opens a local scheme without a tap. The path stays in the fragment, which the browser does not send, so the server never has it; a sign-in on the way in keeps it only as long as every step is a redirect. An `id` or `u` that is not a Drive file id or an account is read as left out. A program that answers the scheme must judge the path itself: whoever writes the link chooses it.

## Text that keeps its language

The Korean copy of a page ([item translation](item-translation.md)) translates text nodes only. Text that is a deliverable (a draft post, an email, a message to send) is put in an element with `data-deliverable-lang="<code>"` (for example `en`), or `translate="no"`; the whole element, children included, stays as written in the Korean view, so a page holding a Korean draft and its English version shows each in its own language. `pre` and `code` are kept the same way. A page that declares English (`<html lang="en">`) is translated like one that declares nothing, so the Korean view follows the reader's language. A page whose `<html>` tag declares another language (`<html lang="ko">`), or carries `translate="no"`, is served as written to every reader, never translated, and neither is its title. The canvas tool's text says so.

## What a reader sees

The shell is a page of the board's own with one script of fixed text (`stackshot/web/canvas_bar.py`): a way back to the board, the canvas's number and title, a link to its item when it has one, one history control that lists the versions newest first by the time each was replaced, and the page in a frame. Changing version loads another shell. A link in the page to another canvas of the board (`/<board>/canvas/<n>`, perhaps `/versions/<id>`, the language link of a page that has a copy in each language) or to an item, or to [the Drive opener](#a-link-to-a-drive-file), is never loaded in the frame, which holds no session of the board's: the page sends the address to the shell, which opens it in the whole window. The script gives the shell the board's theme (the choice the board keeps in the browser; the device's colors with none), and, on the shell of the current page only, holds one event stream on the revision address (`?live=1`, `web/live.py`) while the tab is visible, which tells it when the revision changes; it asks on no timer. When the answer differs from the revision the shell was drawn with, a bar shows under the header: "A newer version of this page is available." and a Reload button; only the button reloads, the page never does by itself. The bar follows the board's light and dark theme and its button is a finger's size on a phone. A version's shell has no bar, since a version never changes. The bar is never written into a stored page, so the raw address gives the page alone, as it was saved, plus [what a page is given when it needs it](#what-a-page-is-given).

The item's [brief](board-ui.md) (the panel on home and `/items/<key>/brief`) and the item's own page show the item's canvases, read from the store's item links (`service/canvas.for_item`); the ask is read only to pick which one leads: every canvas with a current page that names the item (as its `item` or among its `also`) stays with it for the item's whole life, open, decided or completed. Each is its raw address in the same sandboxed frame, with a link to the shell under it. The canvas the item's ask links (a `/canvas/<n>` address in the ask, the first one that names the item) is drawn open, so a later page that only links the item never replaces it; with no such link the highest-numbered canvas is drawn open. The others are listed under it, newest first, in one fold (`ui/canvas.item_block`, the one drawing both places use). When the item also has a brief, the canvases are drawn first and the brief under them.

## What keeps a page apart from the board

A canvas is a page somebody else wrote, served from the board's address. It may run its own script; it must not read or change the board. A [page a VM-held key wrote](#a-page-a-vm-held-key-wrote) runs no script at all.

- The frame is `<iframe sandbox="allow-scripts">`: the page gets an opaque origin, so it has no cookie, no storage and no way to read the shell, and it cannot send a form, open a window or move the shell's window. The shell listens to no message from it.
- Every answer under `/canvas/` and `/mockup` (not the list at `/canvas` itself) gets its headers from one wrapper in front of every route and its sign-in guard, by the path's prefix, so a redirect, a 401, a 404, a 405, a 500 and the standby's 503 have them too. Each has `X-Frame-Options: SAMEORIGIN`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer` and `Cache-Control: no-store`.
- The shell (a 200 at one of the first two addresses): `default-src 'none'; script-src 'sha256-<hash of the shell's one script>'; style-src 'unsafe-inline'; img-src 'self'; font-src 'self'; connect-src 'self'; frame-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'self'`. The script is fixed text, so no other script runs in the shell; `connect-src 'self'` is for its poll of the revision address. `frame-src 'self'` also stops a framed page that tries to send its frame to another site.
- Everything else, the raw page among it: `sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline' https://fonts.googleapis.com; font-src https://fonts.gstatic.com data:; img-src data:; media-src data:; connect-src 'none'; frame-src 'none'; worker-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'self'`. The sandbox in the header holds when the raw address is opened as a tab of its own. No cookie is set there.
- A link or a script can open a board address in the page's own frame or tab. Such a visit is a GET, which changes nothing the board holds (a rebuilt cache aside). `/ui/logout` answers only a person who opens it from the board or types it, and a visit from inside a sandboxed frame neither renews nor starts a sign-in. The audit's start refuses an opaque origin.

## The store

`<paths.state>/canvas/` is in the board's state folder, outside git, and the [standby copy](standby-copy.md) takes it whole, under the lock `canvas`.

```
counter                 the highest number ever given here
<number>/canvas.json    the record: number, title, item, the current page and the versions, each page with its hash, size, time and writing session
<number>/<sha256>.html  one page's bytes, under their own hash
```

Each file is written whole to a temporary file and renamed into place, bytes before the record that names them. Nothing is deleted: bytes a record no longer names stay on disk. An item is optional. One page is at most 5 MiB; the store as a whole has no limit.

## A page a VM-held key wrote

A [VM-held key](configuration-integrations.md#agent-keys-vm-held-keys) is readable by anything inside its VM, so what it writes is held tighter than other pages (`service/vm_canvas.py`, `service/canvas_static.py`).

- **Whose page.** `add` keeps `creator` (the VM, the board, the agent, read from the key store) on the canvas, and no later write or undo changes it. `update` by such a key takes only a canvas with the same creator; it has no `undo`. A key whose record names no VM (one not issued by `vm/keys.py`) writes no canvas.
- **Which items.** Every item the page links or marks (`data-for`, `data-decision`, read as the board's option marks read them), and every one the page before it named (its links and marks, not its first part alone), is open and is one the agent moves or raised the open question on; an item with an open question takes the raiser alone. No open item may show the canvas (by its `canvas` field or its address anywhere in the item's own text or records) beside a question that is not the agent's. Where the current page cannot be read as such a page, as after another writer put one there that such a key could not have written, the key cannot update the canvas.
- **Asked again.** An `update` that changes the page or its title, and an `add`, mark every open item that shows the canvas (`metadata.canvas_rev`). The mark is part of the reference of the item's question and stays whatever is later written to the ask, so an answer to what was shown before is not taken, a rewritten, withdrawn or restored question included. A question of the agent's own that stands open there is asked again, and the timeline and History say so. A closed item gets no mark.
- **What the page may hold.** Plain HTML elements only, each tag written whole, with no script, event handler, form or control, frame, `link`, `base`, `svg`, `math`, `noscript`, `template` or embed; `meta` for the charset, viewport and color-scheme alone. A link goes to an item or a canvas of this board or to a place in the page; a picture is a `data:image/png`, `jpeg`, `gif` or `webp` in base64; a style holds no `url()`, `@import`, `@font-face`, backslash or function outside a short list; a `<` in text or in an attribute value is `&lt;`, and a comment holds none. Anything else refuses the save. A page holds at most 20,000 tags, comments and doctype, and the inline tags of one sentence stand at most 64 deep inside each other, both counted as the translation's splitter reads them (`service/page_nodes.py`): splitting a page costs its markup times that depth. These rules are checked first, before any other reading of the page (`tests/canvas_scan_cost_scenario.py`).
- **How it is served.** Every page of such a canvas, its versions and its translated copy included: `sandbox` with no `allow-scripts`, `default-src 'none'` with no `script-src`, styles inline and pictures and fonts from `data:` alone (header), the same policy as a `<meta>` in the page for a reader that gets the text alone (`/client/canvases/<n>`), and a frame with `sandbox=""`. A translated copy that does not fit the rules is not served. The board adds no script to it: no tooltip (use `<details>`/`<summary>`), no height report, no option picking, so a decision block on it is static and the item's own answer form stays. A link tapped inside its frame is not handed to the board.
- **Who wrote it.** The board draws the agent's name in the bar of the canvas's page and under its frame on the item.

## The canvas tool

One MCP tool, `canvas`, with `action` = `add | update | history | undo | list | read`. It is the same store as the import, so a canvas written here and one moved in read alike.

| Action | What it does | Reply |
|---|---|---|
| `add` (`page`, `title`) | saves the page under the next number (after the counter and after the highest folder) | the address on the first line, `result: added`, a `notice:` line for each thing worth fixing |
| `update` (`number`, `page`, `title`) | a revision: the page replaces the current one, and the page it replaces is kept as a version whose id is the time of the replacement (always newer than the newest id); the same page again changes nothing; an unknown number is refused | the address, `result: replaced` or `result: unchanged`, the notices |
| `undo` (`number`) | the newest version is the page again, with the title and item it had (a record saved before titles were kept keeps the current title), and the page it replaces is kept as a version with its own, so a second undo goes back | the address, `result: restored <id>` |
| `history` (`number`) | the versions, newest first: id, size, who wrote it | one line each, or `canvas N has no earlier version` |
| `list` | the canvases that have a page: number, size, age, address, title | one line each, or `no canvases` |
| `read` (`number`, optional `version`) | the page as stored, or the earlier version `version` names (an id from `history`); writes nothing | the page's HTML text, exactly as stored: a board id in it stays plain text (`board#N`), since the reply is source text and the board's link-writing of ids in replies skips it (`add` and `update` turn a board id link in a page they save back to plain text). A page over 200,000 bytes is cut there, never inside a character, and a last line says how many bytes were left out and gives the page's address. A number or version the store lacks, or no number, is refused in a line that says which |

`add`, `update` and `undo` are refused while `[canvas] write` is not true, and on a [standby copy](read-only-standby.md); `history`, `list` and `read` always answer. A revision is always `update`: a new `add` gives a new number and a new address, so a link to the old one would keep showing the old page.

A page is refused, with nothing saved, when it is empty, over 5 MiB, not UTF-8 or holds a NUL byte, when a title is over 200 characters, or when its first part holds no link to an item: a clickable `<a href="<site root>/<board>/items/N">` (the board's item address, from [instance] board_url; the older `<site root>/?item=<board>/N` is accepted too, so a page saved before keeps working; N is the id the board prints for the item, a number or, on a board whose item ids carry a letter, that letter and number such as s48), within the first 2000 characters once the head, comments, styles and scripts are left out. A `data-href`, a `<link>`, an anchor that is hidden or inside a title, textarea, noscript or template does not count; the first link found names the canvas's item, and every other distinct item link in that part is kept on the record as `also` (an optional list, read as empty when absent, derived again on every write). The bare text `<board name>#N` is not a link. A canvas shows on every item its opening part links, so sibling decisions share one page with the result item. A page is also refused, with nothing saved, when it writes an item in the old single-board id form (no board name before the hash), the link's words too, outside code; the refusal names `<board name>#N` and the page's item, and an id the page being replaced already held does not refuse an `update` that leaves it (`bare_board_id.found`). The old-id sweep (`POST /client/bare-board-id`) is the one write that does not hold a page to the rule for its link: an old page with no item link in its first part is revised all the same, for the item its record has, and every other refusal above holds for it.

A **notice** is not a refusal: the page is saved and the reply says what to fix. It is given for a decision page, a page whose item needs the owner's decision, when its visible text is longer than one screen (about 1200 characters) or its first line has no question (a `?`) or no recommendation (the word `recommend`). The link to the item is not counted as text.

A second notice goes to any page, decision or not: the page sets colors of its own (a `background` or `color` in a style rule or a `style` attribute, `bgcolor`, a font `color`) and has no dark-mode styles (no `prefers-color-scheme: dark` query, no `color-scheme`, no dark background of its own), so in the board's dark theme it is a light page. A page that sets no color of its own is drawn in the browser's colors and gets no notice.

## What a page is given

The stored page is never changed. The raw address serves it with three additions, each made once at the end of the page's head (`canvas_page.served`), the first for every page and the others only when the page needs them:

- **The board's theme**, for every page: `:where(html){color-scheme:dark}` (or `light`) when the address carries `?theme=dark` or `?theme=light`, `light dark` otherwise (the device's). The board's panel puts its own theme in the frame's address, and follows the theme switch, so a page with no colors of its own is drawn dark in a dark board. The rule has no specificity, so any rule of the page's own wins over it, and a page with its own `color-scheme` meta tag keeps it when no theme is given. With a theme given, the page's own `(prefers-color-scheme: dark)` and `(prefers-color-scheme: light)` queries are answered by that theme instead of the device's, so a page with dark styles of its own shows them in a dark board on a light device. A page that sets colors of its own and has no dark-mode ones (no `prefers-color-scheme: dark` query, no `color-scheme`, no dark background of its own: the page the notice above is about) is served `:where(html){color-scheme:light;background-color:#fff}` instead, in either theme: it assumes a light surface (dark text, light boxes), so it is drawn on one, also in the item panel's frame, which is transparent. The test is the one the notice uses (`canvas_page.has_dark_styles`, read from the stored page when it is served). A page with dark styles of its own keeps following the board's theme, and a page with no colors follows it as before.
- **A link color**, when the page has links and no style rule gives a link a color (`a`, `a:link` or `a:visited` in a selector, with a `color`; a rule for `a:hover`, `a:focus` or `a:active` alone does not count): `:where(a:link,a:visited){color:#2f72de}`, a color with a contrast of 4.5 or more on white and on black. A page that sets a dark background of its own on `html`, `body` or `:root` (a plain color, or in a `prefers-color-scheme: dark` query) gets `#8ab4f8` there instead, whichever of the two reads better on it. A page that sets no background and follows the board's theme gets `#8ab4f8` too when the scheme is dark (the browser's own dark surface is near `#121212`, where `#2f72de` reads at 4.1). The rule has no specificity, so any rule of the page's own wins over it.
- **A link script**, when the page has a link or a script of its own, and it is read in a frame: a click on a link to an item of this board (the board's item address, then a plain id) is stopped, and the address the browser resolved is sent to the window that holds the frame. That window opens the item in the board itself (the panel, or the page moves to the item; the shell goes to the item's page), so the frame is never loaded with a board page it has no session for (it would show "signed out"). A link to [the Drive opener](#a-link-to-a-drive-file) passes out the same way and opens in the whole window. Every other link (another site, `target="_blank"`, another board page, `javascript:`) keeps the browser's own behavior in the sandbox: the script opens nothing and navigates nothing for it, so a page still cannot reach another origin or open a window through a click. The frame element carries the board's item address in `data-items`, and only a frame that carries it is listened to.
- **A tooltip**, when the page has an element with `data-tip="..."` and no script of its own that mentions `data-tip`. A click (a tap on a phone) opens the text under the element and a second click on it closes it; a click elsewhere or Esc closes it too, and another tip's click moves it there. It never opens on hover alone. The text is put in as text, never as markup, and an element that takes no focus is given `tabindex="0"`, so Enter or Space open it from the keyboard. The page's own script and style are allowed by the page's policy; nothing else is.

## A decision in the canvas

A canvas can carry the decision of its item. The page marks a block with `data-decision="<item number>"` on any element (digits only: a board whose item ids carry a letter, such as s48, cannot mark a decision block yet) and each option inside it with `data-option="<the option's label>"` on its own element; the label is the item's stored one (the letter of a lettered option is left out). The page writes the question, the recommendation and the words of each option itself.

In the item's panel and on its page (the open canvas, the one the ask links else the newest, its current page, which the board's frame asks for with `&decide=1`) the board gives the block its behavior: a click or tap on an option selects it, drawn in the board's selection color, and nothing is recorded; a second tap clears it. The page cannot reach the board and sends nothing: it tells the window that holds the frame, which checks that option on the item's own answer form. The note box and Send under the canvas are that form's, the same as on every decision, and Send records the pick with the note. The board matches a page's label to the stored one by the rule of the notices below (quotes, dashes and the ellipsis plain, Unicode composed, case and spacing ignored; any other character counts, so a trailing period on one side only is a different label and the option is not matched) and hands over the stored label. Options can be picked only by a viewer who has the item's answer form (it is his move); for anyone else the block is read-only. An item that no longer asks for a decision shows its block read-only with the recorded option marked. The bare page, a version and the shell show a block as static markup.

While the open canvas's block holds exactly the item's options, the panel and page do not draw the question and options again (the answer form stays under the canvas, without its own option cards once the page's script has adopted the block; while it has adopted none, for example when the server and the browser read a different set of options, the item's own form shows in full). A block that lacks an option the item stores, an item with no canvas, or an earlier page restored by `undo` that has no block, keeps today's question and options. The canvas tool tells the writer (a notice, never a refusal) of a block for another item, of more than one block, of a block with no option and of labels that differ from the item's. Several blocks in one page are a later stage: only the first block for the page's own item decides now.

## Moving canvases in

`POST /client/canvas-import` with `Authorization: Bearer <machine token>` puts one page into the store under its own number. It answers 403 unless the config says so:

```toml
[canvas]
import = true
```

It sets numbers and replaces pages, so turn it on for the move and off after. The body is one JSON object:

| Key | Value |
|---|---|
| `number` | the canvas's number, a whole number from 1 |
| `version` | `null` for the current page, else the version's id |
| `content` | the page's bytes in base64 (UTF-8, no NUL byte, at most 5 MiB decoded) |
| `bytes`, `sha256` | the page's size and SHA-256, which must match the content |
| `modified` | the page's time, epoch seconds |
| `session` | optional: who wrote the page |
| `counter` | optional: the highest number the sending store ever gave; the board's counter never goes below it |
| `title`, `item` | optional, with the current page only: the title and the item's id (`<board name>#<n>` or a store id) |

The answer is `{"ok": true, "number", "version", "result", "sha256"}`. A rerun is safe:

| What the store holds | The call | `result` |
|---|---|---|
| no such page | any | `added` |
| the same content | same or older time | `unchanged`, nothing rewritten in the record |
| the same content, current page | newer time | `updated`: the record takes the time, session, title and item sent |
| another current page | newer time | `replaced` |
| another current page | same or older time | 409 |
| another page under this version id | any | 409: a version never changes |

400 is a body that does not fit (an unknown key included), 413 one over the cap; nothing is written by a refused call. 401 is a call without a machine token; a standby copy answers 503. A canvas with versions and no current page yet is not served, so a move may send them in any order. Compare each answer's `sha256` with the file you sent. The version ids are not made by the board here: when a current page is replaced, send the version it became under the sending store's id.
