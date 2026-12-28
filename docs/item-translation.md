# Item translation

Item and canvas text can be kept in every language the board supports, English and Korean: when it is saved, it is translated once into whichever of the two it is not written in, and the translation is kept beside the original. This is off by default. A reader sees it in their own language on the item page, in the side panel, in the [answer frame](answer-frame.md) and in the lists (home, the all-boards page, Closed, a project page and search results); notifications still show the original, and nothing the agent tools return changes. The client API returns a translation only when a read asks for it with `locale=en` or `locale=ko` ([client contract](client-contract.md)); without it every answer is the text as stored.

## Turning it on

```toml
[translate]
enabled = true
aws_profile = "translator"      # whose credentials call Bedrock; unset = boto3's own default chain
region = "us-east-1"            # unset = the profile's
daily_cap_usd = 1               # unset means no call
```

Then restart the server. The model is `global.anthropic.claude-haiku-5-5` unless `model` names another one. The call is Bedrock's Converse API, so the profile needs `bedrock:InvokeModel` on that model. boto3 comes with the server extra.

With no `[translate]` section, or `enabled` anything but `true`, no thread starts, nothing is sent anywhere and nothing is written.

## What happens

- A save does not wait for a translation and cannot fail because of one. A thread of the server looks every few seconds for item files that changed, whoever wrote them, and translates the strings it does not have yet.
- Translated: the title, the description, the goal, the next steps and their status lines, the step asked of a person, the question with its options and brief, the reference links' labels, answers, the timeline's sentences, the reason, outcome, check, `then`, wait reason and draft.
- Not sent: test items, a string over 20,000 characters, and a string that, code and links aside, has fewer than 12 Latin letters or has Hangul at least a sixth as many as its Latin letters. An option's label is the exception: a button is sent however short it is, unless it has Hangul. Korean text that holds an English word of its own (not code, a link, an id, a file name or a product name) is sent too, so that the word is rewritten in Korean: such text is not done.
- Code, link targets, URLs, item and PR ids, page and session names, file names and identifiers are replaced with placeholders before the call and put back afterwards. Fenced blocks are not sent at all. Item text is sent as data, apart from the instructions. The instructions also say what a mark stands for, and what kind of thing it is, when it is a name, an agent's session name or id (which can be the one who acts), an item, issue or PR id (which never is; an older letter-and-number id only where the board holds that item, so that `s3` or `p95` is not called one) or a code span of 80 characters or fewer, so that sentences such as ``no `+` means stop`` or `before the <id> pick` are read right.
- Keeping text as written: wording between `{keep}` and `{/keep}` in any item field (a draft post, an email or a message to send; it may run over several lines) is cut out before the call and put back after it byte for byte, so the model never sees it. The Korean copy holds the markers, and every page draws the text without them (the markers show only where the text is read raw, such as the agent tools and the lists' search excerpt). A field that is only a kept span is not sent at all. A marker with no partner is plain text. Keep a span inside one bullet or one brief line: a page that draws a piece of a field looks that piece up by itself. Spans cannot nest.
- An option's label and line get one more check: each session name, item id, PR reference and number of the English stands in the Korean once for each use, a session name has a particle (or a colon, or a comma before the next name) right after it, and the line is not empty or cut off. An answer that fails is asked for once more, under the same cap; if that one fails too, the English is stored as the string's Korean, so the line shows in English and is not asked again. Both failures are logged to stderr, without the text. A string that fails costs one more call, so this at most doubles the calls for option strings. The check reads no meaning: a wrong verb or who does what to whom passes it. The particle after a session's name is put in the form its sound asks for, in every field.
- One call per string, as numbered lines. The answer is thrown away if a line or placeholder is missing or repeated (a line written twice in the very same words is taken once; two placeholders that stand for the same words may be written as one of them twice, a name's placeholder may be written again for a pronoun that can stand for a person, once for each such pronoun in the English line, and a `their` after `A and B` may name each of them again, and a placeholder that the answer writes out once as the very words it stands for is put back), a digit is lost, text came before the first line, a code fence was added, or a sentence of it ends in a plain verb form (see Register below). A line the model broke in two (text with no number after a numbered line) is joined back onto it with a space. When a string of several lines comes back with the wrong line numbers, it is asked for again once, one call a line, and the answers are joined; a placeholder failure is not retried that way. Those calls count in the same cap and spend log. The next try of a rejected string is told why the last answer was thrown away and, for placeholders and digits, what each line must hold (the process remembers this; after a restart a try starts without it). A call may write up to 8,192 tokens and 2 more for each character sent, 16,000 at most: the model's thinking comes out of the same budget, and only what it writes is paid for. A string gets three tries. A particle written with itself in brackets is written once. What a placeholder stands for is put back exactly, and no particle repair changes it. The instructions end by asking for the numbered form again.
- A string that used all three tries is parked, not dropped: the server retries it by itself, with three fresh tries, after 1 hour, then after 6 hours, then after 24 hours. After the last of those four rounds it gives up and the original stands for good, with one line on stderr, `translate: <id>: gave up after 4 rounds` (never the text). A string stored later clears its parking. The retries use the daily cap like any call and nothing is sent to a person. To tell the state, read the item's cache file: a string in `parked` with a `retry_at` (seconds since the epoch) is waiting for round `rounds` + 1, and one with `"retry_at": null` has been given up. An edit to the string gives it a new hash and a clean start.
- When the service cannot be reached or refuses the call, or boto3 or the credentials are missing, the translator says so once on stderr and tries again a minute later. No string loses a try.

## Which language is made

- Korean is made for English text, by the rules above and below. English is made for text with Hangul at least a sixth as many as its Latin letters; only its lines that hold Hangul are sent. Both use one call format, the same placeholders and checks of placeholders and digits (a month's name may stand for its number), the same tries, parking and cap. An answer still in Korean is thrown away; Korean that the source quotes may stay beside the English. When the try that closes a string's first round was a rejected answer, the English is given up: no later round is paid for. The Register, people's names and `sala` checks, the option checks and the reuse of lines below are for Korean only.
- Korean goes first: in each pass the thread does every Korean piece before the first English one, and makes no English call after a Korean call was refused. An item or canvas saved during the English work is translated into Korean before the next English string. The two share one daily cap, so English calls made earlier in a day still count against it.
- English is made only for what is saved or changed after the server first runs with it. An item or canvas saved before that gets no English until it changes (a changed item has all its strings translated); `--backfill` makes Korean only.
- A translation not made yet shows the text as written.

## Register

The Korean is written in polite speech (*jondaenmal*: the -hapnida or the -haeyo style, the same one throughout a string), never in plain speech (*banmal*). The prompt says so, and an answer is checked: when a sentence's last Korean word ends in a plain verb form (-da but not -nida, -jwo, -hae, -ya, -ra, -eo, -ji, -kka), the answer is thrown away and counts as a failed try. A noun fragment or a label line has no verb ending and passes (so does a last word that is the bare word "da" (all), as in an option labelled "both"); a quotation the source itself holds is left out of the check, since a person's words stay as they were said, a line whose source is itself in the plain register (Korean text with an English word in it) is not held to it, and a canvas page's text nodes are not checked. The server does not look again at strings cached before the check. `python3 -m stackshot.tools.translate_retranslate_plain` lists the cached strings that fail it (a dry run), and with `--apply` marks them in the cache so that the translator makes them again; the stored Korean stays on the page until an accepted answer replaces it.

## What a string is

The same English reads differently as a title, a button and a step, so the instructions of a call name the role of its string (`item_roles`, `ROLES` in `service/translate.py`), and the context puts the other half of an option first (a label with what picking it does, a line with its choice):

- the title of an item that is not completed: work still to be done, in the -(ha)gi form, even when the English reads as a state;
- an option's label: a choice to pick, never a statement of fact;
- an option's line of an open decision: what happens if it is picked, with the same actor and action and no added cause;
- a next step or a plan step not yet done: work not yet done, never in the noun form of a finished act;
- the title of a completed item: the name of a piece of work, never a request;
- a goal: the state aimed at, not yet true, even when it reads as a fact;
- a status line (a step's tag, the wait reason): what is going on or waited for, never an order.

An answer that is a formal statement (ending in -nida) or a request to the reader (ending in -seyo and the like) for the title of an open item is rejected and counts as a try; a request is also rejected for a completed item's title, a goal and a status line. Two such endings pass for all four: a prohibition kept as one, where the last sentence of the English opens by forbidding (`Do not`, `Never`, `WARNING: not`; not a description such as `Never deployed`), and a polite question where the English is a question. A status line or a goal (and a completed item's title) may also end in an honorific statement that asks nothing of anyone: `-an gyeseyo`, `-eopseuseyo`, `-aniseyo`. So is an answer that loses one of the product names gbrain, stackshot or salamander, whatever the string is. A label is told not to be one, but its ending is not checked: a label such as `Not yet` or `Yes, it is fine` is rightly a sentence, and a label out of tries would show its whole open decision in English. A string that was translated before keeps its stored Korean; `stackshot translate --item <id>` makes one item's strings again.

The line above a command box ("Runs on <machine>", "Type at <machine>", "In PowerShell") is no item text: it comes from the string table, in the page's language.

## People's names

A person's name written in Latin letters stays as written in the Korean text. The prompt says so: never write it in Hangul, never transliterate it, never guess a spelling. When a name has a real Korean spelling that differs from what a model would write, give it in a names file, a JSON object outside the repository, and name the file in the config:

```toml
[translate]
names_file = "~/.config/stackshot/translate-names.json"
```

```json
{"Alex Example": "<the Korean spelling of the name>"}
```

For each field sent, the pairs whose Latin name stands in it are added to the prompt as required spellings. The answer is checked, and it passes when the name stands in either accepted form: the Latin form as written in the source (a Korean particle or an English `'s` after it is fine) or, for a listed name, the listed Korean form. Any other spelling (a transliteration of the model's own) is thrown away and counts as a failed try, like any answer that fails a check; so does an unlisted name that an English possessive marks as a person's (`Qwerty's`) and that the answer does not keep as written (a short list is exempt: places, products, days, times and words that take `'s` as a contraction, such as `Today`, `Week`, `She`, `Let` or `Nothing`; so is a word that the item also writes in lower case, such as `Upstream's` beside `upstream`). The next try of that string is told which names it got wrong and which forms are accepted. A name with no entry stays in Latin letters. With no setting, a missing file or one that is no JSON object, translation goes on with the keep-as-written rule alone and says so once on stderr. The file is read again when it changes; no restart is needed.

A stored translation is not made again when the file changes. To make one item's Korean again, drop it and translate it under the cap:

```sh
stackshot translate --item <id> --cap-usd 1
```

`--cap-usd` counts every backfill and `--item` run so far, apart from the daily cap, as it does for `--backfill`: give a number above what they have spent. `<id>` is the item's stored id, a letter and a number (`a12`). The item's strings are marked to be made again (`redo` in its cache file) and their tries and parking cleared, then each is translated once more; the other items and the item's earlier versions are not touched. The stored Korean stays on the page until an accepted answer replaces it. If the run stops (the cap, the service), run the same command again; the server's thread also picks up what is still marked after its next start. From a checkout, `uv run --extra server stackshot translate --item <id> --cap-usd 1`.

`python3 -m stackshot.tools.translation_names_report [--json] [--max N]` is a read-only report: for every open item of every board the server knows it lists the words that look like a person's name (a capitalized word or two in the English text, with a stoplist; the heuristic is in the file's docstring), the English and Korean sentence beside each, whether the Latin name still stands in the Korean text and whether the names file has it. A name gone from the Korean comes first. It prints counts, ids, subjects and snippets only, at most 200 rows, and always exits 0.

## The product name `sala`

In Korean script `sala` is two syllables, U+C0B4 U+B77C. The prompt says so, and an answer that writes U+C0AC U+B97C U+B77C where the English does not is thrown away and counts as a try. A translation stored before stays until its item is made again with `--item`.

## The item's sense

A phrase is read in the sense its item gives it. Each string of an item goes to the model with the item's context in the instructions (never in the numbered lines): the subject, the goal and the item's other strings, each cut to 240 characters and 1,200 in all, the string itself left out. The model is told that this text is only for the sense of a phrase and is never translated or copied into the answer; it is not stored. So "the school site" in an item about an event called FHE School 2027 is the event's site, not a public school.

- Event names of the subject and goal (capitalized words that end in a year, such as `FHE School 2027`, or an acronym with capitalized words after it, and each without its year) are kept as written like a session name: a placeholder stands for them in the call, so an answer that loses one is thrown away. The prompt also says that event, product and program names (FHE School, Examplecon, rump session) stay in the original.
- A person's board answer (`Dana's board answer`) is that person's answer on the item, never a board named after them. The call says so when the line holds such a phrase, and an answer that writes a board word right after the name (the name, an optional possessive particle, then a board word) is thrown away.
- An option's label and line are sent with one more instruction: the line is an option of a decision, so a line is translated as a statement or a noun-form label and a label as a noun-form label, neither as a question, and keeps who acts and which side connects to which. Without it the model writes some statement options as questions. A translation already stored is not redone.
- A technical or academic term is written in Korean only in a form the field already uses (a term list such as the Korean Mathematical Society's, KCI, RISS, DBpia, earlier published posts); the model never coins one by translating the English. Where it knows no such form it keeps the English term with a short Korean explanation at its first use. This one is a prompt rule only.

A stored translation is not made again when this changes; `stackshot translate --item <id>` makes one item's again.

## On the page

The item page and the side panel show, in the page's language, the translation of each piece they have one for, and so does the answer frame in its own language (`lang`, else the person's). A piece with none, or whose translation failed, shows as written, with no gap and no notice. One icon button at the title of an item that has a translation, *Show original*, switches the whole item to the original and back and shows as pressed while the original is on; the choice is kept in a cookie of that browser.

The lists show the same translations: titles, the question and its options, the next step and a close reason. Search still matches the original words, so its excerpt is the original too. The button's choice applies to the item page, the side panel and the [answer frame](answer-frame.md), not to the lists. A translation stored since the home page was last drawn redraws it at the next load.

It is a matter of drawing only. An answer button reads in the page's language and posts the stored label. The text to paste (the draft) always shows as written, since it is copied and sent on as it is. The History and Comments folds show as written too.

## Canvases and the client API

The same thread translates a canvas's title and the text of its current page, and the one cache holds it (`canvas-<n>.json`, beside the items'). Only the page's text is translated, a few pieces to a call. A piece is one text node, except where an inline tag (a link, a tooltip span, bold, a button, code, an image) cuts a sentence: that sentence is sent whole, with a mark for each tag, and the Korean page carries each tag, attributes and all, around the Korean words that mean what it held. Tags that only sit side by side, such as a row of links or chips, stay one piece each, and so does each side of a `br` or a block tag. A bold label that opens a block is its own piece: a `b` or `strong` with nothing but space, an image or markers before it, followed by plain text, when that text starts with an enclosed number (a circled digit), or when the label ends in `.`, `:`, `!`, `?` or an enclosed number and the text starts with a capital letter, or when a label of two words or more has its text right against the closing tag, with no space on either side of it, and that text starts with a capital letter (an option card: `<b>Both later</b>Neither`); no word can then move between the label and the text. A marker is a `span` holding one word of at most 16 characters, such as an option letter or number or a "Recommended" chip; where the label is cut, each marker is a piece of its own too. A lone capital letter marker is also cut off when the text after the bold starts with a capital letter or an enclosed number; a single letter is never sent, so it stays as written. Any other bold opening stays part of its sentence, so `<b>Ask</b> Dana first` is one piece. Not covered: a label with no closing punctuation or number and a space before an ordinary word (`<b>Summary</b> The ...`), a one-word label with the text against it, one before a lowercase word, a label in another tag (a styled `span`), one after a `span` of more than one word, or wrapped in a further inline tag, and one followed by a tag. A line of an answer that loses a mark, or breaks the nesting, is left out and asked again alone; the other lines are kept. A sentence that is out of tries is translated one text node at a time. Tags, attributes, comments, scripts, styles and the content of `pre`, `code`, `kbd`, `samp`, `svg`, `math`, `noscript`, `template` and `textarea` come back byte for byte, and a translation is escaped so it cannot open a tag. So does the content of an element that carries `translate="no"` or a `data-deliverable-lang` attribute with a value (`data-deliverable-lang="en"`: text that is a deliverable in the language it is written in, such as a draft post, an email or a message to send): the whole element, with what is inside it, stays as written in the Korean view, and none of its text is sent. A page whose `html` tag carries `translate="no"`, or declares a language other than English and Korean, is served as written in every reader's view: none of its text and not its canvas title is sent, and an older copy of it is not served. A page that declares Korean (`<html lang="ko">`) gets an English copy and no Korean one. A page that declares English, or no language, is translated as above: most pages carry `lang="en"` from their template, so it is not read as a wish to stay English. The item page draws a canvas's title and page in the reader's language too, and asks for the page as written while the item is switched to its original. An element whose closing tag is missing keeps the rest of the page. A finished piece is not sent again; a revision of the page sends the words it changed, and a release that cuts a page into other pieces has the new pieces sent after the next start. A page translated before sentences were sent whole keeps its node-by-node copy until then. Each piece is kept under the hash of its own text, so a revision sends only the words it changed; when every piece has its Korean or is out of tries, the page's own sha256 is marked done (`page:<sha256>`), and until then the English page is what is served. A piece that is out of tries (parked for a later round, or given up) does not hold the page back: that piece alone shows in English, and a later round that succeeds fills it in. No Korean copy of the HTML is stored, only the strings. A reader whose language is Korean gets the Korean copy at `/canvas/<n>/raw`; A reader whose language is English gets the English copy there once one is made. `?lang=original` gives the page as written, and so does `?lang=en` for a Korean reader. `GET /client/canvases/<n>?locale=ko` (or `en`) gives that language's title and page the same way, and `GET /client/items/<key>?locale=ko` gives the options' `label` and `line`, the `text` of the `work`, `answers` and `timeline` rows and the canvases' titles in Korean, each in English where none is stored. `stackshot translate --backfill` also translates the canvases that were there before. A batch whose answer is not kept (a line missing, one empty, a mark lost) is asked again one node to a call in the same round, so a page is whole after the first round. After each start the thread also queues, for Korean, every canvas with a current page, however old, and sends only the pieces with no Korean stored, under the same daily cap; until a new piece of a finished page has its Korean, that piece shows in English. The prompt names the Korean term for canvas and mockup (the Korean UI term for both is the same one).

## The cache

One file per item and language, `<state>/translations/ko/<id>.json` and `<state>/translations/en/<id>.json`, of the same shape:

```json
{"strings": {"<sha256 of the source string>": "<Korean>"}, "tries": {"<sha256>": 1}, "parked": {"<sha256>": {"rounds": 1, "retry_at": 1766000000.0}}}
```

`parked` is there only while a string is parked or given up.

Each line of a stored item string is also kept by its own English (without its list or heading marker), and so is the text after each label of an ask, in a `lines` table of the same file with the role it was translated under (title, step, goal and so on). A later call sends only the lines that have no Korean; a string whose lines all have it is stored with no call, the cap spent or not. This also covers the same line in two strings, such as a step and its line of `next`. A line translated as a string of its own replaces what other roles had kept for it, and a string with no role takes the line stored last. A string with a role takes only a line translated under that role, so it keeps the instructions of its role (a goal that a description states is still translated as a goal). A stored line is sent again when its Korean does not have the register or the form the new string asks for. An option, a string with a `{keep}` span and a canvas's text are not cut this way, and a string marked to be made again sends all its lines. A cache written before this keeps working: its one-line strings serve as lines at once, and a longer one is cut when it is next translated.

The item file is never written: no new revision, nothing in History, nothing sent to GitHub. An edited string has a new hash and is translated again. Deleting `<state>/translations/` undoes everything. The folder is part of the state folder, so a [standby copy](standby-copy.md) carries it.

## Spend

Each call's cost, worked out from the tokens Bedrock reports and the model's list price, is a line in `<state>/translate-spend.log`. A model whose price the code does not know is charged at a high rate.

The server stops calling when the day's lines (midnight to midnight, KST) add up to `daily_cap_usd`, and goes on the next day. No cap, a cap that is not a number above zero, or a log that cannot be read or written means no call. Two backfills running at once take turns, call by call, so they cannot both spend the last of the cap. An answer that was paid for and cannot be saved to the cache is asked for three times at most, until the server restarts.

## The items already there

```sh
stackshot translate --backfill --cap-usd 10
```

Translates open items, then closed ones, then the earlier versions the store's git history holds. `--cap-usd` is required and counts every backfill run so far, apart from the daily cap; without it nothing is sent. A run that stops (the cap, the service, Ctrl-C) goes on where it was when run again, because what is cached is not sent again. `[translate] enabled` must be `true`. From a checkout, run it as `uv run --extra server stackshot translate --backfill --cap-usd 10`.

## An open decision is read whole or not translated

The translator stores one string at a time, so for a while an open decision has its ask in Korean and its options not. While any string the panel shows (subject, ask, step, brief, option labels and lines, reference links' labels) that needs a translation has none stored, every read of that item in that language (page, side panel, client read, lists) gives the item as written, whole (`translate.held`). A finished step of a decision and the decided row read as the step plus `picked: <option label>`, the label taken from the item's own options, never put into Korean on its own.

After each start the thread also queues, for Korean, every open item with a reference link label that has no Korean stored, however old the item, under the same daily cap. It sends whatever else of that item is missing too.
