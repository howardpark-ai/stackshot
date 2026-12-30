## description sessions
{{BOARD_WORD}}'s Claude sessions and machines, from the live fleet state on the server box — for a session that cannot read
it itself (on another machine, in the cloud, in Cowork). Each session: its name, its link (for a pane, the URL the
fleet tool's store gives it, where one is configured; for a cloud or Cowork session, its claude.ai link; link a
session by it; empty = no link, name it plainly), its machine, and its role where a project page names it (front agent,
slack agent or background agent of <project>; the front agent is the one session the person talks to, and a project's lead is its background agent; a slack agent is a front agent that answers the Slack app's messages; a front
agent takes a turn only on {{FOR_OWNER}} on its first line). Each
machine: online or offline, its Claude Code CLI version, and on the box that runs it the {{OPERATOR}} (the session a
recycle or CLI-update cue goes to — from a cloud or Cowork session, relay the cue with message(to=<that name>)), live
or not running. Cloud and Cowork sessions are listed when they own an open board item. On a shared board only that board's
own agents (the agents its projects list, and the movers of its open items) are listed, and the {{OPERATOR}} is left out: an agent
belongs to exactly one board. The personal board lists the whole fleet. The answer's "Sessions listed" line says which. A caller who does not run the instance gets no machines and no machine on a session. The board's owner also sees the state each VM session reports (mode, activity, since, open window: none, permission, question, startup, other or unknown), with a row for every session in a fresh report; "no report" marks a VM's session or agent the newest report leaves out, and "no report since" a report over 10 minutes old. name:
optional case-insensitive filter on session names.
