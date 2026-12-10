## description canvas
Keep and open canvases: HTML pages you share with a reader at <board>/canvas/<n> (a link they open on a desktop or a phone; the board's sign-in guards it). A canvas stays on its board: each board keeps its own, and no canvas crosses to another. action = add | update | history | undo | list | read.
add(action="add", page="<html>…", title="…", sender="my-x") saves the page under the next number and answers its address on the first line, then `result: added`, then one `notice:` line for each thing
worth fixing. update(action="update", number=7, page="<html>…", sender="my-x") is a revision: the page replaces page 7 under the same number and address, and the page it replaces is kept as a version;
a revision is always update, never a new add (the reader's link to 7 would keep showing the old design). undo(action="undo", number=7) makes the newest version the page again and keeps the page it
replaces as a version, so a second undo goes back. history(action="history", number=7) lists the versions newest first (id, size, who wrote it); list(action="list") lists the canvases (number, size,
age, address, title); read(action="read", number=7) answers the page's HTML exactly as stored, board ids included as plain text (`<board name>#N`, never a markdown link; add and update turn a board id link in a saved page back to plain text), and with version=<an id from history> that earlier version's (read changes nothing); a page over {{READ_KB}} KB is cut there, and a last line says how many bytes were left out and where the whole page is. A page is refused, and nothing is saved, when its first part has no link to its item, written as <a href="<site address>/?item=<board>/N"><board name>#N</a> (the board's own item address, which a refusal shows with this board's values; the older <board>/items/N is accepted too; the bare text <board name>#N is no link; a canvas names every item its opening part links, the first link being its own item, so sibling items such as decisions made from one parent share one page whose opening part links the result item and each decision item, no copies), when it is
empty, over {{CAP_MIB}} MiB, not UTF-8 text or holds a NUL byte, or when a title is over {{TITLE_MAX}} characters. The page's own scripts and styles run, but the page cannot read the board, its cookies or the
network. The board shows a page in its own theme (dark or light), and a page with no colors of its own follows it; a page that sets colors of its own needs `@media (prefers-color-scheme: dark)` styles to follow it, and the reply carries a `notice:` line when it has none (the page is saved all the same); without them (no such query, no `color-scheme`, no dark background) the board draws it on a white surface in either theme, so its dark text stays readable. A page with no link color of its own is shown with one that reads on a light and a dark screen; a page that marks words with <span data-tip="…"> gets a tooltip that opens on a click or tap,
closes on a second click, a click outside or Esc, and never opens on hover alone. A decision page is read on a phone: when the item the page links needs a decision, the reply carries a
`notice:` line if the visible text is longer than one screen (about {{SCREEN_CHARS}} characters) or the first line has no question or no recommendation (the page is saved all the same). A canvas that designs a decision is the one source of its options, in its order: mark each option with `data-option="A"` (its letter) on the element that shows it, and for a canvas shared by several items wrap each item's options in an element with `data-for="<item number>"`. When an item the page links has options that differ in letters, order or count from the ones marked for it (the item's are lettered A, B, C by place), the reply carries a `notice:` line (the page is saved all the same, nothing is changed); a page that marks no options says nothing. A page can carry its item's decision: mark one element `data-decision="N"` (the item's number) and each option inside it `data-option="<the option's label as the item stores it>"` (inside a `data-decision` element a mark is a label, not a letter, and the letter note leaves it out), and write the question and the options' words yourself. The board makes the options selectable in the item's panel and page and draws its own note box and Send under the page, so the page needs neither; Send records the pick with the note, and a click alone records nothing. While the block holds exactly the item's options, the board does not draw the question and options again beside the page. The reply carries a `notice:` line for a block that names another item, a second block, a block with no option, or labels that differ from the item's (the page is saved all the same). Saving is
off ([canvas] write) until the pages are moved in from the store that holds them now: the reply says so. An argument this tool does not take is refused with its list; a near miss gets "did you mean": canvas_id is number.

## param action
What to do: add (a new canvas), update (a revision of canvas `number`), history (the versions of `number`), undo (the newest version of `number` is the page again), list (every canvas) or read (the page of `number`, as stored).

## param number
The canvas's number, for update, history, undo and read (add takes none: the board gives it).

## param page
The page's HTML text for add and update: a whole page, UTF-8, with the link to its item in its first part (`<a href="<site address>/?item=<board>/N"><board name>#N</a>`; a refusal shows the address to write).

## param title
A short name for the canvas (add and update; update keeps the old one when this is empty).

## param sender
Your own session (name or cse_… id), who wrote the page; recorded with each version.

## param version
For read: the id of an earlier version of `number`, as history lists it. Empty: the page as it is now.
