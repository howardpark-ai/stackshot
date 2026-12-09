# Files on a memo-box note

The files a person attaches to a note on an item: where they are kept, the limits, the routes, what a session is told and when they are removed.

## What the server does

- A file is uploaded alone, before the note is sent: `POST /items/{key}/files?name=<file name>` with the file as the request body. The request is checked as an answer is (signed in to the board, the board's own origin, the page's token for that item in the `X-Answer-Token` header). The answer is `201 {id, name, size, type}` (`type` is `image` or `file`, read from the file's first bytes, never from its name). The file waits as pending on the item. The page's attachment module (`shared/attach.js`, see below) sets no header, so it uploads to `POST /items/{key}/files-up/<token>?name=<file name>`: the same upload and checks with the token in the path, answering `201 {ok: true, name: <the file's id>, id, file: <its name>, size, type}`, or `{ok: false, error}` with the refusal's status.
- The note is sent as before (`POST /items/{key}/answer`) with `files=<ids>` in the form (one field with the ids separated by commas, or the field repeated). The files move from pending to the item, and the note's record on the item carries `files: [{id, name, size, type}]`. A note of files alone, with no words, is a comment. A bad list (more than four, an id twice, an id that is not waiting on this item) is refused with 400 and nothing is written; the files stay waiting. One send takes a pending id: of notes that name the same id together, one is taken and the others are refused with 400. A note of files alone sent to a closed item is refused, and its files stay pending until the 24-hour sweep removes them.
- `GET /items/{key}/files/{id}/{name}` sends a file by the item page's own sign-in rule (a person signed in to the board; open to whoever reaches the board when `[auth] ui_open` is on, as the item's page is); `GET /client/items/{key}/files/{id}/{name}` sends it to a machine that presents its client token (`Authorization: Bearer ...`). Only a file on one of the item's answers is sent. An image (png, jpeg, gif or webp, told by its first bytes, never by its name) is sent inline with its own type, so the item page shows it. Every other file is an attachment of type `application/octet-stream`: the browser downloads it and never renders it, whatever it is. Both carry `X-Content-Type-Options: nosniff` and a sandbox policy (`default-src 'none'; sandbox`), so nothing in a file runs on the board.

## On the page

The note box on a home row and on the item page carries the attach button, the chips of what is attached and the box's one send button (`stackshot/web/ui/attach.py` is the glue; the module is the pinned copy `shared/attach.js` with `shared/attach.css`, whose header names its source repository and commit; it is never edited here). Any file type is taken (no filter); a paste or a drop on the box attaches too. The page's limits are the server's: 10 MB a file, 4 files a note, 100 MB in all, and an image over 5 MB is redrawn smaller in the browser before it goes up. A send waits while a file is still going up, and a note of files alone is sent as a comment. Every note box sends its attached files with the note (the home row's, the item page's and the item panel's on the board page), and the chips clear after the send; a send that is refused keeps them, so the note can be sent again. The item page's History shows the files of a note: an image as a thumbnail, any other file as a download link.

## Limits

| Limit | Value | Answer |
|---|---|---|
| One file | 10 MB | 413 "files are limited to 10 MB" |
| One image (png, jpeg, gif, webp, by its first bytes) | 5 MB | 413 "images are limited to 5 MB" |
| Files on one note | 4 | 400 |
| Uploads waiting on one item | 8 | 400 |
| All memo files on the server, pending ones included | 100 MB | 507 |

An image is kept as it was uploaded, so a larger one is refused, not shrunk. The constants are in `stackshot/service/memo_files.py`. An upload is written to disk in pieces and is refused as soon as it passes its limit (the declared length is read first); a refused or cut-off upload leaves nothing.

## Where they are kept

Under `<paths.state>/memo-files`, never in the item store (the store is published). `pending/<item>/<id>/<name>` holds an upload not sent yet; `<item>/<id>/<name>` holds a sent file. The name is cleaned (no directory part, no control character, at most 120 characters in all, the `.bin` included); a name ending `.tmp` or `.lock` gets `.bin` after it. An item that is re-keyed (a temporary id replaced by its final one) keeps its files under the old id; a download looks under the old id too. An upload in progress is `upload.tmp`.

## What a session is told

The notice line of the note ends with `[files: name (size), ...]`. `get` shows the same on the answer line and a `files:` block with the address of each file for a machine to fetch with its token. A session with no shell or token reads a file with the MCP tool `get_file(item_id, file_id)` (the ids are the ones in that address), found as the client route finds it and checked by the same rule (the id must be on one of the item's answers). It judges by the file's first bytes, never its name: an image (png, jpeg, gif, webp) of at most 1 MB and 1568 pixels on its long edge comes back as an image the model sees; a bigger one (a phone photo of up to 5 MB) comes back as a downscaled JPEG copy, made on each call and stored nowhere: upright by its EXIF orientation, its long edge at most 1568 pixels, at most 900 KB, GIF by its first frame, with a line giving both sizes and the client address of the original, which stays on the server unchanged (an image Pillow cannot read, or of over 100 million pixels, comes back as text with the reason); a text file of at most 100 KB (no NUL byte, at most 2% of its characters not UTF-8) comes back as its text, decoded as UTF-8 with replacement; every other file and a bigger text file come back as name, size, type and the client address, never their bytes. An unknown item, an id that is not on the item or a file already removed is one refusal line. Photo location data is kept as uploaded in the stored original; the downscaled copy has none. The History of the item names the files.

## Removal

The daily timer `stackshot-memo-files-clean` (04:20, installed by `./install.sh units`; an install run with `STACKSHOT_READ_ONLY=1` leaves it out and removes an installed one, and the program itself does nothing on a standby, whose environment says so or whose store carries the copy job's `.synced-at` marker) runs `stackshot memo-files-clean` (`--dry-run` says what it would remove). It removes the files of an item 30 days after the item closed (the item's `state_updated`, else `updated`) when the newest of its files is 30 days old too, and any upload never sent after 24 hours. An open item, an item that cannot be read or is not in the store keeps its files.

## The standby

The standby copy carries the files with the state directory (see [standby-copy.md](standby-copy.md)). An upload in progress is a `*.tmp` file, which the copy leaves out, so a slow upload never makes a copy retry. A sent file does not change again, so the copy's locks do not wait for it. `standby-push` sends the whole copy every 5 minutes, unchanged files included; the 100 MB cap bounds that. A read-only standby refuses an upload (503) like any other write.
