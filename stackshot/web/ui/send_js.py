"""send_js.py: the one script that tags every send from a page with the surface it came from, and reports a send that failed with no reply from the answer route (web/send_log.py).

It wraps `fetch`, so it covers whatever script sends (the home rows' and item page's, the panel's, the answer frame's) with no line in any of them: a POST to `.../items/<key>/answer`
gets the headers X-Send-Surface, X-Send-App and X-Send-Attempt. The surface is read off where the submitted form stands in the page, so a form moved or reused elsewhere is named for where it is
(in the answer frame, `?surface=<name>` of the frame's address names it instead).

A reply with X-Send-Logged was logged by the server. Anything else the page would call a failure is POSTed to `.../items/<key>/send-report`: no network, no reply in a minute, an error status or a page
in place of the reply, a press that sent nothing, an error thrown while sending. A report that cannot be delivered is kept in this browser (10 at most), tried again when a page loads or the network
returns, and dropped after 5 tries. It waits for nothing and changes nothing the page's own script gets.

A press that sends nothing by design is also said on the form's message line (`.aerr`) and reported with its reason: a greyed Send (tapped, or Ctrl+Enter, `window.ssSend.off`), a second press within 8 s (`ssSend.say`),
and a row whose send token could not be read (`ssSend.report`). A greyed Send takes no press of its own (ui/render_css.py lets it fall through), so the tap is read off the form by where it landed.

The script is the file ui/static/send.js; this module wraps it in the tags a page carries."""
from stackshot.web.ui import asset

# `left()`, for a script that sends: true once a shell has dropped the fragment the script ran in (ui/fragment.py), so a reply that arrives then changes nothing on the page shown next.
# A full page (opened directly, or framed) has no fragment and is never left.
LEFT_JS = "var PG=document.querySelector('[data-ss-fragment]');function left(){return !!PG&&!PG.isConnected}"

SEND_JS = "<script>" + asset("send.js").removesuffix("\n") + "</script>"
