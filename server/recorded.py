"""Recorded incidents of the demo shop, for places where the shop itself does not run.

Each zip file holds the logs, the metrics, the shop's code with its deploys, and the alert.
"""

import json
import shutil
from datetime import datetime
from pathlib import Path

from agent.investigate import investigate_with
from agent.schema import Alert
from mcp_servers import knowledge, observability, repo
from mcp_servers.library import open_library
from mcp_servers.telemetry_source import LocalTelemetry


class Recordings:
    def __init__(self, folder: Path, unpacked: Path):
        self.unpacked = unpacked
        self.alerts: dict[str, Alert] = {}  # by recording
        for path in sorted(folder.glob("*.zip")):
            target = unpacked / path.stem
            shutil.rmtree(target, ignore_errors=True)
            shutil.unpack_archive(path, target)
            self.alerts[path.stem] = Alert(**self._incident(path.stem)["alert"])

    def _incident(self, recording: str) -> dict:
        return json.loads((self.unpacked / recording / "incident.json").read_text("utf-8"))

    def shop(self, recording: str) -> repo.LocalRepo:
        return repo.LocalRepo(self.unpacked / recording / "shop")

    def investigator(self, recording: str):
        async def investigate(alert: Alert, on_call):
            servers = [
                observability.build_server(LocalTelemetry(self.unpacked / recording / "telemetry")),
                repo.build_server(self.shop(recording)),
                knowledge.build_server(open_library()),
            ]
            now = datetime.fromisoformat(self._incident(recording)["now"])
            return await investigate_with(servers, alert, now, on_call)

        return investigate
