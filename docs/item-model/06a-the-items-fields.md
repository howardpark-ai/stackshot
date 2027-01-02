- **The item's fields** (`stackshot/model/schema.py`; `tools/item_fields.py` writes this part, so edit the schema). Every key is optional. **current** is written and read today, **legacy** is an older form that items still store and readers still take, **retired** is one a write or a one-time pass drops.

  Top level of the item's file:

  | key | type | generation | what it is |
  |---|---|---|---|
  | `id` | str | current | the number in the file's name, without the letter |
  | `subject` | str | current | the finished outcome |
  | `description` | str | current | the background, as bullets |
  | `status` | str | current | OPEN or COMPLETED |
  | `metadata` | Metadata | current | every other field |
  | `created` | float | current | when it was made |
  | `updated` | float | current | the last save that changed it |
  | `state_updated` | float | current | the last change of state |
  | `confirmed` | float | current | when it was last confirmed true |
  | `activity` | float | current | when something real last happened on the work |
  | `filed_by` | str | current | the script that filed it |
  | `written_by` | str | current | who wrote this revision |
  | `written_by_id` | str | current | that writer's permanent id |
  | `written_by_verified` | str | current | the agent the call's key proves |
  | `written_by_outside` | str | current | the outside agent the write came through |
  | `written_by_for` | str | current | the member that outside agent acts for |
  | `written_at` | float | current | when the writer stamp was written |
  | `mover_wrote_at` | float | current | when the mover last wrote |
  | `gid` | str | current | the store id, set in memory only |

  Under `metadata`:

  | key | type | generation | what it is |
  |---|---|---|---|
  | `project` | str | current | the item's project page key |
  | `project_id` | str | current | the project's permanent id, beside its page key |
  | `goal` | str | current | the end state in one sentence |
  | `brief` | str | current | what a session needs to read before it takes the item |
  | `priority` | str | current | how much it matters |
  | `due` | str | current | YYYY-MM-DD, from a real deadline |
  | `test` | bool | current | a test item: set at create only, kept out of counts |
  | `refiled` | dict | current | the record of the last move to another project |
  | `moved_from` | str \| dict | current | on a copy made by a move to another board: where it came from |
  | `moved_to` | dict | current | on the closed pointer a move left behind: where the work lives now |
  | `superseded_by` | str | current | the item that replaced this one |
  | `request` | dict | current | the request from another session or board that filed the item |
  | `caller_key` | str | current | the fingerprint of the key the item asks about |
  | `owner` | str | current | the session that keeps the item |
  | `owner_name` | str | current | that session's readable name |
  | `owner_step` | str | current | the person's own step, in the words the server made |
  | `owner_step_own` | str | current | the words of owner_step when its line stands for a line the session that asked for it dropped in the same call |
  | `mover` | str | current | who moves an alive item now; on a waiting item, who picks it up |
  | `then` | str | current | who takes it after the person's answer or step |
  | `observers` | list[str] | current | sessions told about the item that do not move it |
  | `needs` | list[str] \| str | current | the kinds in NEEDS_KINDS and the sessions that owe something; an old item stores one word |
  | `tell_him` | dict | current | a front agent's ask to the person, with his words that allow it |
  | `contact` | dict \| str | current | the outside party the item waits on |
  | `agent` | str | retired | the linked agent of an old item: read into needs and dropped |
  | `party` | str | retired | who an old wait was on: nothing reads it, see wait_event |
  | `ask` | str | current | the question the person is asked, one line |
  | `options` | list[Any] | current | the answers offered with the ask |
  | `links` | list[Any] | current | reference links that stand beside the ask |
  | `asked_at` | float \| list[float] | current | when the ask was put (epoch) |
  | `decided_at` | float | current | when he answered (epoch) |
  | `answers` | list[dict] | current | the records of his answers and comments |
  | `said` | list[dict] | current | his words a write cites, checked against the message |
  | `cap_ok` | dict | current | his words that lift a cap on the item |
  | `ask_rec` | dict | current | the recommendation of the standing ask |
  | `owner_ok` | dict | current | a member's change held until the card's OK or Reject |
  | `ask_left` | dict | current | what the last ask left when it came off |
  | `ask_withdrawn` | dict | current | a question a VM-held key took down that nobody outside the VM has acted on |
  | `draft` | str \| dict | current | a text for him to read, edit or post |
  | `draft_head` | dict | current | the heading of the draft |
  | `draft_closed` | Any | current | the record of a draft whose step closed |
  | `draft_retired` | Any | current | the record of a draft that no step serves any more |
  | `draft_answered` | Any | current | the record of a draft his answer settled |
  | `canvas` | dict | current | the decision canvas page of the ask |
  | `canvas_past` | bool | current | the question the canvas was written for is gone |
  | `canvas_past_of` | Any | current | that question, so putting it back restores the canvas |
  | `canvas_set` | Any | current | held for one save to carry the canvas just written, never stored |
  | `canvas_rev` | str | current | the last change a VM-held key made to a canvas the item shows, part of the ask's reference |
  | `consent` | dict | current | a consent the item asks for |
  | `consent_step` | str | current | the checklist line a consent made, while it is open |
  | `consent_twin` | str | current | links a consent item to its twin |
  | `consent_twin_anchor` | str | current | whether the twin added the anchor or the project had it |
  | `next` | str | current | the checklist, one step per line, each opening with who takes it |
  | `next_by` | list[Any] | current | which writer wrote each line of next |
  | `next_stale` | dict | current | a change that may have left next out of date |
  | `steps` | list[dict] | current | the record of each step: open, done or dropped |
  | `step` | str | current | the person's step as a write passed it |
  | `step_lines` | list[str] | current | the lines a long step was split into |
  | `step_proof` | dict | current | what would prove a step done |
  | `noted_step` | dict | current | the step last noted on a parked item |
  | `work` | list[dict] | current | work lines of the sessions on the item |
  | `timeline` | list[dict] | current | the item's own log of events |
  | `model_flags` | Any | retired | a stored copy of words now read from next itself |
  | `wait_kind` | str | current | time, anchor, item, relay, event or list |
  | `wait_anchor` | str | current | the anchor an anchor wait watches |
  | `wait_event` | str | current | the event or party waited for |
  | `until` | str | current | the one date a wait ends on |
  | `until_server` | str | current | the date the server set when the write gave none |
  | `after` | list[str] | current | items that must close first |
  | `waits` | list[dict] | current | the lines of a list wait |
  | `wait_mode` | str | current | all or any, of a list wait |
  | `wait_basis` | dict | current | why the date is what it is |
  | `wait_reason` | dict | current | a wait given only in words |
  | `wait_failed` | dict | current | a check or wait that failed, until it is waited on again |
  | `check` | str | current | the check that closes the item when it passes |
  | `delivered` | dict | current | the close held until a delivered check passes |
  | `watch` | dict | current | the watchers' record of the wait |
  | `watch_reason` | str | current | why a watched item may stay as it is |
  | `woke` | dict | current | what ended the last wait |
  | `wake` | str | legacy | the older date of a time wait and backstop of others: read after until |
  | `ask_by` | str | legacy | the older day a relay wait turns into a question: read after until |
  | `hold` | bool | legacy | the older parked flag: stays stored only with no date |
  | `hold_set` | dict | legacy | who set the hold and when |
  | `idle` | dict | retired | an idle mark: writes drop it |
  | `waiting` | dict | retired | an earlier record of a wait: writes drop it |
  | `chases` | Any | retired | an earlier count of chases: writes drop it |
  | `phase` | str | current | alive or waiting, stamped on every save of an open item |
  | `waits_on` | str | current | the kind of wait the board shows, stamped beside phase |
  | `state` | str | legacy | an old stored state word; a step stores your-step and supplies stores blocked |
  | `chase` | str | retired | the old day to chase: nothing reads it, see ask_by |
  | `end` | str | retired | the old end day of a verifying item: no date of a wait |
  | `proof` | str | retired | what an old verifying item waited to see: see wait_basis |
  | `supplies` | str | current | what the person has to hand over |
  | `expected_by` | str | retired | an old expected time: nothing decides by it |
  | `expected_reason` | str | retired | the words beside expected_by |
  | `anchors` | list[Any] | retired | anchors kept on the item before they moved to the project |
  | `rank` | Any | retired | the old per-builder work order: a pass removes it |
  | `outcome` | str | current | how it closed |
  | `reason` | str | current | why it closed so |
  | `outcome_text` | str | current | the end state in words |
  | `outcome_server` | list[str] | current | which of outcome, reason and outcome_text the server filled |
  | `closed_by_ok_at` | str \| float | current | a job alert: the success that settles it |
  | `last_activity` | dict | current | the newest real activity and its kind |
  | `last_progress` | dict | current | the newest real progress |
  | `last_pr_event` | dict | current | the newest event on a tied pull request |
  | `merged_seen` | list[str] | current | tied pull requests seen merged |
  | `merged_at` | dict | current | when each of them merged |
  | `live_seen` | list[str] | current | tied pull requests seen live |
  | `live_at` | dict | current | when each live line was written |
  | `released_told` | list[str] | current | what the mover was told is live or merged |
  | `queue_seen` | dict | current | the newest merge queue line written per pull request |
  | `settled_prs` | list[str] | current | pull requests whose event ticked a step or closed the item |
  | `repark` | int \| dict | current | re-parks in a row with nothing else changed |
  | `clock_struct` | list[str] | current | the last shapes of the wait, to see a flip back |
  | `clock_struct_n` | int | current | clock pushes let through on a new shape alone |
  | `undelivered` | list[dict] | current | notices that reached nobody |
  | `recycle` | bool | current | a session recycle is asked for |
  | `recycle_at` | float | current | when it was asked |
  | `handoff` | dict | current | a handoff to another session |
  | `handoff_history` | list[dict] | current | earlier handoffs |
  | `handover` | dict | current | a handover of steps |
  | `hand_idle` | dict | current | the audit's record of work handed to an idle session |
  | `balance` | dict | current | the audit's record of balancing work between sessions |
  | `busy_tell` | dict | current | the audit's record of telling a busy session |
  | `stale_wake` | dict | current | the audit's record of a stale wake |
  | `hourly_audit` | dict | current | the hourly audit's log on the item |
  | `folded_tell` | dict | current | findings folded into one notice |
  | `front_quiet` | dict | current | the log of front-agent quiet times |
  | `stall` | dict | current | the stall ladder's log |
  | `health` | dict | current | what the board health check remembers about the item |
  | `stuck_since` | str \| float | current | since when the item has been stuck |
  | `stuck_moved` | Any | current | when the audit moved a stuck item on |
  | `stuck_landed` | Any | current | when that move landed |
  | `fix_declined` | Any | current | a server fix a later write undid |
  | `server_fixed` | Any | current | what the server fixed in a write |
  | `after_sha256` | str | current | a project restore: the hash of the record it wrote |
  | `terminal_prompt` | str | current | marks the row made for a terminal prompt |
  | `job_alert` | str | current | a failing job: its mark |
  | `job_alert_unit` | str | current | the job's unit |
  | `job_alert_host` | str | current | the job's host |
  | `job_alert_count` | int | current | failures counted |
  | `job_alert_runs` | list[str] | current | when the failures were |
  | `job_alert_note` | str | current | a note shown with the alert |
  | `job_alert_recovered` | bool | current | the job succeeded since |
  | `job_alert_fallback` | bool | current | filed with the fallback keeper |
  | `job_gap` | str | current | a job that should run and does not: its mark |
  | `job_gap_held` | bool | current | the fix step is held back |
  | `job_gap_fallback` | bool | current | filed with the fallback keeper |
  | `item_open` | str | current | an item a script opens once per mark |
  | `item_open_fallback` | bool | current | filed with the fallback keeper |
  | `item_sync` | str | current | an item a script keeps in step with its source: its mark |
  | `item_sync_step` | str | current | the open step the route added |
  | `item_sync_lead` | str | current | the step written on an item filed for the lead |
  | `item_sync_sent` | str | current | the step the route last sent |
  | `item_sync_answered` | bool | current | he answered the route's step |
