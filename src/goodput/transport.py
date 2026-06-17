"""HTTP transport over httpx, one persistent client per route (brief §22).

Design rules enforced here:

* **Never create a client/pool per request.** One :class:`httpx.AsyncClient` is
  built per route and reused for the whole run.
* **No connection-count == concurrency confusion.** Connection pooling is the
  client's concern; request concurrency is the scheduler's (brief §22).
* Transport-level errors are mapped to :class:`~goodput.models.ErrorClass` so the
  classifier and health tracker can attribute failures correctly.
* Source-IP binding and proxies are configured per route.

The :class:`Transport` protocol allows third-party adapters (brief §22) and the
in-memory simulation transport (``sim.py``) without touching the scheduler.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

import httpx

from .classify import ResponseView
from .models import ErrorClass, Request
from .routing.route import Route, RouteKind


@dataclass
class AttemptOutcome:
    """Raw result of one transport call, pre-classification."""

    view: ResponseView
    bytes_received: int


class Transport(Protocol):
    """A pluggable transport keyed by route (brief §22)."""

    async def execute(self, route: Route, request: Request, *, timeout: float) -> AttemptOutcome: ...

    async def aclose(self) -> None: ...


def _map_httpx_error(exc: Exception) -> tuple[ErrorClass, str]:
    """Map an httpx exception to a goodput error class for attribution."""
    if isinstance(exc, httpx.ConnectTimeout):
        return ErrorClass.TIMEOUT, "connect timeout"
    if isinstance(exc, (httpx.ReadTimeout, httpx.WriteTimeout, httpx.PoolTimeout)):
        return ErrorClass.TIMEOUT, type(exc).__name__
    if isinstance(exc, httpx.ConnectError):
        msg = str(exc).lower()
        if "name or service" in msg or "nodename" in msg or "getaddrinfo" in msg:
            return ErrorClass.DNS, "dns resolution failed"
        return ErrorClass.CONNECT, "connection failed"
    if isinstance(exc, httpx.ProxyError):
        return ErrorClass.PROXY, "proxy error"
    if isinstance(exc, httpx.ReadError):
        return ErrorClass.READ, "read error"
    if isinstance(exc, httpx.WriteError):
        return ErrorClass.WRITE, "write error"
    if isinstance(exc, httpx.TimeoutException):
        return ErrorClass.TIMEOUT, "timeout"
    if "ssl" in type(exc).__name__.lower() or "tls" in str(exc).lower():
        return ErrorClass.TLS, "tls error"
    return ErrorClass.UNKNOWN, type(exc).__name__


class HttpxTransport:
    """Production transport: one persistent ``AsyncClient`` per route."""

    def __init__(
        self,
        *,
        verify_tls: bool = True,
        http2: bool = False,
        max_redirects: int = 10,
        max_response_bytes: int = 10 * 1024 * 1024,
        body_preview_bytes: int = 512,
    ) -> None:
        self._verify = verify_tls
        self._http2 = http2
        self._max_redirects = max_redirects
        self._max_bytes = max_response_bytes
        self._preview = body_preview_bytes
        self._clients: dict[str, httpx.AsyncClient] = {}

    def _client_for(self, route: Route) -> httpx.AsyncClient:
        client = self._clients.get(route.id)
        if client is not None:
            return client

        kwargs: dict[str, object] = {
            "verify": self._verify,
            "http2": self._http2,
            "max_redirects": self._max_redirects,
            "follow_redirects": True,
            "timeout": httpx.Timeout(30.0),
        }
        # Proxy configuration.
        if route.proxy_url:
            kwargs["proxy"] = route.proxy_url
        # Source-IP binding (brief §12). httpx passes this to httpcore as the
        # local address of the socket.
        if route.local_address and route.kind in (
            RouteKind.DIRECT_BOUND_IPV4,
            RouteKind.DIRECT_BOUND_IPV6,
            RouteKind.DIRECT,
        ):
            transport = httpx.AsyncHTTPTransport(
                local_address=route.local_address,
                verify=self._verify,
                http2=self._http2,
            )
            kwargs["transport"] = transport

        client = httpx.AsyncClient(**kwargs)  # type: ignore[arg-type]
        self._clients[route.id] = client
        return client

    async def execute(self, route: Route, request: Request, *, timeout: float) -> AttemptOutcome:
        client = self._client_for(route)
        try:
            resp = await client.request(
                request.method,
                request.url,
                params=list(request.params) or None,
                headers=dict(request.headers) or None,
                json=request.json,
                content=request.content,
                data=request.data,
                timeout=timeout,
            )
        except Exception as exc:
            error_class, message = _map_httpx_error(exc)
            view = ResponseView(
                status_code=None,
                headers={},
                elapsed=0.0,
                error_class=error_class,
                error_message=message,
            )
            return AttemptOutcome(view=view, bytes_received=0)

        # Bounded body read (brief §22, §35: bounded response sizes).
        body = resp.content[: self._max_bytes]
        view = ResponseView(
            status_code=resp.status_code,
            headers=dict(resp.headers),
            elapsed=resp.elapsed.total_seconds() if resp.elapsed else 0.0,
            body_preview=body[: self._preview],
        )
        return AttemptOutcome(view=view, bytes_received=len(body))

    async def aclose(self) -> None:
        for client in self._clients.values():
            await client.aclose()
        self._clients.clear()
