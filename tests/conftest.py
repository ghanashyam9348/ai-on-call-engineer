import json
import socket
from datetime import UTC, datetime

import pytest

from demo_app.faultctl import FAULTS, switch
from demo_app.local import LocalStack


def free_ports(count: int) -> list[int]:
    sockets = [socket.socket() for _ in range(count)]
    try:
        for s in sockets:
            s.bind(("127.0.0.1", 0))
        return [s.getsockname()[1] for s in sockets]
    finally:
        for s in sockets:
            s.close()


class Telemetry:
    """Reads what the services wrote since `mark`."""

    def __init__(self, directory):
        self.directory = directory
        self.mark = datetime.now(UTC)

    def _read(self, kind, service):
        path = self.directory / kind / f"{service}.jsonl"
        lines = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        return [x for x in lines if datetime.fromisoformat(x["timestamp"]) >= self.mark]

    def logs(self, service, message=""):
        return [x for x in self._read("logs", service) if message in x["message"]]

    def metrics(self, service, name):
        return [x for x in self._read("metrics", service) if x["metric"] == name]


@pytest.fixture(scope="session")
def stack(tmp_path_factory):
    ports = dict(zip(("orders", "inventory", "payments"), free_ports(3), strict=True))
    with LocalStack(tmp_path_factory.mktemp("stack"), ports, METRIC_INTERVAL_S="0.5") as running:
        yield running


@pytest.fixture
def telemetry(stack):
    yield Telemetry(stack.data_dir / "telemetry")
    for name in FAULTS:
        switch(name, False, stack.urls)
