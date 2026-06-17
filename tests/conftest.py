"""Shared pytest fixtures and configuration.

We restrict anyio's parametrization to the asyncio backend by default to keep the
suite fast; a subset of tests also run on Trio to exercise backend portability.
"""

from __future__ import annotations

import pytest


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"
