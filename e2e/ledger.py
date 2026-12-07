"""A local record of every injection that has not been undone yet.

Written BEFORE the injecting call and removed only after the undo succeeded,
so a crash, a Ctrl+C or a dropped connection leaves a line that
`tools/cleanup.py` can replay. The estate is shared: nothing may stay faulted.
"""

from __future__ import annotations

import json
import threading
import time
import uuid
from pathlib import Path

_lock = threading.Lock()


class Ledger:
    def __init__(self, path: Path):
        self.path = path

    def _read(self) -> dict[str, dict]:
        if not self.path.exists():
            return {}
        return json.loads(self.path.read_text(encoding="utf-8") or "{}")

    def _write(self, data: dict[str, dict]) -> None:
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    def open(self, undo: dict, case_id: str = "") -> str:
        """Record an undo action (see SimUndo in clients/sim.py); returns its key."""
        key = uuid.uuid4().hex[:12]
        with _lock:
            data = self._read()
            data[key] = {"undo": undo, "case": case_id, "at": time.strftime("%Y-%m-%dT%H:%M:%S")}
            self._write(data)
        return key

    def update(self, key: str, undo: dict) -> None:
        with _lock:
            data = self._read()
            if key in data:
                data[key]["undo"] = undo
                self._write(data)

    def close(self, key: str) -> None:
        with _lock:
            data = self._read()
            data.pop(key, None)
            self._write(data)

    def pending(self) -> dict[str, dict]:
        with _lock:
            return self._read()
