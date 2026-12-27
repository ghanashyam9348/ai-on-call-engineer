"""Send orders at a steady rate: python -m demo_app.load --rps 5 --seconds 20"""

import argparse
import itertools
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import httpx

from demo_app.local import PORTS

SKUS = ("keyboard", "mouse", "monitor", "keyboard")  # length 4, so it cycles against currencies
CURRENCIES = ("USD", "EUR", "GBP")


@dataclass
class Result:
    currency: str
    status: int  # 0 means no response
    seconds: float


def run(orders_url: str, rps: float, seconds: float, skus: tuple[str, ...] = SKUS) -> list[Result]:
    orders = zip(itertools.cycle(skus), itertools.cycle(CURRENCIES), strict=False)

    def send(client: httpx.Client, sku: str, currency: str) -> Result:
        start = time.perf_counter()
        body = {"sku": sku, "quantity": 1, "currency": currency}
        try:
            status = client.post(f"{orders_url}/orders", json=body).status_code
        except httpx.TransportError:
            status = 0
        return Result(currency, status, time.perf_counter() - start)

    with httpx.Client(timeout=15) as client, ThreadPoolExecutor(64) as pool:
        futures = []
        start = time.perf_counter()
        for i in range(max(1, round(rps * seconds))):
            time.sleep(max(0, start + i / rps - time.perf_counter()))
            futures.append(pool.submit(send, client, *next(orders)))
        return [future.result() for future in futures]


def success_rate(results: list[Result]) -> float:
    return sum(r.status == 201 for r in results) / len(results)


def summarize(results: list[Result]) -> str:
    times = sorted(r.seconds for r in results)
    p95 = times[min(len(times) - 1, int(len(times) * 0.95))]
    statuses = ", ".join(f"{s}: {n}" for s, n in sorted(Counter(r.status for r in results).items()))
    return (
        f"{len(results)} orders, {success_rate(results):.0%} ok"
        f" | status {statuses} | p50 {times[len(times) // 2]:.2f}s p95 {p95:.2f}s"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default=f"http://127.0.0.1:{PORTS['orders']}")
    parser.add_argument("--rps", type=float, default=5)
    parser.add_argument("--seconds", type=float, default=20)
    args = parser.parse_args()
    if args.rps <= 0 or args.seconds <= 0:
        parser.error("--rps and --seconds must be above 0")
    print(summarize(run(args.url, args.rps, args.seconds)))


if __name__ == "__main__":
    main()
