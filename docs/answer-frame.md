# The answer frame

What this page covers: one item's answer block that another site of yours shows in a frame: how to turn it on, the address, what each caller sees, the messages between the frame and the page that holds it, how an answer is sent, and what protects it. Back to the [README](../README.md).

The code is `stackshot/web/routes/answer_frame.py` (who asks, the headers) and `stackshot/web/ui/answer_frame.py` (the page and its states); the page's script and styles are `stackshot/web/ui/static/answer-frame.js` and `answer-frame.css`. The tests are `tests/answer_routes_scenario.py` (the routes) and `tests/answer_frame_check.py` (a browser; CI runs it). For a phone web view or an emulator, `tests/answer_frame_stub.py` serves a throwaway board over plain http with sample items and a made-up sign-in; its docstring is its contract. It is test code: the server has no such sign-in and no setting for one.

## Turning it on

Each person sets the origins of their own sites, signed in to the board:

```
POST /prefs/frame-origins
{"origins": ["https://chat.example.com"]}
```

- The setting is per person, kept on the server beside the language, and read on every request. An empty list removes it. At most 8 entries; a bad entry refuses the whole save (400) with the entry named.
- The page uses the viewing person's list. A person with none, and a first load with no board session, get the address answered like one no route has, and no response of the board says anything new about frames. There is no setting in the board's config that turns it on: the board is shared, and the list is the person's own.
- The app: with `[sala_app]` on, an admin who has a list also gets the frame from the origins `[sala_app] origins` names, where the app shows its pages. Nobody has to add them. With an empty list there is still no frame, and another member's list is all their frame takes.
- Every answer of the page says `Vary: Cookie`, as which origins it names depends on who asks.
- Each entry is exactly `https://<host>` or `https://<host>:<port>`: no path, query, trailing slash, wildcard, space, semicolon, comma or quote, no user name, and a name in ASCII (a name in another script in its `xn--` form). A bad entry refuses the save. It never reaches a header. The list is read live.
- The board has to ask for a sign-in itself (`[auth] ui_open = false`, with auth on). A board served open, or with auth off, issues no board session, so the page does not exist there: every request is answered like an address no route has.
- The page that holds the frame has to be on the same site as the board, over https (for example `chat.example.com` beside `board.example.com`). The sign-in cookie is `SameSite=Lax`, which a browser does not send into a frame under another site's page: there a first load carries no board session and is answered like an address no route has.

## The address

`GET /items/<key>/answer-frame?lang=<code>&theme=dark|light`

