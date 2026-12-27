"""Where logs and metrics come from. Stage 8 adds a Cloud Logging and Monitoring version."""

import json
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Protocol


class TelemetrySource(Protocol):
    """Both methods return dicts in the format written by demo_app/telemetry.py, oldest first.

    They raise OSError when the data cannot be read; an empty list means there was none.
    """

    def logs(self, service: str, start: datetime, end: datetime) -> list[dict]: ...

    def metric_points(
        self, service: str, metric: str, start: datetime, end: datetime
    ) -> list[dict]: ...


class LocalTelemetry:
    def __init__(self, directory: Path):
        self.directory = directory

    def logs(self, service, start, end):
        return list(self._read("logs", service, start, end))

    def metric_points(self, service, metric, start, end):
        return [p for p in self._read("metrics", service, start, end) if p["metric"] == metric]

    def _read(self, kind: str, service: str, start: datetime, end: datetime) -> Iterator[dict]:
        folder = self.directory / kind
        paths = sorted(folder.glob(f"{service}.jsonl*"), reverse=True)
        if not paths:
            raise FileNotFoundError(f"no telemetry for {service} at {folder}")
        # Rotated files are service.jsonl.2, service.jsonl.1, then service.jsonl (newest).
        for path in paths:
            with path.open(encoding="utf-8") as file:
                for line in file:
                    try:
                        item = json.loads(line)
                        when = datetime.fromisoformat(item["timestamp"])
                    except (ValueError, KeyError, TypeError):
                        continue  # a line still being written
                    if start <= when < end:
                        yield item
