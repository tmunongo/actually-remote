"""Request session, headers, CSRF and proxy trust; no personal data in logs."""

import ipaddress
import logging
import re
import secrets
import time
from urllib.parse import urlsplit

from fastapi import HTTPException, Request
from itsdangerous import BadSignature
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import PlainTextResponse

COOKIE = "__Host-remotefit"
COOKIE_AGE = 30 * 86400
CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "font-src 'self'; connect-src 'self'; frame-ancestors 'none'; "
    "base-uri 'none'; form-action 'self'"
)
HEADERS = {
    "Content-Security-Policy": CSP,
    "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "X-Robots-Tag": "noindex",
}


def origin(value: str) -> tuple[str, str | None, int | None]:
    parsed = urlsplit(value)
    return parsed.scheme, parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80)


def client_ip(request: Request) -> str:
    peer = request.client.host if request.client else "unknown"
    trusted = request.app.state.settings.trusted_proxy_ips
    if peer not in trusted:
        return peer
    chain = request.headers.get("x-forwarded-for", "").split(",")
    try:
        addresses = [str(ipaddress.ip_address(v.strip())) for v in chain]
    except ValueError:
        return peer
    for address in reversed(addresses):
        if address not in trusted:
            return address
    return addresses[0] if addresses else peer


def csrf_value(request: Request) -> str:
    auth = request.state.auth
    if auth:
        return auth.csrf_token
    return request.app.state.csrf_signer.dumps(secrets.token_urlsafe(32))


async def check_csrf(request: Request) -> None:
    if request.method in {"GET", "HEAD", "OPTIONS"}:
        return
    reference = request.headers.get("origin") or request.headers.get("referer")
    try:
        same_origin = reference and origin(reference) == origin(request.app.state.settings.base_url)
    except ValueError:
        same_origin = False
    if not same_origin:
        raise HTTPException(403, "Request origin is missing or does not match")
    form = await request.form(max_files=0, max_fields=128, max_part_size=65536)
    supplied = request.headers.get("x-csrf-token") or str(form.get("csrf_token", ""))
    if not supplied.isascii() or len(supplied) > 512:
        raise HTTPException(403, "Invalid CSRF token")
    if request.state.auth:
        valid = secrets.compare_digest(supplied, request.state.auth.csrf_token)
    else:
        try:
            valid = bool(request.app.state.csrf_signer.loads(supplied, max_age=3600))
        except BadSignature:
            valid = False
    if not valid:
        raise HTTPException(403, "Invalid CSRF token")


class SecurityMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        request_id = secrets.token_hex(8)
        started = time.perf_counter()
        try:
            response = await self.handle_request(request, call_next)
        except Exception as exc:
            logging.getLogger("remotefit.web").error(
                "request_failed", extra={"error_type": type(exc).__name__, "request_id": request_id}
            )
            response = PlainTextResponse("Something went wrong. Please try again.", status_code=500)
        for name, value in HEADERS.items():
            response.headers[name] = value
        response.headers["Cache-Control"] = "private, no-store"
        response.headers["X-Request-ID"] = request_id
        if (
            request.app.state.settings.public_job_indexing
            and request.method == "GET"
            and response.status_code == 200
            and re.fullmatch(r"/jobs/[1-9][0-9]*", request.url.path)
            and not request.url.query
            and not request.state.auth
            and not request.cookies.get("country")
        ):
            response.headers["X-Robots-Tag"] = "index, follow"
        route = request.scope.get("route")
        logging.getLogger("remotefit.web").info(
            "request_completed",
            extra={
                "request_id": request_id,
                "route": getattr(route, "path", "unmatched"),
                "method": request.method,
                "status": response.status_code,
                "elapsed_ms": round((time.perf_counter() - started) * 1000, 2),
            },
        )
        if request.url.path.startswith("/signin"):
            response.headers["Referrer-Policy"] = "strict-origin"
        return response

    async def handle_request(self, request, call_next):
        request.state.auth = None
        raw = request.cookies.get(COOKIE)
        if raw:
            request.state.auth = request.app.state.auth_store.resolve(raw)
        if request.app.state.settings.dev_autologin and request.state.auth is None:
            raw, request.state.auth = request.app.state.auth_store.dev_login(
                request.app.state.settings.dev_autologin
            )
        response = None
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            size = 0
            chunks = []
            async for chunk in request.stream():
                size += len(chunk)
                if size > 65536:
                    response = PlainTextResponse("Request body too large", status_code=413)
                    break
                chunks.append(chunk)
            if response is None:
                request._body = b"".join(chunks)
        if response is None:
            response = await call_next(request)
        if getattr(request.state, "clear_session", False):
            response.delete_cookie(COOKIE, path="/", secure=True, httponly=True, samesite="lax")
        else:
            cookie = getattr(request.state, "new_session", None) or (
                raw if request.state.auth else None
            )
            if cookie:
                response.set_cookie(
                    COOKIE,
                    cookie,
                    max_age=COOKIE_AGE,
                    secure=True,
                    httponly=True,
                    samesite="lax",
                    path="/",
                )
        return response


class HealthTrustedHostMiddleware(TrustedHostMiddleware):
    async def __call__(self, scope, receive, send):
        # Health contains only readiness status. Container probes use an internal
        # Host value; every actual app route still enforces the public hostname.
        if scope.get("type") == "http" and scope.get("path") == "/healthz":
            return await self.app(scope, receive, send)
        return await super().__call__(scope, receive, send)
