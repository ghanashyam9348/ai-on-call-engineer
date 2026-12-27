"""The library on real Postgres with pgvector, with stand-ins for the OpenAI calls."""

import re
from pathlib import Path

import openai
import pgserver
import psycopg
import pytest

from agent.schema import FAULT_TYPES
from demo_app.faultctl import FAULTS
from demo_app.releases import CAUSES
from evals.cases import CASES
from evals.questions import QUESTIONS, Question
from evals.retrieval import measure
from mcp_servers.library import DIMENSIONS, Library, Passage, read_passages

PASSAGES = [
    Passage(passage_id="a#leak", document="Pools", heading="Leak", text="connections run out"),
    Passage(passage_id="a#lock", document="Locks", heading="Blocked", text="sessions hold rows"),
    Passage(passage_id="b#disk", document="Disk", heading="Full", text="no space left on device"),
]
TOPICS = ["pool connections exhausted", "locks sessions rows waiting", "disk space storage full"]


class FakeEmbedding:
    """One dimension per topic, so "storage" is close to "space" without sharing a word."""

    def __init__(self):
        self.texts = []

    def __call__(self, texts):
        self.texts += texts
        return [self._vector(t.lower()) for t in texts]

    def _vector(self, text):
        found = set(re.findall(r"[a-z]+", text))
        close = [0.01 + len(found & set(topic.split())) for topic in TOPICS]
        return close + [0.0] * (DIMENSIONS - len(close))


@pytest.fixture(scope="module")
def database(tmp_path_factory):
    server = pgserver.get_server(tmp_path_factory.mktemp("library") / "postgres")
    yield server.get_uri()
    pgserver.pg_ctl(["-w", "-m", "fast", "stop"], pgdata=server.pgdata)


@pytest.fixture
def library(database):
    with psycopg.connect(database) as conn:
        conn.execute("DROP TABLE IF EXISTS passages")
    library = Library(database, FakeEmbedding())
    library.ingest(PASSAGES)
    return library


def ids(passages):
    return [p.passage_id for p in passages]


def test_ingest_only_embeds_what_changed(library):
    assert library.ingest(PASSAGES) == (0, 0)
    library.embed.texts.clear()
    edited = PASSAGES[0].model_copy(update={"text": "connections are never returned"})
    assert library.ingest([edited, PASSAGES[1]]) == (1, 1)
    assert library.embed.texts == [edited.full_text()]
    assert ids(library.by_keyword("returned")) == ["a#leak"]
    assert library.by_keyword("disk") == []


def test_keyword_search_matches_any_word_and_word_forms(library):
    assert ids(library.by_keyword("holding a session, nonsense")) == ["a#lock"]
    assert library.by_keyword("nonsense") == []
    assert library.by_keyword("the'; DROP TABLE passages; -- & | !") == []
    assert len(library.by_meaning("x")) == 3


def test_meaning_search_needs_no_shared_word(library):
    assert library.by_keyword("storage") == []
    assert ids(library.by_meaning("storage"))[0] == "b#disk"
    assert ids(library.search("storage", 1)) == ["b#disk"]


def test_combined_search_prefers_what_both_find(library):
    assert ids(library.combined("rows waiting"))[0] == "a#lock"


def test_reranker_decides_order_and_can_drop_everything(library):
    library.rerank = lambda query, found: [p for p in found if p.passage_id == "b#disk"]
    assert ids(library.search("rows", 3)) == ["b#disk"]
    library.rerank = lambda query, found: []
    assert library.search("rows", 3) == []


def test_search_survives_a_failed_reranker(library):
    def broken(query, found):
        raise openai.OpenAIError("down")

    library.rerank = broken
    assert ids(library.search("rows waiting", 1)) == ["a#lock"]


def test_failures_are_reported_not_hidden(library):
    def broken(texts):
        raise openai.OpenAIError("down")

    with pytest.raises(OSError):
        Library(library.url, broken).search("rows", 3)
    with pytest.raises(OSError):
        Library("postgresql://postgres@127.0.0.1:1/x", FakeEmbedding()).search("rows", 3)


def test_documents_are_split_by_heading(tmp_path):
    (tmp_path / "runbooks").mkdir()
    text = "# Runbook: X\n\n## What to do\nOne\ntwo.\n\n## Fix it!\nThree.\n"
    (tmp_path / "runbooks" / "x.md").write_text(text, "utf-8")
    first, second = read_passages(tmp_path)
    assert (first.passage_id, first.text) == ("runbooks/x#what-to-do", "One two.")
    assert (second.document, second.heading) == ("Runbook: X", "Fix it!")
    with pytest.raises(FileNotFoundError):
        read_passages(tmp_path / "runbooks" / "none")


def test_every_question_points_to_a_real_section():
    known = {p.passage_id for p in read_passages(Path("knowledge"))}
    assert {a for q in QUESTIONS for a in q.answers} <= known


def test_retrieval_scoring():
    questions = [Question("one", ("a#leak",)), Question("two", ("a#lock",)), Question("three")]
    answers = {"one": [PASSAGES[0]], "two": [PASSAGES[2], PASSAGES[0]], "three": []}
    scores, _ = measure(answers.get, questions)
    assert (scores["section_top3"], scores["document_top3"]) == (0.5, 1.0)
    assert (scores["section_top1"], scores["empty_when_nothing_helps"]) == (0.5, 1.0)


def test_documents_do_not_contain_eval_answers():
    text = " ".join(p.full_text() for p in read_passages(Path("knowledge"))).lower()
    forbidden = [*FAULTS, *(c.id for c in CASES), *(c.message.lower() for c in CAUSES.values())]
    forbidden += [change.message.lower() for c in CASES for change in c.guilty_changes]
    forbidden += ["8099", "stock recount", "stock-recount", "eur", "exchange rate", "label"]
    forbidden += ["card network", "card-network", "getconn", *FAULT_TYPES]
    found = [f for f in forbidden if re.search(rf"\b{re.escape(f)}\b", text)]
    assert [f for f in found if f != "unknown"] == []  # an ordinary word
