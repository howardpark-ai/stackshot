## Scrubbing a checklist line

`tools/scrub_step.py` replaces the text of a dropped or done checklist line on one item, for a value (a password, a token) that was typed into a `next` line by mistake and stays readable after the line was dropped: `update` refuses to reword, mark or drop a line that is already dropped. It is an operator tool run on the host that holds the board's data, not an MCP tool. The board is named as for `tools/move_item.py` (`--board`: the path of its `stackshot.toml`, a folder of `[board_create] boards_dir`, or the first board's own name).

```
python3 tools/scrub_step.py --board a --item 12 --line 3                                  # a dry run (the default): per line its number, state, length before and after; writes nothing
python3 tools/scrub_step.py --board a --item 12 --line 3 --line 5 --apply                 # the whole text of lines 3 and 5 becomes [removed]
python3 tools/scrub_step.py --board a --item 12 --line 3 --match "<literal text>" --apply  # only that text, wherever it occurs in the line, is replaced
```

`--line K` is the position in the checklist as `get` lists it (1-based, repeatable); `--replace` sets the new text (default `[removed]`); `--match` is a literal substring, not a pattern. An open line is refused (it is edited through `update`), and one refused line stops the run with nothing written. Only the line's text changes: who marked it, its state, its time and its place stay, and the item's `updated` time is not moved. The item gets one History line, `step scrubbed: line 3 (by <operating-system user>)`, which never holds the old text. The tool prints and logs counts only (the dry run says the line number, state, the length before and after and, for `--match`, the number of matches), and backs nothing up.

`--apply` holds the item lock (`<state>/item.lock`) while it writes; when another process holds it for more than a few seconds nothing is written and the run says to run the same command again. It then reads the item back and prints `read-back: OK` or the number of differences. With `--match` it also counts the literal over the whole item and its stored file and fails (exit 1) when it is still there, naming the field path and never the text. A second run says "nothing to do". Exit 0 when everything was scrubbed, was nothing to do, or was a dry run; 1 when a line was refused or the read-back failed; 2 for a board, an item or an argument that cannot be used, or an item lock that could not be taken. The store's own git history may still hold earlier versions of the item's file; the tool does not rewrite it and says so after a write.

