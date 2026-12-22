"""Security headers on every response.

The console page also gets a Content-Security-Policy: it may only load
scripts, styles, fonts and data from this server, and may not be framed by
other sites (clickjacking). /widget.js is unaffected: it is a script other
sites include, and a CSP on a JavaScript file has no effect.
"""

from fastapi import Request

COMMON = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "X-Frame-Options": "DENY",
}

CONSOLE_CSP = "; ".join([
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self' 'unsafe-inline'",  # React style props, widget <style>
    "img-src 'self' data:",
    "font-src 'self'",
    "connect-src 'self'",
    "frame-ancestors 'none'",
    "base-uri 'none'",
    "form-action 'self'",
])


# FastAPI's API docs load their page from a CDN, which the console's policy
# blocks. They are switched off in production (see app/main.py).
DOCS_PATHS = {"/docs", "/redoc"}


async def security_headers(request: Request, call_next):
    response = await call_next(request)
    for name, value in COMMON.items():
        response.headers.setdefault(name, value)
    path = request.url.path
    if path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")
    if (response.headers.get("content-type", "").startswith("text/html")
            and path not in DOCS_PATHS):
        response.headers.setdefault("Content-Security-Policy", CONSOLE_CSP)
    return response
