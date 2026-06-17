"""Secret redaction (brief §24).

Secrets must be redacted *before* any data reaches a log, trace, report, event,
or result sink. This module provides the single redaction routine used by all of
those paths so there is one place to audit.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

REDACTED = "***REDACTED***"

# Header names whose values must always be redacted (lower-cased comparison).
DEFAULT_SENSITIVE_HEADERS: frozenset[str] = frozenset(
    {
        "authorization",
        "proxy-authorization",
        "cookie",
        "set-cookie",
        "x-api-key",
        "api-key",
        "x-auth-token",
    }
)

# Substrings that, if present in a key (header/param/json field), trigger redaction.
DEFAULT_SENSITIVE_SUBSTRINGS: tuple[str, ...] = (
    "token",
    "secret",
    "password",
    "passwd",
    "apikey",
    "api_key",
    "access_key",
    "refresh",
    "credential",
)


class Redactor:
    """Redacts secrets from headers, query params, and JSON-ish structures.

    Configurable: callers may extend the sensitive header set, the sensitive
    key-substring list, and add explicit field/param names.
    """

    def __init__(
        self,
        *,
        sensitive_headers: Iterable[str] = (),
        sensitive_substrings: Iterable[str] = (),
        sensitive_fields: Iterable[str] = (),
    ) -> None:
        self._headers = DEFAULT_SENSITIVE_HEADERS | {h.lower() for h in sensitive_headers}
        self._substrings = DEFAULT_SENSITIVE_SUBSTRINGS + tuple(
            s.lower() for s in sensitive_substrings
        )
        self._fields = {f.lower() for f in sensitive_fields}

    def _is_sensitive_key(self, key: str) -> bool:
        k = key.lower()
        if k in self._headers or k in self._fields:
            return True
        return any(sub in k for sub in self._substrings)

    def headers(self, headers: Mapping[str, str]) -> dict[str, str]:
        """Return a copy of ``headers`` with sensitive values redacted."""
        return {
            k: (REDACTED if k.lower() in self._headers or self._is_sensitive_key(k) else v)
            for k, v in headers.items()
        }

    def params(self, params: Iterable[tuple[str, str]]) -> list[tuple[str, str]]:
        """Redact sensitive query parameters."""
        return [(k, REDACTED if self._is_sensitive_key(k) else v) for k, v in params]

    def value(self, obj: object, _depth: int = 0) -> object:
        """Recursively redact sensitive keys in dict/list structures.

        Depth-bounded to avoid pathological recursion on hostile input.
        """
        if _depth > 16:
            return obj
        if isinstance(obj, Mapping):
            return {
                k: (REDACTED if self._is_sensitive_key(str(k)) else self.value(v, _depth + 1))
                for k, v in obj.items()
            }
        if isinstance(obj, (list, tuple)):
            return [self.value(v, _depth + 1) for v in obj]
        return obj

    def url(self, url: str) -> str:
        """Redact ``user:pass@`` credentials embedded in a URL's authority."""
        if "@" not in url or "://" not in url:
            return url
        scheme, rest = url.split("://", 1)
        authority, _, tail = rest.partition("/")
        if "@" in authority:
            _creds, _, host = authority.rpartition("@")
            authority = f"{REDACTED}@{host}"
        return f"{scheme}://{authority}" + (f"/{tail}" if tail else "")
