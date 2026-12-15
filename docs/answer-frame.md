# The answer frame

What this page covers: one item's answer block that another site of yours shows in a frame: how to turn it on, the address, what each caller sees, the messages between the frame and the page that holds it, how an answer is sent, and what protects it. Back to the [README](../README.md).

The code is `stackshot/web/routes/answer_frame.py` (who asks, the headers) and `stackshot/web/ui/answer_frame.py` (the page, its states and its script). The tests are `tests/answer_routes_scenario.py` (the routes) and `tests/answer_frame_check.py` (a browser; CI runs it).

## Turning it on

Each person sets the origins of their own sites, signed in to the board:

```
POST /prefs/frame-origins
{"origins": ["https://chat.example.com"]}
```

- The setting is per person, kept on the server beside the language, and read on every request. An empty list removes it. At most 8 entries; a bad entry refuses the whole save (400) with the entry named.
- The page uses the viewing person's list. A person with none, and a request with no board session, are answered by the board's config list (below); with that empty too the address is answered like one no route has, and no response of the board says anything new about frames.
- Every answer of the page says `Vary: Cookie`, as which origins it names depends on who asks.

The board's config list is the fallback, still honored in this release and to be removed in a later one. Move your origin to your own setting:

```toml
[ui]
answer_frame_origins = ["https://chat.example.com"]
```

