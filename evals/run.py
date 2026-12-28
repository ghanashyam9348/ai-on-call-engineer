"""Score the agent on the recorded incidents.

python -m evals.run                        all cases once
python -m evals.run missing-rate           some cases
python -m evals.run --set hard             basic, hard, check or all
python -m evals.run --set check --need 9   what every pull request must pass
python -m evals.run --repeat 3 --save NAME write evals/results/NAME.json
"""

import argparse
import asyncio
import json
import os
import re
import tempfile
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

from langchain_core.tracers.langchain import wait_for_all_tracers

from agent.designs import DESIGNS
from agent.llm import create_model, model_name
from agent.reporting import Result
from agent.schema import Report
from agent.setup import load_settings
from agent.toolbox import open_toolbox
from evals import recording
from evals.cases import BASIC, CASES, CHECK, HARD, Case
from mcp_servers.library import Library, open_library

RESULTS = Path(__file__).parent / "results"
AT_ONCE = 3


@dataclass
class Score:
    case: str
    held_out: bool
    hard: bool
    cause: bool  # every component and fault type, and no extra ones: the headline number
    evidence: bool  # cites something that really shows the cause
    deploy: bool  # blames the right deploy, or none
    action: bool
    detail: bool | None  # mentions the specific thing at fault; None if the case has none
    seconds: float
    tokens: int
    cost: float
    tool_calls: int
    library_searches: int
    library_cited: int
    expected: str
    answer: str
    report: dict


def score(case: Case, result: Result, model: str) -> Score:
    report: Report = result.report
    cited = [result.evidence[e.evidence_id] for e in report.evidence]
    blamed = result.evidence.get(report.suspect_deploy_id or "", "")
    if case.guilty_changes:
        deploy_ok = any(f'"summary": "{c.message}"' in blamed for c in case.guilty_changes)
    else:
        deploy_ok = report.suspect_deploy_id is None
    answers = [f"{f.component}/{f.fault_type}" for f in [report, *report.other_faults]]
    words = " ".join([report.summary, report.action_detail, *(e.claim for e in report.evidence)])
    return Score(
        case=case.id,
        held_out=case.held_out,
        hard=case.hard,
        cause=same_causes(case.causes, answers),
        evidence=any(re.search(case.key_evidence, item) for item in cited),
        deploy=deploy_ok,
        action=report.action in case.action.split("|"),
        detail=bool(re.search(case.detail, words)) if case.detail else None,
        seconds=round(result.seconds, 1),
        tokens=result.usage.tokens,
        cost=round(result.usage.cost(model), 4),
        tool_calls=len(result.tool_calls),
        library_searches=result.tool_calls.count("search_knowledge"),
        library_cited=sum('"passage_id"' in item for item in cited),
        expected=" + ".join(case.causes),
        answer=" + ".join(answers),
        report=report.model_dump(),
    )


def same_causes(expected: tuple[str, ...], answers: list[str]) -> bool:
    """Every expected cause is named, and nothing else. Order does not matter."""
    return len(set(answers)) == len(expected) and all(
        any(answer in cause.split("|") for answer in answers) for cause in expected
    )


async def run_case(case: Case, design: str, model, library: Library) -> Score:
    with tempfile.TemporaryDirectory() as temp:
        alert, now, servers = recording.load(case.id, Path(temp), library)
        async with open_toolbox(servers) as toolbox:
            trace = {"eval_case": case.id, "design": design}
            result = await DESIGNS[design](alert, toolbox, model, now=now, trace=trace)
    return score(case, result, model_name())


async def run_all(
    cases: list[Case], max_cost: float, design: str = "single"
) -> tuple[list[Score], list[str]]:
    model = create_model()
    library = open_library()
    try:
        library.search("check that the library works", 1)
    except OSError as error:
        raise SystemExit(
            f"{error} Start knowledge-db, then: python -m mcp_servers.library"
        ) from error
    limit = asyncio.Semaphore(AT_ONCE)
    scores: list[Score] = []
    problems: list[str] = []

    async def one(case: Case):
        async with limit:
            if sum(s.cost for s in scores) >= max_cost:
                problems.append(f"{case.id}: skipped, the ${max_cost} limit was reached")
                return
            try:
                done = await run_case(case, design, model, library)
            except Exception as error:  # one broken case must not lose the others
                problems.append(f"{case.id}: {type(error).__name__}: {str(error)[:300]}")
                return
            scores.append(done)
            print(line(done), flush=True)

    await asyncio.gather(*(one(case) for case in cases))
    return scores, problems


