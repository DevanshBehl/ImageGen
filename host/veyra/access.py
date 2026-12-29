"""Decides whether a request may reach the app at all, before pairing is checked.

A proxy on this Mac also connects from 127.0.0.1, so the address proves nothing. Requests are
told apart by their Host and by the headers that proxies add.
"""
from collections.abc import Callable

from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.websockets import WebSocketClose

LOCAL_HOSTS = {"127.0.0.1", "localhost"}
PROXY_HEADERS = ("forwarded", "x-forwarded-for", "x-forwarded-host", "cf-connecting-ip", "cf-ray",
                 "tailscale-user-login")


def is_remote(headers: Headers) -> bool:
    return hostname(headers) not in LOCAL_HOSTS or any(h in headers for h in PROXY_HEADERS)


def hostname(headers: Headers) -> str:
    return headers.get("host", "").rsplit(":", 1)[0].lower()


class AccessBoundary:
    """ASGI middleware. remote_host returns the accepted outside name, or None when off."""

    def __init__(self, app, remote_host: Callable[[], str | None]):
        self.app = app
        self.remote_host = remote_host

    async def __call__(self, scope, receive, send):
        if scope["type"] in ("http", "websocket"):
            headers = Headers(scope=scope)
            if is_remote(headers):
                allowed = self.remote_host()
                if allowed is None or hostname(headers) != allowed:
                    refusal = (WebSocketClose(4403) if scope["type"] == "websocket"
                               else JSONResponse({"detail": "Not available"}, 403))
                    return await refusal(scope, receive, send)
        await self.app(scope, receive, send)
