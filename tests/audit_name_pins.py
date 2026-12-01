"""tests/audit_name_pins.py: the audit and watch sentences of a board of one member as the code wrote them before they named the item's member (the table
`tests/run-suite audit_names_one_member --dump` printed from the commit before the change). The times are shown as <hh:mm>."""
PINS = {
    'watch label of a member': 'Oliver',
    'watch answer: arrived': 'Oliver says it happened',
    'watch answer: words': 'Oliver answered in words: "not yet, ask later"',
    'watch answer: drop': "dropped on Oliver's answer on the board: no longer waited for",
    'check words: met, waits for the decision': " (the server closes the item when it passes; met, and waiting for Oliver's decision before it closes the item)",
    'check wait: met, waits for the decision': "done check met: the file exists; the item needs Oliver's decision, so it stays open and the server closes it once the decision is cleared",
    'released skip: waits on a decision': 'its needs name a decision: it waits on Oliver',
    'wake park: a member moves it': 'Oliver moves it',
    'wait end fix: a member moves it': 'Oliver moves it',
    'handoff line, open': 'handoff: handed to Oliver, not yet taken (since <hh:mm>)',
    'handoff line, closed': 'handoff: handed to Oliver at <hh:mm>, not taken, live <hh:mm>',
}
