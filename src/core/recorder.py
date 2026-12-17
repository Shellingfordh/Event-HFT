from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable

from src.core.models import to_record


class JsonlRecorder:
    """Append-only JSONL recorder for replay artifacts."""

    def __init__(self, run_dir: str | Path):
        self.run_dir = Path(run_dir)
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self._handles: dict[str, Any] = {}

    def _path(self, name: str) -> Path:
        return self.run_dir / f"{name}.jsonl"

    def write(self, stream: str, obj: Any, record_type: str | None = None) -> None:
        if stream not in self._handles:
            self._handles[stream] = self._path(stream).open("a", encoding="utf-8")
        payload = to_record(obj, record_type or stream.rstrip("s"))
        self._handles[stream].write(json.dumps(payload, separators=(",", ":"), sort_keys=True) + "\n")

    def write_raw(self, stream: str, payload: dict[str, Any]) -> None:
        if stream not in self._handles:
            self._handles[stream] = self._path(stream).open("a", encoding="utf-8")
        self._handles[stream].write(json.dumps(payload, separators=(",", ":"), sort_keys=True) + "\n")

    def flush(self) -> None:
        for handle in self._handles.values():
            handle.flush()

    def close(self) -> None:
        for handle in self._handles.values():
            handle.close()
        self._handles.clear()

    def __enter__(self) -> "JsonlRecorder":
        return self

    def __exit__(self, *args: Any) -> None:
        self.close()


def read_jsonl(path: str | Path) -> list[dict[str, Any]]:
    path = Path(path)
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            rows.append(json.loads(line))
    return rows


def write_jsonl(path: str | Path, rows: Iterable[dict[str, Any]]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, separators=(",", ":"), sort_keys=True) + "\n")
