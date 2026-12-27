"""Compare ways of searching the library: python -m evals.retrieval [--save]

Costs well under a cent.
"""

import argparse
import json
import statistics
import time
from datetime import UTC, datetime
from pathlib import Path

from agent.llm import PRICES
from agent.setup import load_settings
from evals.questions import QUESTIONS, Question
from evals.run import RESULTS
from mcp_servers.library import EMBEDDING_MODEL, RERANK_MODEL, Library, OpenAIModels, library_url
from mcp_servers.library import read_passages as read

EMBEDDING_PRICE = 0.02  # US dollars per million tokens


def rank_of_answer(question: Question, found: list[str], whole_document: bool) -> int | None:
    def key(passage_id: str) -> str:
        return passage_id.split("#")[0] if whole_document else passage_id

    wanted = {key(a) for a in question.answers}
    return next((n for n, i in enumerate(found, 1) if key(i) in wanted), None)


def measure(search, questions: list[Question]) -> tuple[dict, dict[str, list[str]]]:
    found, times = {}, []
    for question in questions:
        start = time.perf_counter()
        found[question.query] = [p.passage_id for p in search(question.query)][:3]
        times.append(time.perf_counter() - start)

    answerable = [q for q in questions if q.answers]
    others = [q for q in questions if not q.answers]

    def hits(top: int, whole_document: bool) -> float:
        ranks = [rank_of_answer(q, found[q.query], whole_document) for q in answerable]
        return round(sum(r is not None and r <= top for r in ranks) / len(answerable), 3)

    return {
        "document_top3": hits(3, True),
        "section_top3": hits(3, False),
        "section_top1": hits(1, False),
        "empty_when_nothing_helps": round(sum(not found[q.query] for q in others) / len(others), 3),
        "median_ms": round(statistics.median(times) * 1000),
    }, found


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--save", action="store_true", help="write evals/results/retrieval.json")
    args = parser.parse_args()
    load_settings()
    models = OpenAIModels()
    library = Library(library_url(), models.embed, models.rerank)
    passages = read(Path("knowledge"))
    library.ingest(passages)

    ways = {
        "keyword": library.by_keyword,
        "meaning": library.by_meaning,
        "combined": library.combined,
        "combined + rerank": lambda query: library.search(query, 3),
    }
    scores, misses = {}, {}
    for name, search in ways.items():
        scores[name], found = measure(search, QUESTIONS)
        misses[name] = {
            q.query: found[q.query]
            for q in QUESTIONS
            if (not q.answers and found[q.query])
            or (q.answers and rank_of_answer(q, found[q.query], False) is None)
        }

    columns = list(next(iter(scores.values())))
    print(f"{len(QUESTIONS)} questions, {len(passages)} sections\n")
    print(f"{'':18}" + "".join(f"{c:>26}" for c in columns))
    for name, row in scores.items():
        print(f"{name:18}" + "".join(f"{row[c]:>26}" for c in columns))
    for name in ("combined", "combined + rerank"):
        print(f"\nMissed by {name}:")
        for query, found in misses[name].items():
            print(f"  {query}\n    got {found or 'nothing'}")

    price = PRICES[RERANK_MODEL]
    cost = (
        models.embedding_tokens * EMBEDDING_PRICE
        + models.rerank_input_tokens * price.input
        + models.rerank_output_tokens * price.output
    ) / 1_000_000
    print(f"\ncost ${cost:.4f}")
    if args.save:
        saved = {
            "date": datetime.now(UTC).isoformat(timespec="seconds"),
            "embedding_model": EMBEDDING_MODEL,
            "rerank_model": RERANK_MODEL,
            "questions": len(QUESTIONS),
            "scores": scores,
            "misses": misses,
            "cost": round(cost, 5),
        }
        RESULTS.mkdir(exist_ok=True)
        path = RESULTS / "retrieval.json"
        path.write_text(json.dumps(saved, indent=1) + "\n", "utf-8", newline="\n")
        print(f"saved to {path}")


if __name__ == "__main__":
    main()
