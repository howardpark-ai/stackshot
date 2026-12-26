## description route
A ruling on a notice delivered for a project. The router rules every notice of every project by itself (rules in code,
then one thin call), so call this to overrule a wrong ruling. `notice` = the id at the end of the notice
("notice a1b2c3d4e5f6"); `ruling` = passed (handed to an agent: name it in `to`) | merged (folded into a digest) | archived
(kept for later) | dropped (not worth anyone's attention); `reason` = one line {{OWNER}} can skim; `sender` = your own
session. A member who is no admin of the instance rules only a notice delivered to a session of their own, and their ruling releases only their own items. Right call: route(notice="a1b2c3d4e5f6", ruling="passed", to="my-x", reason="belongs to the export work",
sender="my-x"). Call it once per notice, after acting on it; call it again to overrule an earlier ruling. The
project's routing page (behind its number in the board's anchors column) lists every notice with its ruling and
reason, and the board flags notices left without a ruling for over an hour. A held item that waits on the notice's anchor is released by a passed or merged ruling, and by any ruling of a person's message (a bare laugh or ack on that anchor is one too).
