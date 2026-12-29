"""The text renderer's drawing of item text, with English link labels: linkify for one line, md_block and md_inline for markdown, and nested_html, the list md_block falls back to
(ui/text_shared.py: LinkedText). web/render.py imports these names back. Stdlib only at import time (markdown-it-py is imported on first use):
publish.py imports this through render.py on the system python."""
from stackshot.web.board_text import english

nested_html, linkify, md_block, md_inline, _md = english.nested_html, english.linkify, english.md_block, english.md_inline, english.md
