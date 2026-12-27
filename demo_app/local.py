"""Run Postgres and all three services without Docker: python -m demo_app.local"""

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pgserver

PORTS = {"orders": 8001, "inventory": 8002, "payments": 8003}


class LocalStack:
    def __init__(self, data_dir: Path, ports: dict[str, int] = PORTS, **env: str):
        self.data_dir = data_dir.resolve()
        self.urls = {name: f"http://127.0.0.1:{port}" for name, port in ports.items()}
        self.ports = ports
        self.extra_env = env
        self.processes: dict[str, subprocess.Popen] = {}
        self.postgres = None

    def __enter__(self):
        self._require_free_ports()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        try:
            self.postgres = pgserver.get_server(self.data_dir / "postgres")
            env = os.environ | {
                "DATABASE_URL": self.postgres.get_uri(),
                "INVENTORY_URL": self.urls["inventory"],
                "PAYMENTS_URL": self.urls["payments"],
                "TELEMETRY_DIR": str(self.data_dir / "telemetry"),
                "FAULTS_ENABLED": "true",
                **self.extra_env,
            }
            for name, port in self.ports.items():
                self.processes[name] = subprocess.Popen(  # noqa: S603
                    [sys.executable, "-m", "demo_app", name],
                    env=env | {"PORT": str(port)},
                    stdout=subprocess.DEVNULL,
                )
            self._wait_until_healthy()
        except BaseException:
            self.stop()
            raise
        return self

    def __exit__(self, *_):
        self.stop()

    def _require_free_ports(self):
        for name, port in self.ports.items():
            with socket.socket() as probe:
                probe.settimeout(0.5)
                if probe.connect_ex(("127.0.0.1", port)) == 0:
                    raise RuntimeError(f"port {port} for {name} is in use; is the app running?")

    def _wait_until_healthy(self, timeout_s: float = 60):
        deadline = time.monotonic() + timeout_s
        for name, url in self.urls.items():
            while True:
                if self.processes[name].poll() is not None:
                    raise RuntimeError(f"{name} exited at startup; see its log file")
                try:
                    if httpx.get(f"{url}/health", timeout=2).is_success:
                        break
                except httpx.TransportError:
                    pass
                if time.monotonic() > deadline:
                    raise TimeoutError(f"{name} did not become healthy")
                time.sleep(0.2)

    def stop(self):
        for process in self.processes.values():
            process.terminate()
        for process in self.processes.values():
            process.wait(timeout=10)
        if self.postgres:
            # Not postgres.cleanup(): it leaves the server running if an earlier run was killed.
            pgserver.pg_ctl(["-w", "-m", "fast", "stop"], pgdata=self.postgres.pgdata)
            self.postgres = None


def main():
    with LocalStack(Path("var")) as stack:
        for name, url in stack.urls.items():
            print(f"{name:10} {url}")
        print("Logs and metrics: var/telemetry. Press Ctrl+C to stop.", flush=True)
        try:
            while all(p.poll() is None for p in stack.processes.values()):
                time.sleep(1)
            print("A service stopped unexpectedly; see var/telemetry/logs.")
        except KeyboardInterrupt:
            print("Stopping.")


if __name__ == "__main__":
    main()
