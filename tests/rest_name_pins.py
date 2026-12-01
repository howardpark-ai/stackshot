"""tests/rest_name_pins.py: the sentences of tests/_rest_names.py on a board of one member as the code of main wrote them before they named the item's member (the table
`tests/run-suite rest_names_one_member --dump` printed on main, run on a test box, one line per case). NOTICE_PINS are the four notice sentences of service/audit_notice.py as main's
f-strings in audit_ticks.py, pane_recovery.py and runner.py read with the one member's name (main has them inline: the dump there has no such case)."""
PINS = {
    'ask taken off the move: reply (moved)': "\n(the server took the ask off Oliver's move: the item changed hands, so the question he would answer is not the one asked. The item is back with alpha-back; History says so. To put it on his move again, write the ask (and its options) in one call.)",
    'ask taken off the move: stall note (moved)': 'ask taken off Oliver\'s move by the server (the item changed hands): "Decide: Oliver: ship it? · Recommend: yes · Stakes: none · By: no date"',
    'ask taken off the move: notice to the mover (moved)': "[stackshot] the ask on a21 was taken off Oliver's move (the item changed hands). The item is back with alpha-back. If he answers it late, his answer is kept as a comment → <url>",
    'ask taken off the move: reply (word)': '\n(the server took the ask off Oliver\'s move: you said it is wrong, "I asked the wrong thing". The item is back with alpha-back; History says so. His late answer, if one comes, is kept as a comment.)',
    'ask taken off the move: stall note (word)': 'ask taken off Oliver\'s move by the server (its author said so: I asked the wrong thing): "Decide: Oliver: ship it? · Recommend: yes · Stakes: none · By: no date"',
    'ask taken off the move: notice to the mover (word)': "[stackshot] the ask on a21 was taken off Oliver's move (its author said it is wrong: I asked the wrong thing). The item is back with alpha-back. If he answers it late, his answer is kept as a comment → <url>",
    'one-mover clash: waits on a decision': "it waits on Oliver's call (needs decision)",
    'handoff notice with words': '[stackshot] a23 is handed to you by dana-main, on Oliver\'s words: "send it to the builder": home · item a23 (projects/alpha); next: alpha-back: take it. Do your part and close it or hand it back (sender=\'dana-main\'); starting work on it (a step marked done, a step status in progress) counts as taking it; a note does not. → <url>',
    'model line: a relay wait': 'model: waiting on news only Oliver relays (no ask-by date) · mover Oliver',
    'home words: a relay wait': 'news only Oliver relays',
    'item-sync answer: mover': 'Oliver',
    'wake park: an agent moves it, a decision is asked of a member': 'Oliver moves it',
    'migration label of a member': 'Oliver',
    'migration: an item a member moves': 'your-call → alive, Oliver moves it',
    'migration: a relay wait of a member': 'outside → waiting on news only Oliver relays',
    'router mark of a pass': '[for Oliver] x · y: an item is handed back',
    'router mark of a digest': "[for Oliver] [stackshot] router digest for projects/alpha:  since the last digest.\nAn archived notice is the router's ruling and owes nothing; one that could not be ruled is in the routing log with no ruling.",
    'model line: a relay an agent picks up': 'model: waiting on news only Oliver relays (no ask-by date) · mover alpha-back',
    'home words: a relay an agent picks up': 'news only Oliver relays',
    'brief: waiting on the world': 'Waiting on the world (N; news only Oliver relays, each comes to him as a question on its ask-by day):',
    'wake park: nothing names a mover': 'Oliver moves it',
}
NOTICE_PINS = {
    'notice: no reply is owed': 'No reply is owed to the audit; nothing here is for Oliver.',
    'notice: nothing is asked': 'Nothing is asked of you and no reply is owed; nothing here is for Oliver.',
    'notice: the item stays': 'The item stays with alpha-back meanwhile; nothing here is for Oliver, and no reply is owed (put the result on the item).',
    'notice: sent once': 'Sent once for this stall; nothing here is for Oliver and no reply is owed.',
}
