"""The shop's deploy history: a small git repo plus a list of deploys.

The agent sees this history, never this module. It is separate from our own repo because our code
contains the fault switches. Switching a fault on records the change that would have caused it,
if a deploy is the cause, and always a harmless deploy shortly before.
"""

import json
import os
import random
import subprocess
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

SERVICES = ("orders", "inventory", "payments")

FILES = {
    "config/orders.yaml": """\
inventory_host: inventory
inventory_port: 8000
payments_host: payments
payments_port: 8000
upstream_timeout_seconds: 2
db_pool_size: 10
health_check_interval_seconds: 10
""",
    "config/inventory.yaml": """\
db_pool_size: 10
db_lock_timeout_ms: 1500
memory_limit_mb: 300
health_check_interval_seconds: 10
""",
    "config/payments.yaml": """\
db_pool_size: 10
health_check_interval_seconds: 10
""",
    "orders/store.py": '''\
"""Database access for orders."""

INSERT = "INSERT INTO orders (id, sku, quantity, currency, status) VALUES (%s, %s, %s, %s, %s)"


def save_order(pool, order):
    with pool.connection() as conn:
        conn.execute(INSERT, order)


def set_status(pool, order_id, status):
    with pool.connection() as conn:
        conn.execute("UPDATE orders SET status = %s WHERE id = %s", (status, order_id))
''',
    "inventory/labels.py": '''\
"""Shipping labels for reserved stock."""

from inventory.render import render_pdf


def label_for(order_id):
    return render_pdf(order_id)
''',
    "payments/rates.json": """\
{
  "USD": 1.0,
  "EUR": 0.92,
  "GBP": 0.79
}
""",
}


@dataclass
class Change:
    service: str
    author: str
    message: str
    path: str
    old: str
    new: str


# Faults that come from a deploy. The slow gateway (external) and the lock (a stuck job) do not.
CAUSES = {
    "orders-connection-leak": Change(
        "orders",
        "Priya Nair",
        "Commit order writes explicitly",
        "orders/store.py",
        "    with pool.connection() as conn:\n        conn.execute(INSERT, order)\n",
        "    conn = pool.getconn()\n    conn.execute(INSERT, order)\n    conn.commit()\n",
    ),
    "orders-wrong-payments-url": Change(
        "orders",
        "Tom Becker",
        "Update service ports for new network layout",
        "config/orders.yaml",
        "payments_port: 8000",
        "payments_port: 8099",
    ),
    "payments-missing-rate": Change(
        "payments",
        "Lena Fischer",
        "Refresh exchange rates",
        "payments/rates.json",
        '  "USD": 1.0,\n  "EUR": 0.92,\n  "GBP": 0.79\n',
        '  "USD": 1.0,\n  "GBP": 0.79\n',
    ),
    "inventory-memory-leak": Change(
        "inventory",
        "Priya Nair",
        "Speed up label reprints",
        "inventory/labels.py",
        "\n\ndef label_for(order_id):\n    return render_pdf(order_id)\n",
        "\n_labels = {}\n\n\ndef label_for(order_id):\n    if order_id not in _labels:\n"
        "        _labels[order_id] = render_pdf(order_id)\n    return _labels[order_id]\n",
    ),
}

# (days ago, change) - ordinary history before any incident
HISTORY = [
    (
        5.2,
        Change(
            "orders",
            "Tom Becker",
            "Raise upstream timeout to 2 seconds",
            "config/orders.yaml",
            "upstream_timeout_seconds: 1",
            "upstream_timeout_seconds: 2",
        ),
    ),
    (
        3.6,
        Change(
            "inventory",
            "Priya Nair",
            "Raise database pool size to 10",
            "config/inventory.yaml",
            "db_pool_size: 5",
            "db_pool_size: 10",
        ),
    ),
    (
        1.4,
        Change(
            "payments",
            "Lena Fischer",
            "Refresh exchange rates",
            "payments/rates.json",
            '"EUR": 0.93',
            '"EUR": 0.92',
        ),
    ),
]


