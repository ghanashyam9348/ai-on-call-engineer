"""Record incidents from the real demo app: python -m evals.record [CASE ...]

Each case gets its own app, database and deploy history, so no case holds traces of another.
"""

import argparse
import json
import socket
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path

from agent.schema import Alert
from demo_app.load import summarize
from demo_app.local import LocalStack
from demo_app.releases import SERVICES, ReleaseHistory
from evals import recording
from evals.cases import CASES, Case
from evals.incident import Incident
from mcp_servers.repo import LocalRepo

KNOWN = {c.id: c for c in CASES}


def free_ports() -> dict[str, int]:
    sockets = [socket.create_server(("127.0.0.1", 0)) for _ in SERVICES]
    ports = {n: s.getsockname()[1] for n, s in zip(SERVICES, sockets, strict=True)}
    for s in sockets:
        s.close()
    return ports


def record(case_id: str) -> str:
    case = KNOWN[case_id]
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        root = Path(temp)
        history = ReleaseHistory(root / "shop")
        with LocalStack(root / "app", free_ports()) as stack, ThreadPoolExecutor(4) as pool:
            time.sleep(6)  # let start-up metrics pass
            incident = Incident(stack, history, pool)
            case.play(incident)
            results = incident.results()
            time.sleep(6)
            now = datetime.now(UTC)
        out = root / "out"
        _copy_telemetry(case, root / "app" / "telemetry", out / "telemetry", incident.start, now)
        fired_at = incident.start + timedelta(seconds=case.alert_at)
        alert = Alert(
            alert_id=f"alert-{fired_at:%Y%m%d-%H%M%S}",
            title=case.alert,
            service="orders",
            fired_at=fired_at,
        )
        recording.save(case.id, out, alert, now, LocalRepo(root / "shop"))
    return f"{case.id}: {summarize(results)}"


def _copy_telemetry(case: Case, source: Path, target: Path, start: datetime, end: datetime):
    for path in source.glob("*/*.jsonl"):
        kind, service = path.parent.name, path.stem
        if service in case.hide:
            continue
        items = [json.loads(line) for line in path.read_text("utf-8").splitlines()]
        items = [x for x in items if start <= datetime.fromisoformat(x["timestamp"]) < end]
        if case.edit and kind == "logs":
            items = case.edit(service, items)
        copy = target / kind / path.name
        copy.parent.mkdir(parents=True, exist_ok=True)
        copy.write_text("".join(json.dumps(x) + "\n" for x in items), "utf-8", newline="\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("cases", nargs="*", metavar="CASE")
    wanted = parser.parse_args().cases
    if unknown := set(wanted) - KNOWN.keys():
        parser.error(f"unknown case: {', '.join(unknown)}")
    with ProcessPoolExecutor(5) as pool:
        for line in pool.map(record, wanted or KNOWN):
            print(line, flush=True)


if __name__ == "__main__":
    main()
