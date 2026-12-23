"""tests/_page_files.py: a served page with its own scripts and styles put back where it links them. Not a suite.

The server sends a page's large constant `<script>` and `<style>` blocks as links to `/static/<hash>.js|css` (stackshot/web/page_assets.py; tests/page_assets_scenario.py checks that). A suite that
reads what a page's scripts and styles say fetches those files from the test server and reads the page whole:

    inline(html, fetch)   `html` with each linked file between tags again; fetch(path) -> the file's text
    whole(client)         a TestClient whose every HTML answer is inlined, the files asked for with the host, cookies and user agent the request was sent with; returns the client
"""
import re

_JS = re.compile(r'<script( id="ssi")? src="((?:/[a-z0-9-]+)?/static/[0-9a-f]{12}\.js)"></script>')
_CSS = r'<link rel="stylesheet" href="(?:/[a-z0-9-]+)?/static/[0-9a-f]{12}\.css">'
# the links of one style block (the site's sheet, then the page's own rules, as a second file or still in the page)
_SHEETS = re.compile(rf"((?:{_CSS})+)(?:<style>(.*?)</style>)?", re.S)


def inline(html, fetch):
    def sheets(m):
        return "<style>" + "".join(fetch(path) for path in re.findall(r'href="([^"]+)"', m.group(1))) + (m.group(2) or "") + "</style>"
    html = _SHEETS.sub(sheets, html)
    return _JS.sub(lambda m: f"<script{m.group(1) or ''}>{fetch(m.group(2))}</script>", html)


def whole(client):
    send = client.request

    def request(method, url, **kw):
        r = send(method, url, **kw)
        if not r.headers.get("content-type", "").startswith("text/html"):
            return r
        headers = {k: v for k, v in r.request.headers.items() if k.lower() in ("host", "cookie", "user-agent")}      # as sent: the jar's and this call's own cookies

        def fetch(path):
            got = send("GET", path, headers=headers)
            assert got.status_code == 200, f"{path}, linked by {url}, answered {got.status_code}"
            return got.text

        text = r.text
        put = inline(text, fetch)
        if put != text:
            r._content = put.encode("utf-8")      # httpx keeps the body and the text read from it
            r.__dict__.pop("_text", None)
            if "content-length" in r.headers:
                r.headers["content-length"] = str(len(r._content))
        return r

    client.request = request
    return client