- That list is empty by default, and the shared board config need not carry a person's site any more.
- Each entry, in either place, is exactly `https://<host>` or `https://<host>:<port>`: no path, query, trailing slash, wildcard, space, semicolon, comma or quote, no user name, and a name in ASCII (a name in another script in its `xn--` form). A bad entry in the config is a note (`stackshot doctor`, the server's start) and is ignored; in a person's own list it is refused when saved. It never reaches a header. Both are read live.
- The board has to ask for a sign-in itself (`[auth] ui_open = false`, with auth on). A board served open, or with auth off, issues no board session, so the frame only ever shows its sign-in link.
- The page that holds the frame has to be on the same site as the board, over https (for example `chat.example.com` beside `board.example.com`). The sign-in cookie is `SameSite=Lax`, which a browser does not send into a frame under another site's page: there the frame always reads as signed out.

## The address

`GET /items/<key>/answer-frame?lang=<code>&theme=dark|light`

- `<key>` is the item as its page's own address takes it.
- `lang` is a language the board can draw (`en`, and the one in `[ui] locale_dir`). Without it, or with another value, the frame is in the signed-in person's board language; signed out, English.
- `theme` sets the colors. Without it, or with another value, the frame follows the device.
- `surface=<name>` (optional) names the screen of the site that holds the frame, for the log of sends ([the request log](request-log.md#sends-from-the-pages)); without it a send from the frame is logged as `answer-frame`.

The page is the answer block alone, as the home page's Your move draws it: the question, the item's draft if it has one, the option cards, the note box and Confirm. It draws no title and no link to the item; the page that holds it knows both. It is as tall as its content and fits a width of 390 px without scrolling.

## What it shows

| State | When | What is on the page |
|---|---|---|
| `open` | The item is on the signed-in person's move and has options to pick (stored ones, or Yes and No). Also after a send that did not go through. | The question and the form. After a failed send, a line that says nothing was sent and why. |
| `sending` | A send is under way. | The form, locked. |
| `answered` | There is no question with options for the person, and an answer to show. In a frame that drew a question: an answer recorded since it first drew one, here or on the board, also while the item stays on the person's move (a step beside the question, say). On a first load or a reload: the item's latest answer, only while the item is not on the person's move and stores no question asked or taken back since. A frame that has drawn no question reads again by that same rule; one first drawn `closed` then also needs the answer to be recorded since that first drawing. | The recorded answer: the question, who answered and when, the card and the note. Nothing can be pressed. |
| `changed` | The question is not the one this frame drew. | One line and a link to the item. Loading the frame again shows the new question. |
| `closed` | There is nothing to pick and no answer to show by the rule for `answered`, or the item does not exist, or it asks another member (a board of several members). While the item is on the person's move for something else (a step, say), an answer from before the frame was first drawn is never shown, and a first load or a reload shows no answer. A frame first drawn `closed` does not show such an older answer when it reads again either, also after the item leaves the person's move. A [question typed in place of an answer](asks-and-answers.md) on a decision (its record keeps the ask) decides nothing, and no answer older than it is shown; a question typed as a comment, or kept from an out-of-date form, hides nothing. | One line and a link to the item. |
| `signed_out` | The request carries no board session. | A link that opens the item on the board in a new tab, and nothing of the item. An item that does not exist gives the same page. |

`changed` is a reading against the question first drawn, so only a frame that is already showing reaches it. A first load shows the question as it stands.

## Messages to the page that holds it

The frame posts this to `window.parent`, on load and whenever a field changes:

```json
{"source": "stackshot", "kind": "answer-frame", "v": 1, "item": "<key>", "height": 420, "state": "open", "typing": false}
```

- `height` is the content's height in CSS pixels. Give the frame that height and nothing scrolls inside it.
- `state` is one of the states above.
- `typing` is true while the note box has the focus.
- No message holds a word of the item, the answer, or a token.
- The target origin is always one of the origins named for this response (the person's own list, else the configured ones), never `*`. A configured origin that is not the parent's receives nothing.

## Messages from the page that holds it

Both are taken only when the sender is the parent window and its origin is one of those. `source` is any string.

| Message | What the frame does |
|---|---|
| `{"source": "...", "kind": "answer-frame", "v": 1, "do": "refresh"}` | Reads the item again. A pick and a typed note stay when the question is unchanged. |
| `{"source": "...", "kind": "answer-frame", "v": 1, "do": "theme", "theme": "dark"}` | Switches the colors (`dark` or `light`). |

A frame that shows `signed_out` also reads again by itself when it comes back into view, so a sign-in made in the new tab shows without the parent doing anything. A frame that had shown no question yet then loads itself again, so it draws in the signed-in person's language (one first drawn `closed` only reads again: it was drawn signed in); one whose sign-in ran out keeps its pick and note.

## Two frames of one item

Frames of the same item on one page share the pick, the note, a send under way and how it ended, over a `BroadcastChannel` on the board's own origin. The parent does nothing for it.

## Sending an answer

Confirm (or the Send arrow) posts the form to the board's one answer route, `POST /items/<key>/answer`, with every check that route makes: a board session, the board's own origin, the token of this person and this item, and the reference of the question the form showed (a pick on a question rewritten since is not recorded). The answer is recorded under the signed-in member, as from the item's page. A request whose `Accept` header is exactly `application/json` gets `{"sent": "<code>"}` in place of the redirect, with the same codes the item page's notices read; nothing else about the route differs. The frame words those codes as the home page does, except a recorded answer, where it says only that the answer was recorded: the item may stay on the person's move for a step. A session's or a machine's token is not a board session and cannot answer here.

## What protects it

- Only this route's responses say who else may show them: `Content-Security-Policy: frame-ancestors 'self' <the viewing person's origins, else the configured ones>` and no `X-Frame-Options`, with `Cache-Control: no-store` and `X-Content-Type-Options: nosniff`. Every other response keeps what `stackshot/web/frame_guard.py` gives it. `frame-ancestors` is checked against every page above the frame, so a configured origin that is itself framed by another site shows nothing.
- A GET writes nothing to the board's data. Loading the frame counts as a visit for the length of the sign-in, as opening any board page does.
- What an item says is escaped, and the page's script reads its data from escaped attributes, never from text written into the script.
- Clicks. A page that may frame the board could try to place something over the frame, or move it, so that a person presses what they did not mean to. Answering takes two presses at two places (a card, then Confirm), nothing is picked beforehand, Confirm stays off until there is a pick or a note, and the parent can only ask for a refresh or a theme. It cannot read the frame, pick, type or send. These lower the risk and do not remove it: list only origins you run and trust as you trust the board.

## Known limit: an installed web app

A site installed to a phone's home screen may keep its cookies apart from the browser's, depending on the platform and its version. Where it does, a sign-in made in the page the link opens does not reach the frame, which stays signed out inside the installed app. Check this on the devices you use before relying on the frame there.
