## The refusals

Each is a tool error whose text a client shows as it is; a refused tool list is a protocol error (invalid request) with the same text:

| When | Text |
| --- | --- |
| on several boards, no `board`, and the call's item id or `to` does not decide it (also: a board did not answer, or the item id and the recipient are on different boards; the text then says so) | `board required: you are on 2 boards (a, b); pass board="a" or "b" on this call.` |
| a create, or an update that changes the `project`, for a project that lives on another board (that board holds its own, not retired record of it, and this board holds none live; a sub-page counts as its project) | ``Refused: project projects/x is on board b: pass board="b" if that is your own board (an agent writes only on its own board); for another board's work send a `message` (board="b", to="projects/x")`` (a board whose record cannot be read holds nothing: the call goes through) |
| a tool other than `get` and `get_file` whose item id names one of the caller's boards while `board` names another | `item "<id>" is on board "b", not "a": pass board="b" or leave board out.` |
| a board tool that the board the call lands on does not offer, while another of the caller's boards does | `board 'a' does not offer the tool 'invite', so the call was not made. Of your boards, it is offered by: b. To use it there, pass board="b".` |
| a board that is not the caller's, or does not exist | `board '<x>' is not one of your boards. You are on: a.` (for a brain tool: the boards of the caller's brains; a board the caller is on gets the next line instead) |
| a brain tool naming a board the caller is on that has no brain for them | `board 'b' has no brain here for you. For its brain, use that brain's own connector, if you have one. Brain tools here answer for: a.` |
| a member of no board | `you are not a member of any board.`, followed, where the identity is an address, by `The address that signed in: <address>.` |
| a sign-in a registration refuses ([Inviting a person](#inviting-a-person)) | `you are not a member of any board. <address> signed in and is not let in. <reason>` |
| every backend of the caller is a board that does not list the caller (its members and the front door's differ), on a list or a call | `Refused: <identity> is not allowed on this board` |
| a board down, on a call | `board '<b>' did not answer (unreachable). Other boards you are on are unaffected.` |
| every board of the caller down, on a list | `none of your boards answered (b). Check /healthz.` |
| a brain tool not in the credential's list | `tool '<name>' is not offered to this connection (its credential is limited to what the tool list shows; admin-scoped tools are not part of it).` |
| a write under `team-skills/` by a member who is not the owner or an editor | `you may not change "team-skills/x": the shared skills are changed by the board's owner and its editors. Put your proposal at skill-proposals/x/<short name> (any member may write there); the board's owner reads it and applies it.` |

