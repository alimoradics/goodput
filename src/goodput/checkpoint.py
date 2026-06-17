"""Checkpointing and resume (brief §29).

A checkpoint records which logical-request IDs have reached a terminal state so a
resumed run can skip them. We deliberately make a narrow, honest guarantee
(brief §29): resume avoids *re-executing terminal requests we recorded*; it does
**not** provide network-side exactly-once semantics — that requires server-side
idempotency or equivalent application guarantees.

The default store is a JSONL append log (crash-safe-ish: each terminal ID is one
line, flushed periodically). A config hash + schema version guard against
resuming with an incompatible configuration.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import TextIO

SCHEMA_VERSION = 1


class CheckpointStore:
    """Append-only checkpoint of completed logical-request IDs."""

    def __init__(self, path: str | Path, *, config_hash: str = "", flush_every: int = 50) -> None:
        self.path = Path(path)
        self._config_hash = config_hash
        self._flush_every = flush_every
        self._fh: TextIO | None = None
        self._since_flush = 0
        self._completed: set[str] = set()

    def load(self) -> set[str]:
        """Load previously-completed IDs (validating schema + config hash)."""
        if not self.path.exists():
            return set()
        with open(self.path, encoding="utf-8") as fh:
            first = fh.readline().strip()
            if first:
                header = json.loads(first)
                if header.get("schema") != SCHEMA_VERSION:
                    raise ValueError(
                        f"checkpoint schema {header.get('schema')} != {SCHEMA_VERSION}"
                    )
                if self._config_hash and header.get("config_hash") != self._config_hash:
                    raise ValueError(
                        "checkpoint config_hash mismatch: refusing to resume with a "
                        "different configuration"
                    )
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                obj = json.loads(line)
                if "id" in obj:
                    self._completed.add(obj["id"])
        return set(self._completed)

    def open(self) -> None:
        new_file = not self.path.exists()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._fh = open(self.path, "a", encoding="utf-8")
        if new_file:
            self._fh.write(
                json.dumps({"schema": SCHEMA_VERSION, "config_hash": self._config_hash}) + "\n"
            )
            self._fh.flush()

    def is_completed(self, logical_id: str) -> bool:
        return logical_id in self._completed

    def record(self, logical_id: str) -> None:
        if self._fh is None:
            self.open()
        assert self._fh is not None
        self._completed.add(logical_id)
        self._fh.write(json.dumps({"id": logical_id}) + "\n")
        self._since_flush += 1
        if self._since_flush >= self._flush_every:
            self._fh.flush()
            self._since_flush = 0

    def close(self) -> None:
        if self._fh is not None:
            self._fh.flush()
            self._fh.close()
            self._fh = None
