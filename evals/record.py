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
from demo_app.faultctl import set_fault
from demo_app.load import run, summarize
from demo_app.local import LocalStack
from demo_app.releases import SERVICES, ReleaseHistory
from evals import recording
from evals.cases import CASES
from mcp_servers.repo import LocalRepo

HEALTHY_S = 90
BROKEN_S = 90
ALERT_AFTER_S = 45
RPS = 2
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
        with LocalStack(root / "app", free_ports()) as stack, ThreadPoolExecutor(1) as pool:
            time.sleep(6)  # let start-up metrics pass
            start = datetime.now(UTC)
            load = pool.submit(run, stack.urls["orders"], RPS, HEALTHY_S + BROKEN_S)
            time.sleep(HEALTHY_S)
            broken_at = datetime.now(UTC)
            if case.prepare:
                case.prepare(stack, history)
            if case.fault:
                set_fault(case.fault, True, history, stack.urls)
            results = load.result()
            time.sleep(6)
            now = datetime.now(UTC)
        out = root / "out"
        _copy_telemetry(root / "app" / "telemetry", out / "telemetry", start, now, case.hide)
        alert = Alert(
            alert_id=f"alert-{broken_at:%Y%m%d-%H%M%S}",
            title="orders: more than 5% of requests failed in the last minute",
            service="orders",
            fired_at=broken_at + timedelta(seconds=ALERT_AFTER_S),
        )
        recording.save(case.id, out, alert, now, LocalRepo(root / "shop"))
    return f"{case.id}: {summarize(results)}"


def _copy_telemetry(source: Path, target: Path, start: datetime, end: datetime, hide):
    for path in source.glob("*/*.jsonl"):
        if path.stem in hide:
            continue
        lines = [
            line
            for line in path.read_text("utf-8").splitlines()
            if start <= datetime.fromisoformat(json.loads(line)["timestamp"]) < end
        ]
        copy = target / path.parent.name / path.name
        copy.parent.mkdir(parents=True, exist_ok=True)
        copy.write_text("\n".join(lines) + "\n", "utf-8", newline="\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases", nargs="*", metavar="CASE")
    wanted = parser.parse_args().cases
    if unknown := set(wanted) - KNOWN.keys():
        parser.error(f"unknown case: {', '.join(unknown)}")
    chosen = wanted or list(KNOWN)
    with ProcessPoolExecutor(5) as pool:
        for line in pool.map(record, chosen):
            print(line, flush=True)


if __name__ == "__main__":
    main()
