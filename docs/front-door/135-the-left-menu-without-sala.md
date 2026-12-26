## The left menu of a member without sala

The sala app's left menu and screens are the instance owner's alone. A signed-in member of any board who is no owner (`members.is_instance_admin_email`) gets stackshot's own left menu on every whole page: the button that opens it is in the header, and from 1100 px it is docked at the left. A row stackshot has a page for goes there; a row that is one of sala's screens opens `/not-set-up/<row>`, which says it is not set up yet. No row links, proxies or passes on a sala screen or the shell. The owner's pages, a frame's load, a fragment and a refusal are as before. The menu does not depend on `[sessions_proxy]`.

On a page that names no board (`/`, `/closed`, a not-set-up page), Search, Open items, Projects and Canvas open the member's own personal board (kind `personal`, that member alone in the members file), or the one board of a member who is on one. A member on several boards with none of their own goes to `/`. The board's server answers those pages only under its address (`[web] path_prefix`, or a stored name).

The rows are sala's, pinned in `shared/sala-menu.json`. When sala's menu changes, run `python3 tools/sync_sala_menu.py [--sala ~/salamander]` (dry run), then with `--apply`, and give a new row its `menu.<row id>` text in the catalog. The admin-only rows are not taken.

