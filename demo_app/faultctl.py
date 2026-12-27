"""Switch faults: python -m demo_app.faultctl list | on NAME | off NAME | off-all"""

import argparse
import sys

import httpx

from demo_app.local import PORTS

URLS = {name: f"http://127.0.0.1:{port}" for name, port in PORTS.items()}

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


def show(urls: dict[str, str] = URLS):
    state = {}
    for url in urls.values():
        state |= httpx.get(f"{url}/_faults", timeout=10).raise_for_status().json()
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
            switch(args.name, args.command == "on")
        elif args.command == "off-all":
            for name in FAULTS:
                switch(name, False)
        show()
    except httpx.HTTPError as error:
        sys.exit(f"Could not reach the demo app ({error}). Is it running?")


if __name__ == "__main__":
    main()
