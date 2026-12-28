"""Record the incidents that the cloud version shows: python -m evals.record_demo

They are new recordings, not the eval cases. Their names say nothing about the cause.
Takes about four minutes.
"""

import argparse
import json
import shutil
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path

from agent.schema import Alert
from demo_app.load import summarize
from demo_app.local import LocalStack
from demo_app.releases import ReleaseHistory
from evals.incident import Incident
from evals.record import free_ports

FOLDER = Path("recordings")
FAULTS = {
    "amber": "payments-missing-rate",
    "birch": "inventory-lock-contention",
    "cedar": "orders-connection-leak",
    "delta": "payments-slow-gateway",
    "ember": "inventory-memory-leak",
}
TITLE = "orders: more than 5% of requests failed in the last minute"


def record(name: str) -> str:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        root = Path(temp)
        history = ReleaseHistory(root / "out" / "shop")
        with LocalStack(root / "app", free_ports()) as stack, ThreadPoolExecutor(4) as pool:
            time.sleep(6)  # let start-up metrics pass
            incident = Incident(stack, history, pool)
            incident.load(2.5, 200)
            incident.wait_until(110)
            incident.switch(FAULTS[name], True)
            results = incident.results()
            time.sleep(6)
            now = datetime.now(UTC)
        out = root / "out"
        for source in (root / "app" / "telemetry").glob("*/*.jsonl"):
            lines = source.read_text("utf-8").splitlines()
            kept = [x for x in lines if _time(x) >= incident.start]
            target = out / "telemetry" / source.parent.name / source.name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("\n".join(kept) + "\n", "utf-8", newline="\n")
        fired_at = incident.start + timedelta(seconds=165)
        alert = Alert(alert_id=name, title=TITLE, service="orders", fired_at=fired_at)
        saved = {"alert": alert.model_dump(mode="json"), "now": now.isoformat()}
        (out / "incident.json").write_text(json.dumps(saved, indent=1), "utf-8")
        shutil.rmtree(out / "shop" / "repo" / ".git" / "hooks")  # only samples
        FOLDER.mkdir(exist_ok=True)
        shutil.make_archive(str(FOLDER / name), "zip", out)
    return f"{name}: {summarize(results)}"


def _time(line: str) -> datetime:
    return datetime.fromisoformat(json.loads(line)["timestamp"])


def main():
    parser = argparse.ArgumentParser(description=__doc__.split(":")[0])
    parser.add_argument("names", nargs="*", choices=[*FAULTS, []], metavar="NAME")
    names = parser.parse_args().names or list(FAULTS)
    with ProcessPoolExecutor(5) as pool:
        for line in pool.map(record, names):
            print(line, flush=True)


if __name__ == "__main__":
    main()
