"""health: the board health check. A no-token pass over every board, every 30 minutes, that starts a short model session only for an item whose mover has made no progress or whose wake, hand-off or message went unanswered
(docs/stall-and-ladder/24-the-board-health-session.md). The package reads a board through its own seams (health/seams.py) so the other passes can change without it noticing."""
