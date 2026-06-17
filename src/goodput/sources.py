"""Lazy, memory-bounded request sources (brief §15).

A :class:`RequestSource` is any async iterator of :class:`LogicalRequest`.
Crucially, sources are **lazy**: the engine pulls from them with backpressure and
never materializes the whole workload. Do not create a task per planned request
(brief §15) — the engine's worker pool does the bounding.

Helpers build common sources without the user writing async iterators by hand.
"""

from __future__ import annotations

import itertools
from collections.abc import AsyncIterator, Callable, Iterable

from .models import LogicalRequest, Request

RequestSource = AsyncIterator[LogicalRequest]


def _wrap(item: Request | LogicalRequest) -> LogicalRequest:
    if isinstance(item, LogicalRequest):
        return item
    return LogicalRequest(request=item)


async def from_iterable(
    items: Iterable[Request | LogicalRequest],
) -> RequestSource:
    """Source from any (possibly large) sync iterable; consumed lazily."""
    for item in items:
        yield _wrap(item)


async def repeat(
    request: Request,
    *,
    times: int | None = None,
    until: Callable[[], bool] | None = None,
) -> RequestSource:
    """Repeat one request ``times`` times, or until ``until()`` returns True.

    With neither bound this is an *infinite* source — safe because the engine
    enforces run ceilings (max_logical_requests / max_runtime). At least one
    bound is recommended.
    """
    counter = itertools.count() if times is None else range(times)
    for _ in counter:
        if until is not None and until():
            return
        yield LogicalRequest(request=request)


async def from_async_iterable(
    aiter: AsyncIterator[Request | LogicalRequest],
) -> RequestSource:
    """Adapt an existing async iterator (e.g. a DB stream) into a source."""
    async for item in aiter:
        yield _wrap(item)


async def from_factory(
    factory: Callable[[int], Request | LogicalRequest | None],
    *,
    limit: int | None = None,
) -> RequestSource:
    """Generate requests from ``factory(index)`` until it returns None or ``limit``."""
    index = 0
    while limit is None or index < limit:
        item = factory(index)
        if item is None:
            return
        yield _wrap(item)
        index += 1


async def parameter_matrix(
    template: Request,
    *,
    params: dict[str, list[str]],
) -> RequestSource:
    """Cartesian product of parameter values, applied as query params (brief §15)."""
    keys = list(params)
    for combo in itertools.product(*(params[k] for k in keys)):
        extra = tuple(zip(keys, combo, strict=True))
        yield LogicalRequest(
            request=Request(
                method=template.method,
                url=template.url,
                params=tuple(template.params) + extra,
                headers=template.headers,
                json=template.json,
                content=template.content,
                timeout=template.timeout,
                idempotent=template.idempotent,
            )
        )


async def from_jsonl(
    path: str,
    *,
    method: str = "GET",
    url_field: str = "url",
) -> RequestSource:
    """Stream requests from a JSON Lines file (brief §15), one object per line.

    Each line may specify ``method``, ``url``, ``headers``, ``json``/``body``.
    Read lazily so arbitrarily large files stay memory-bounded.
    """
    import json as _json

    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            obj = _json.loads(line)
            yield LogicalRequest(
                request=Request(
                    method=obj.get("method", method),
                    url=obj[url_field],
                    headers=obj.get("headers", {}),
                    json=obj.get("json") or obj.get("body"),
                )
            )