- `<key>` is the item as its page's own address takes it.
- `lang` is a language the board can draw (`en`, and the one in `[ui] locale_dir`). Without it, or with another value, the frame is in the signed-in person's board language.
- `theme` sets the colors. Without it, or with another value, the frame follows the device.
- `surface=<name>` (optional) names the screen of the site that holds the frame, for the log of sends ([the request log](request-log.md#sends-from-the-pages)); without it a send from the frame is logged as `answer-frame`.

The page is the answer block alone, as the home page's Your move draws it: the question, the item's draft if it has one, the options, the note box and Send. An option is a one-press button (see [Sending an answer](#sending-an-answer)) or a card to pick before Confirm. It draws no title and no link to the item; the page that holds it knows both. It is as tall as its content and fits a width of 390 px without scrolling.

## What it shows

| State | When | What is on the page |
|---|---|---|
| `open` | The item is on the signed-in person's move and has options to pick (stored ones, or Yes and No). Also after a send that did not go through. | The question and the form. After a failed send, a line that says nothing was sent and why. |
| `sending` | A send is under way. | The form, locked. |
| `answered` | There is no question with options for the person, and an answer to show. In a frame that drew a question: an answer recorded since it first drew one, here or on the board, also while the item stays on the person's move (a step beside the question, say). On a first load or a reload: the item's latest answer, only while the item is not on the person's move and stores no question asked or taken back since. A frame that has drawn no question reads again by that same rule; one first drawn `closed` then also needs the answer to be recorded since that first drawing. | The recorded answer: the question, who answered and when, the card and the note. Nothing can be pressed. |
| `changed` | The question is not the one this frame drew. | One line and a link to the item. Loading the frame again shows the new question. |
| `closed` | There is nothing to pick and no answer to show by the rule for `answered`, or the item does not exist, or it asks another member (a board of several members). While the item is on the person's move for something else (a step, say), an answer from before the frame was first drawn is never shown, and a first load or a reload shows no answer. A frame first drawn `closed` does not show such an older answer when it reads again either, also after the item leaves the person's move. A [question typed in place of an answer](asks-and-answers.md) on a decision (its record keeps the ask) decides nothing, and no answer older than it is shown; a question typed as a comment, or kept from an out-of-date form, hides nothing. | One line and a link to the item. |
| `signed_out` | A frame that is already showing reads again and its sign-in has run out: the read comes back as a sign-in redirect, or as a page that is no frame. | A link that opens the item on the board in a new tab, and nothing of the item. |

`changed` is a reading against the question first drawn, so only a frame that is already showing reaches it. A first load shows the question as it stands.

With [item translation](item-translation.md) on, the item's own words are in the frame's language (`lang`, else the person's), as on the item's page: the question, the option labels and lines, the reference links' labels and canvas title, and in `answered` the question that was answered, the card and the note. Nothing is sent to be translated by loading the frame: a string with no stored translation shows as written, and so does the whole of an open decision that is not translated yet. A button posts the stored label, the text to paste stays as written, and an item switched to its original on its page (*Show original*) is read so in the frame too.

## Messages to the page that holds it

The frame posts this to `window.parent`, on load and whenever a field changes:

```json
{"source": "stackshot", "kind": "answer-frame", "v": 1, "item": "<key>", "height": 420, "state": "open", "typing": false}
```

- `height` is the content's height in CSS pixels. Give the frame that height and nothing scrolls inside it.
- `state` is one of the states above.
- `typing` is true while the note box has the focus.
- No message holds a word of the item, the answer, or a token.

And on every `pointerdown` in the frame, before the finger or button lifts, so the page can keep the frame still under it (a page of another origin hears nothing of a touch until it ends):

```json
{"source": "stackshot", "kind": "answer-frame", "v": 1, "item": "<key>", "event": "pressed"}
```

It has no `state` or `height`, says nothing about where the press landed, and no message follows for the release.

- The target origin is always one of the origins named for this response (the person's own list, and the app's for an admin), never `*`. A listed origin that is not the parent's receives nothing.

## Messages from the page that holds it

Both are taken only when the sender is the parent window and its origin is one of those. `source` is any string.

| Message | What the frame does |
|---|---|
| `{"source": "...", "kind": "answer-frame", "v": 1, "do": "refresh"}` | Reads the item again. A pick and a typed note stay when the question is unchanged. |
| `{"source": "...", "kind": "answer-frame", "v": 1, "do": "theme", "theme": "dark"}` | Switches the colors (`dark` or `light`). |

A frame that shows `signed_out` also reads again by itself when it comes back into view, so a sign-in made in the new tab shows without the parent doing anything. A frame whose sign-in ran out keeps its pick and note, and shows them again once it reads signed in.

## Two frames of one item

Frames of the same item on one page share the pick, the note, a send under way and how it ended, over a `BroadcastChannel` on the board's own origin. The parent does nothing for it.

## Sending an answer

**One press.** Each option is a button: a press sends it, with whatever the note box holds. That holds for stored options, Yes and No (also where the ask recommends neither) and a consent step. The exception is an answer that may send a text, which is never one press. An answer counts as one when the item holds a draft, or one is in Gmail (the decision's reference links, ask or options link a `#drafts` or `compose=` address or a Gmail link labelled a draft, or the draft head says so), or, with no draft, when the question speaks of sending or posting something to someone. That is read from the whole question, not from what an option is called: every part of the ask, every option's label and line, the step and the open steps in `next`, in English and Korean (`web/ui/answer_frame.py` `speaks_of_sending`, which includes the words of `model/draft.py` `names_text` and the configured ones). In English, words that send nothing are passed over: answering on the item or the board, "your answer" followed by what it settles (unblocks, decides and the like), and nouns such as a response time or an error message. It over-matches on purpose: a wrong hit costs one tap on the board. With the draft on the item the answer takes a pick and then Confirm: the first pick sends nothing and opens the draft above Confirm. Where the Gmail draft is linked or holds the text, the block says the Gmail draft is what goes out. With no draft on the item, the block has no button and no form, only links to read the draft, where the decision links it, and to answer on the item. The state stays `open`, so a page that draws buttons of its own for the item keeps them. A consent step sends no draft, so it stays one press while its question is the one drawn; a decision asked beside it follows the rule above. The reading is by words, so a send said in none of them is one press. Nothing in the address, the parent's messages or the config turns one press on or off.

A button takes no press it should not:

- The page is served with the buttons off; its script turns them on.
- For half a second after they are drawn, drawn again (a refresh that swaps the block, signing in again, a send that failed, a new frame for the same item), the frame changes width or is shown again after being hidden (`display: none`), or something inside it changes height and moves them, they are off, and a press begun then sends nothing when it is let go.
- A press that slides off its button sends nothing.
- They are locked while a send is under way.
- Where the browser tracks visibility (`IntersectionObserver` with `trackVisibility`, as Chromium does), a press on buttons that the parent page covers or fades sends nothing and the frame says so; uncovered, they are off for half a second again. This also refuses a press while something legitimate lies over part of the options, such as a floating button of the parent's. A parent that scales the frame down or fades it gets every press refused, on purpose.
- Each frame holds one item, so of several frames on a page a press answers only its own.

The frame cannot see that the parent moved it on the page. A page that embeds it keeps a card from moving under a finger and keeps its own elements off the buttons.

A press on a button, Confirm or the Send arrow posts the form to the board's one answer route, `POST /items/<key>/answer`, with every check that route makes: a board session, the board's own origin, the token of this person and this item, and the reference of the question the form showed (a pick on a question rewritten since is not recorded; the draft and its head are part of the reference, so neither is a pick made before the recipient changed). The answer is recorded under the signed-in member, as from the item's page. A request whose `Accept` header is exactly `application/json` gets `{"sent": "<code>"}` in place of the redirect, with the same codes the item page's notices read; nothing else about the route differs. The frame words those codes as the home page does, except a recorded answer, where it says only that the answer was recorded: the item may stay on the person's move for a step. A session's or a machine's token is not a board session and cannot answer here.

## What protects it

- Only this route's responses say who else may show them: `Content-Security-Policy: frame-ancestors 'self' <the viewing person's origins, and the app's for an admin>` and no `X-Frame-Options`, with `Cache-Control: no-store` and `X-Content-Type-Options: nosniff`. Every other response keeps what `stackshot/web/frame_guard.py` gives it. `frame-ancestors` is checked against every page above the frame, so a listed origin that is itself framed by another site shows nothing.
- A GET writes nothing to the board's data. Loading the frame counts as a visit for the length of the sign-in, as opening any board page does.
- What an item says is escaped, and the page's script reads its data from escaped attributes, never from text written into the script.
- Clicks. A page that may frame the board could try to place something over the frame, or move it, so that a person presses what they did not mean to. Where the options are one-press buttons, one press answers, so a listed embedding page is trusted not to lay itself over the frame or move it under a finger (what the frame refuses of that itself is under [Sending an answer](#sending-an-answer)). Elsewhere answering takes two presses at two places (a card, then Confirm). On a button, what guards against a mis-tap in place of that second press is the list under [Sending an answer](#sending-an-answer): the half second with the buttons off after every draw, a slipped press sending nothing, the same half second after a late load or a resize, and a covered press being refused. Nothing is picked beforehand, Send and Confirm stay off until there is a pick or a note, and the parent can only ask for a refresh or a theme. It cannot read the frame, pick, type or send. These lower the risk and do not remove it: list only origins you run and trust as you trust the board.

## Known limit: an installed web app

A site installed to a phone's home screen may keep its cookies apart from the browser's, depending on the platform and its version. Where it does, a sign-in made in the page the link opens does not reach the frame, which then gets no frame inside the installed app. Check this on the devices you use before relying on the frame there.
