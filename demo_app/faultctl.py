"""Switch faults: python -m demo_app.faultctl list | on NAME | off NAME | off-all"""

import argparse
import sys
from pathlib import Path

import httpx

from demo_app.local import PORTS
from demo_app.releases import Change, ReleaseHistory

URLS = {name: f"http://127.0.0.1:{port}" for name, port in PORTS.items()}

HISTORY_DIR = Path("var/shop")

# name -> (service that causes it, what to look for)
FAULTS = {
    "orders-connection-leak": (
        "orders",
        "orders: 503s; log 'could not get a database connection'; pool used reaches max",
    ),
    "orders-wrong-payments-url": (
        "orders",
        "orders: 502s; log 'cannot connect to payments'; payments sees no traffic",
    ),
    "payments-missing-rate": (
        "payments",
        "payments: 500s with KeyError 'EUR'; only EUR orders fail",
    ),
    "payments-slow-gateway": (
        "payments",
        "payments: latency near 4s, log 'card network responded slowly'; orders: 504s",
    ),
    "inventory-lock-contention": (
        "inventory",
        "inventory: 503s; log 'database lock wait timed out'",
    ),
    "inventory-memory-leak": (
        "inventory",
        "inventory: memory climbs, then 503s with 'memory usage above limit'",
    ),
}


def switch(name: str, enabled: bool, urls: dict[str, str] = URLS):
    url = f"{urls[FAULTS[name][0]]}/_faults/{name}"
    httpx.put(url, json={"enabled": enabled}, timeout=10).raise_for_status()


def current_state(urls: dict[str, str] = URLS) -> dict[str, bool]:
    state = {}
    for url in urls.values():
        state |= httpx.get(f"{url}/_faults", timeout=10).raise_for_status().json()
    return state


def set_fault(
    name: str,
    enabled: bool,
    history: ReleaseHistory,
    urls: dict[str, str] = URLS,
    cause: Change | None = None,
):
    """Switch a fault and record the matching deploys. Does nothing if already in that state."""
    if current_state(urls)[name] == enabled:
        return
    if enabled:
        history.before_fault(name, cause)
        switch(name, True, urls)
    else:
        switch(name, False, urls)
        history.after_fault(name)


def show(urls: dict[str, str] = URLS):
    state = current_state(urls)
    for name, (_, signal) in FAULTS.items():
        print(f"{'ON ' if state[name] else 'off'}  {name:26} {signal}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list")
    commands.add_parser("off-all")
    for command in ("on", "off"):
        commands.add_parser(command).add_argument("name", choices=FAULTS)
    args = parser.parse_args()
    try:
        if args.command in ("on", "off"):
            set_fault(args.name, args.command == "on", ReleaseHistory(HISTORY_DIR))
        elif args.command == "off-all":
            history = ReleaseHistory(HISTORY_DIR)
            for name in FAULTS:
                set_fault(name, False, history)
        show()
    except httpx.HTTPError as error:
        sys.exit(f"Could not reach the demo app ({error}). Is it running?")


if __name__ == "__main__":
    main()
