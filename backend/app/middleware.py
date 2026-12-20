"""Pure-ASGI middlewares (safe with streaming/SSE): security headers, body limit, rate limit."""
from __future__ import annotations

import json
import time
import uuid
from collections import defaultdict, deque

from .config import get_settings
from .security import client_ip_from_scope

SECURITY_HEADERS = [
    (b"x-content-type-options", b"nosniff"),
    (b"x-frame-options", b"DENY"),
    (b"referrer-policy", b"no-referrer"),
    (b"cache-control", b"no-store"),
    (b"content-security-policy", b"default-src 'none'; frame-ancestors 'none'"),
    (b"strict-transport-security", b"max-age=63072000; includeSubDomains"),
    (b"permissions-policy", b"geolocation=(), camera=(), microphone=()"),
    (b"cross-origin-resource-policy", b"same-origin"),
]


async def _send_json(send, status: int, payload: dict, extra=()):
    body = json.dumps(payload).encode()
    await send({"type": "http.response.start", "status": status, "headers": [
        (b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()), *extra]})
    await send({"type": "http.response.body", "body": body})


class SecurityHeadersMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        request_id = uuid.uuid4().hex
        scope.setdefault("state", {})["request_id"] = request_id

        async def wrapped(message):
            if message["type"] == "http.response.start":
                present = {k.lower() for k, _ in message.get("headers", [])}
                headers = list(message.get("headers", []))
                headers += [(k, v) for k, v in SECURITY_HEADERS if k not in present]
                headers.append((b"x-request-id", request_id.encode()))
                message["headers"] = headers
            await send(message)

        await self.app(scope, receive, wrapped)


class _TooLarge(Exception):
    pass


class BodyLimitMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        limit = get_settings().max_body_bytes
        declared = dict(scope["headers"]).get(b"content-length")
        if declared and declared.isdigit() and int(declared) > limit:
            return await _send_json(send, 413, {"detail": "Request too large"})
        received = 0
        started = False

        async def limited_receive():
            nonlocal received
            msg = await receive()
            if msg["type"] == "http.request":
                received += len(msg.get("body", b""))
                if received > limit:
                    raise _TooLarge()
            return msg

        async def tracking_send(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, tracking_send)
        except _TooLarge:
            if not started:
                await _send_json(send, 413, {"detail": "Request too large"})


class SlidingWindow:
    def __init__(self):
        self.hits: dict[str, deque] = defaultdict(deque)
        self.calls = 0

    def allow(self, key: str, limit: int, window: float) -> tuple[bool, int]:
        now = time.monotonic()
        dq = self.hits[key]
        while dq and now - dq[0] > window:
            dq.popleft()
        if len(dq) >= limit:
            return False, int(window - (now - dq[0])) + 1
        dq.append(now)
        self.calls += 1
        if self.calls % 2000 == 0:  # opportunistic cleanup
            for k in [k for k, v in self.hits.items() if not v or now - v[-1] > 3600]:
                self.hits.pop(k, None)
        return True, 0


class RateLimitMiddleware:
    """Per-IP limits. In-memory => per worker. Use Redis (or the gateway) when running several workers."""

    def __init__(self, app):
        self.app = app
        self.window = SlidingWindow()

    def _rules(self, path: str):
        s = get_settings()
        rules = []
        if path == "/api/v1/auth/register":
            rules.append(("register-hour", 30, 3600.0))
        if path.startswith("/api/v1/auth/"):
            rules.append(("auth", s.rate_auth_per_min, 60.0))
        elif path.startswith("/api/v1/admin/"):
            rules.append(("admin", 30, 60.0))
        elif path.endswith("/fingerprints"):
            rules.append(("fp", 600, 60.0))
        elif path.endswith("/events"):
            rules.append(("sse", 30, 60.0))
        else:
            rules.append(("default", s.rate_default_per_min, 60.0))
        return rules

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"] == "/api/v1/health":
            return await self.app(scope, receive, send)
        ip = client_ip_from_scope(scope)
        for name, limit, window in self._rules(scope["path"]):
            ok, retry = self.window.allow(f"{name}:{ip}", limit, window)
            if not ok:
                return await _send_json(send, 429, {"detail": "Too many requests"},
                                        extra=[(b"retry-after", str(retry).encode())])
        await self.app(scope, receive, send)
