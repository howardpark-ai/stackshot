# The composer's pinned copy of sala

The reply box (the paperclip, the chips of what is attached, the uploads) is sala's attachment module. Sala is the source. Stackshot keeps a pinned copy, never a link:

- `shared/attach.js` and `shared/attach.css`, copied from sala's `web/src/sala_web/static/`;
- the record `shared/sala-composer.lock.json`: for each copied file its path in sala, sala's commit, the sha256 of sala's text and the sha256 of the copy.

The copy may differ from sala only in the blocks the record names under `own`: the pin note at the top of each file, and one reworded comment in `attach.js`. Each block is stored with the text on both sides, so the check can take it out again and get back sala's exact text.

The box's layout (`stackshot/web/ui/static/answer-box.css`, which `stackshot/web/ui/render_css.py` `_ABOX_CSS` loads) and the page's glue and colors (`stackshot/web/ui/static/attach-glue.js`, `stackshot/web/ui/attach.py`) are stackshot's own code, written for its own markup to look like sala's composer. They are not a copy, so they are not pinned; the record lists them under `stackshot_own` so that nothing is skipped by silence.

## Updating the copy

Where both checkouts exist:

    python3 tools/sync_sala_composer.py [--sala ~/salamander]            # dry run: per file, does the copy match sala's working tree?
    python3 tools/sync_sala_composer.py [--sala ~/salamander] --apply    # rewrite the copy and the record from sala's working tree

`--apply` refuses a sala tree with a changed tracked file, or a HEAD that is not on sala's main line (`--allow-dirty` overrides). Then run the composer suites (`composer_text`, `answer`, `item_page`, `home`, `sala_composer`) and commit the copy and the record together. If sala changed the text around an `own` block, the tool says so and the block in the record is edited by hand.

## What CI checks

`tests/sala_composer_scenario.py` recomputes each pinned file's hash and fails, naming the file and both hashes, when it differs from the record; when a pinned file is missing; and when the copy minus its own blocks is not the sala text the record hashed (so re-recording a hand edit does not pass). It also checks itself on edited temp copies and checks the sync tool against a made-up sala.

CI never fetches sala. It needs no network and no sala checkout, so it does not depend on sala being public, and it cannot fail because sala moved. It answers one question: was the copy edited without going through the sync tool. Whether stackshot is behind sala is answered by the dry run, where both checkouts exist.
