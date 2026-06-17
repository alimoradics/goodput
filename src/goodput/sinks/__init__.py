"""Result sinks and persistence (brief §28)."""

from __future__ import annotations

from .base import ResultSink, SinkFailurePolicy
from .jsonl import JSONLSink
from .memory import MemorySink

__all__ = ["JSONLSink", "MemorySink", "ResultSink", "SinkFailurePolicy"]
