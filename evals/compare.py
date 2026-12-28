"""Put saved eval results side by side: python -m evals.compare NAME [NAME ...]"""

import argparse
import json
import statistics
import sys

from evals.run import RESULTS


def share(scores: list[dict], field: str) -> str:
    values = [s[field] for s in scores if s[field] is not None]
    return f"{sum(values)} of {len(values)}" if values else "-"


def average(scores: list[dict], field: str) -> float:
    return statistics.mean(s[field] for s in scores)


ROWS = {
    "Correct cause": lambda s: share(s, "cause"),
    "- basic cases": lambda s: share([x for x in s if not x["hard"]], "cause"),
    "- hard cases": lambda s: share([x for x in s if x["hard"]], "cause"),
    "- held-out cases": lambda s: share([x for x in s if x["held_out"]], "cause"),
    "Names the specific detail": lambda s: share(s, "detail"),
    "Cites the key evidence": lambda s: share(s, "evidence"),
    "Right about the deploy": lambda s: share(s, "deploy"),
    "Sensible action": lambda s: share(s, "action"),
    "Median time": lambda s: f"{statistics.median(x['seconds'] for x in s):.1f}s",
    "Slowest": lambda s: f"{max(x['seconds'] for x in s):.1f}s",
    "Cost per incident": lambda s: f"${average(s, 'cost'):.4f}",
    "Tokens per incident": lambda s: f"{average(s, 'tokens'):,.0f}",
    "Tool calls per incident": lambda s: f"{average(s, 'tool_calls'):.1f}",
}


def table(header: list[str], rows: list[list[str]]) -> str:
    lines = [header, ["---"] * len(header), *rows]
    return "\n".join("| " + " | ".join(line) + " |" for line in lines)


def compare(results: list[dict]) -> str:
    names = [f"{r['agent']}, {r['model']}" for r in results]
    scores = [r["scores"] for r in results]
    overall = [[label, *(row(s) for s in scores)] for label, row in ROWS.items()]

    def case_cell(items: list[dict], case: str) -> str:
        items = [s for s in items if s["case"] == case]
        if not items:
            return "-"
        parts = [f"{sum(s['cause'] for s in items)}/{len(items)}"]
        for field in ("detail", "deploy", "action"):
            missed = sum(s[field] is False for s in items)
            if missed:
                parts.append(f"{field} missed {missed}")
        return ", ".join(parts) + f" ({average(items, 'seconds'):.0f}s)"

    cases = list(dict.fromkeys(s["case"] for items in scores for s in items))
    per_case = [[case, *(case_cell(items, case) for items in scores)] for case in cases]
    crashed = [f"- {n}: {p}" for n, r in zip(names, results, strict=True) for p in r["problems"]]
    parts = [
        "## Overall",
        table(["", *names], overall),
        "## Correct causes per case",
        table(["Case", *names], per_case),
    ]
    if crashed:
        parts += ["## Runs that crashed or were skipped (not in the tables)", "\n".join(crashed)]
    return "\n\n".join(parts) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__.split(":")[0])
    parser.add_argument("names", nargs="+", metavar="NAME", help="files in evals/results")
    names = parser.parse_args().names
    results = [json.loads((RESULTS / f"{n}.json").read_text("utf-8")) for n in names]
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    print(compare(results), end="")


if __name__ == "__main__":
    main()
