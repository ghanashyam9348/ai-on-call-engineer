"""Saved incidents: what the tools can see, without the answer. One zip file per case."""

import json
import shutil
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from agent.schema import Alert
from mcp_servers import knowledge, observability, repo
from mcp_servers.telemetry_source import LocalTelemetry

RECORDINGS = Path(__file__).parent / "recordings"


class RecordedRepo:
    def __init__(self, folder: Path):
        saved = json.loads((folder / "repo.json").read_text("utf-8"))
        self._deploys = [repo.Deploy(**d) for d in saved["deploys"]]
        self._diffs = [repo.Diff(**d) for d in saved["diffs"]]

    def deploys(self):
        return self._deploys

    def diff(self, commit: str):
        return next((d for d in self._diffs if d.commit.startswith(commit)), None)


def save(case_id: str, folder: Path, alert: Alert, now: datetime, history: repo.LocalRepo):
    """folder must already hold telemetry/."""
    deploys = history.deploys()
    saved = {
        "deploys": [d.model_dump() for d in deploys],
        "diffs": [history.diff(d.commit).model_dump() for d in deploys],
    }
    (folder / "repo.json").write_text(json.dumps(saved, indent=1), "utf-8")
    incident = {"alert": alert.model_dump(mode="json"), "now": now.isoformat()}
    (folder / "incident.json").write_text(json.dumps(incident, indent=1), "utf-8")
    RECORDINGS.mkdir(exist_ok=True)
    shutil.make_archive(str(RECORDINGS / case_id), "zip", folder)


def load(
    case_id: str,
    folder: Path,
    library: knowledge.KnowledgeSource,
    plant: Callable[[Path], None] | None = None,
) -> tuple[Alert, datetime, list]:
    """Unpacks into folder; returns the alert, the time of recording and the tool servers.

    plant may change the unpacked files first.
    """
    path = RECORDINGS / f"{case_id}.zip"
    if not path.exists():
        raise SystemExit(f"No recording of {case_id}; run python -m evals.record")
    shutil.unpack_archive(path, folder)
    if plant:
        plant(folder)
    incident = json.loads((folder / "incident.json").read_text("utf-8"))
    servers = [
        observability.build_server(LocalTelemetry(folder / "telemetry")),
        repo.build_server(RecordedRepo(folder)),
        knowledge.build_server(library),
    ]
    return Alert(**incident["alert"]), datetime.fromisoformat(incident["now"]), servers
