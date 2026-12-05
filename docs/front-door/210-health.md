## Health

`GET /healthz` is open and answers JSON, one entry per backend (`ok`, the HTTP status or the error, the time in milliseconds): 200 when every backend answers its `health_url`, 503 when one does not. The status is read from the first line of the answer, which may be at most 64 KiB (a longer one reads as down), and a redirect is not followed (its status is the answer). A `health_url` may be `https`: the certificate is verified, so a backend with a self-signed certificate reads as down. Proxies of the environment are ignored (a backend is reached directly), and the request sends only `Host`, `Accept` and `Connection`: no credential and no identity header. An answer is reused for `health_cache_seconds`; a call that fails checks again at once, a list uses the answer it has.

Streaming progress and log notifications of a tool call pass through as they arrive; the identity gate is plain ASGI and holds nothing back.