def line(s: Score) -> str:
    marks = "  ".join(
        "-   " if x is None else "ok  " if x else "MISS"
        for x in (s.cause, s.evidence, s.deploy, s.action, s.detail)
    )
    name = s.case + (" *" if s.held_out else "")
    wrong = "" if s.cause else f"  answered {s.answer}, expected {s.expected}"
    return (
        f"{name:38} {marks}  {s.seconds:5.0f}s {s.tokens:8,} ${s.cost:.3f} "
        f"{s.tool_calls:3} calls{wrong}"
    )


def summary(scores: list[Score], problems: list[str]) -> dict:
    """Cases that crashed or were skipped count as wrong."""

    def share(items: list[Score], field: str, failed: int = 0) -> float | None:
        total = len(items) + failed
        return round(sum(getattr(s, field) for s in items) / total, 3) if total else None

    held = [s for s in scores if s.held_out]
    hard = [s for s in scores if s.hard]
    seconds = sorted(s.seconds for s in scores)
    return {
        "runs": len(scores) + len(problems),
        "cause_accuracy": share(scores, "cause", len(problems)),
        "cause_accuracy_basic": share([s for s in scores if not s.hard], "cause"),
        "cause_accuracy_hard": share(hard, "cause"),
        "cause_accuracy_held_out": share(held, "cause"),
        "detail": share([s for s in scores if s.detail is not None], "detail"),
        "evidence": share(scores, "evidence", len(problems)),
        "deploy": share(scores, "deploy", len(problems)),
        "action": share(scores, "action", len(problems)),
        "median_seconds": seconds[len(seconds) // 2] if seconds else None,
        "slowest_seconds": seconds[-1] if seconds else None,
        "searched_library": share(scores, "library_searches"),
        "cited_library": share(scores, "library_cited"),
        "tokens": sum(s.tokens for s in scores),
        "mean_cost": round(share(scores, "cost") or 0, 4),
        "total_cost": round(sum(s.cost for s in scores), 4),
    }


def enough(scores: list[Score], need: int) -> bool:
    right = sum(s.cause for s in scores)
    if need:
        print(f"{right} causes right, {need} needed: {'pass' if right >= need else 'FAIL'}")
    return right >= need


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("cases", nargs="*", metavar="CASE")
    parser.add_argument("--set", choices=("basic", "hard", "check", "all"), default="all")
    parser.add_argument("--agent", choices=DESIGNS, default="single")
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--max-cost", type=float, default=2.0, help="US dollars, for this run")
    parser.add_argument("--save", metavar="NAME")
    parser.add_argument("--need", type=int, default=0, help="fail with fewer right causes")
    args = parser.parse_args()
    known = {c.id: c for c in CASES}
    if unknown := set(args.cases) - known.keys():
        parser.error(f"unknown case: {', '.join(unknown)}; known: {', '.join(known)}")
    load_settings()

    sets = {"basic": BASIC, "hard": HARD, "check": CHECK, "all": CASES}
    chosen = [known[name] for name in args.cases] or sets[args.set]
    print(f"{'':38} cause evid. deploy action detail")
    scores, problems = asyncio.run(run_all(chosen * args.repeat, args.max_cost, args.agent))
    wait_for_all_tracers()
    totals = summary(scores, problems)
    for problem in problems:
        print(f"FAILED {problem}")
    print("* held out: never tune on these")
    for name, value in totals.items():
        print(f"{name:26} {value}")
    if args.save:
        saved = {
            "date": datetime.now(UTC).isoformat(timespec="seconds"),
            "agent": args.agent,
            "model": model_name(),
            "effort": os.environ.get("AGENT_EFFORT", "low"),
            "summary": totals,
            "problems": problems,
            "scores": [asdict(s) for s in sorted(scores, key=lambda s: s.case)],
        }
        RESULTS.mkdir(exist_ok=True)
        path = RESULTS / f"{Path(args.save).name}.json"
        path.write_text(
            json.dumps(saved, indent=1, ensure_ascii=False) + "\n", "utf-8", newline="\n"
        )
        print(f"saved to {path}")
    if problems or not enough(scores, args.need):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