class ReleaseHistory:
    def __init__(self, root: Path):
        self.repo = root / "repo"
        self.deploys_file = root / "deploys.jsonl"
        if not self.deploys_file.exists():
            self._create()

    def before_fault(self, name: str, cause: Change | None = None):
        """cause replaces the usual guilty change."""
        now = datetime.now(UTC)
        cause = cause or CAUSES.get(name)
        others = [s for s in SERVICES if s != name.split("-")[0]]
        gap = timedelta(minutes=random.uniform(2, 8))  # noqa: S311
        self.harmless_deploy(random.choice(others), now - gap)  # noqa: S311
        if cause:
            self._deploy(cause, now)

    def harmless_deploy(self, service: str, when: datetime):
        self._deploy(self._health_check_change(service), when)

    def after_fault(self, name: str):
        cause = CAUSES.get(name)
        if cause:
            message = f'Revert "{cause.message}"'
            undo = Change(cause.service, cause.author, message, cause.path, cause.new, cause.old)
            self._deploy(undo, datetime.now(UTC))

    def _create(self):
        for path, text in FILES.items():
            for _, change in HISTORY:
                if change.path == path:
                    text = self._replace(text, change.new, change.old)
            self._write(path, text)
        now = datetime.now(UTC)
        self._git("init", "--quiet", "--initial-branch=main")
        self._commit("Import shop services", "Tom Becker", now - timedelta(days=9))
        self.deploys_file.touch()
        for days_ago, change in HISTORY:
            self._deploy(change, now - timedelta(days=days_ago))

    def _health_check_change(self, service: str) -> Change:
        path = f"config/{service}.yaml"
        key = "health_check_interval_seconds: "
        old, new = ("10", "15") if key + "10" in self._read(path) else ("15", "10")
        message = "Tune health check interval"
        return Change(service, "Tom Becker", message, path, key + old, key + new)

    def _deploy(self, change: Change, when: datetime):
        deploys = [json.loads(x) for x in self.deploys_file.read_text("utf-8").splitlines()]
        if deploys:  # keep history in order even if faults are switched quickly
            last = datetime.fromisoformat(deploys[-1]["deployed_at"])
            when = max(when, last + timedelta(seconds=1))
        self._write(change.path, self._replace(self._read(change.path), change.old, change.new))
        commit = self._commit(change.message, change.author, when)
        deploy = {
            "deploy_id": f"dep-{len(deploys) + 1:04}",
            "service": change.service,
            "commit": commit,
            "deployed_at": when.isoformat(timespec="seconds"),
            "author": change.author,
            "summary": change.message,
        }
        with self.deploys_file.open("a", encoding="utf-8", newline="\n") as file:
            file.write(json.dumps(deploy) + "\n")

    @staticmethod
    def _replace(text: str, old: str, new: str) -> str:
        if text.count(old) != 1:
            raise ValueError(f"expected exactly one {old!r} in the shop repo")
        return text.replace(old, new)

    def _read(self, path: str) -> str:
        return (self.repo / path).read_text("utf-8")

    def _write(self, path: str, text: str):
        target = self.repo / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, "utf-8", newline="\n")

    def _commit(self, message: str, author: str, when: datetime) -> str:
        email = author.lower().replace(" ", ".") + "@shop.example"
        identity = {
            f"GIT_{role}_{key}": value
            for role in ("AUTHOR", "COMMITTER")
            for key, value in (("NAME", author), ("EMAIL", email), ("DATE", when.isoformat()))
        }
        self._git("add", "--all")
        self._git("commit", "--quiet", "--message", message, env=identity)
        return self._git("rev-parse", "HEAD").strip()

    def _git(self, *args: str, env: dict[str, str] | None = None) -> str:
        # Ignore the user's own git settings, so signing or hooks cannot interfere.
        isolated = os.environ | {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
        return subprocess.run(  # noqa: S603
            ["git", "-C", str(self.repo), *args],  # noqa: S607
            env=isolated | (env or {}),
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
        ).stdout
