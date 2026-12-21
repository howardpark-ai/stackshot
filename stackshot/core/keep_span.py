"""keep_span.py: a span of item text the author keeps as written, `{keep}text{/keep}` (the text may run over several lines). The Korean copy leaves it untouched (service/translate.py cuts it out before the call
and puts it back after), and every page draws it without the markers (`unkeep`). Standard library only: the page renderer imports it."""
import re

KEEP = re.compile(r"\{keep\}(.*?)\{/keep\}", re.S)


def unkeep(text: str) -> str:
    """`text` with each `{keep}...{/keep}` span reduced to what is inside it: how a page draws it."""
    return KEEP.sub(lambda m: m.group(1), text) if "{keep}" in text else text
