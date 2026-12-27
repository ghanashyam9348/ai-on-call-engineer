import asyncio
import json
import sys
from datetime import UTC, datetime, timedelta

import pytest
from mcp import Client, StdioServerParameters

from demo_app.releases import CAUSES, ReleaseHistory
from mcp_servers import knowledge, library, observability, repo
from mcp_servers.call import parse
from mcp_servers.telemetry_source import LocalTelemetry

T0 = datetime(2026, 1, 5, 12, 0, tzinfo=UTC)
BOUNDS = [0.1, 1, 5]


def at(seconds):
    return (T0 + timedelta(seconds=seconds)).isoformat()


def window(start=0, end=600):
    return {"start": at(start), "end": at(end)}


def call(server, tool, **arguments):
    async def go():
        async with Client(server, raise_exceptions=True) as client:
            return await client.call_tool(tool, arguments)

    return asyncio.run(go())


def ok(server, tool, **arguments):
    result = call(server, tool, **arguments)
    assert not result.is_error, result.content
    return result.structured_content


def error(server, tool, **arguments):
    result = call(server, tool, **arguments)
    assert result.is_error
    return result.content[0].text


def tool_names(server):
    async def go():
        async with Client(server) as client:
            return {t.name: t for t in (await client.list_tools()).tools}

    return asyncio.run(go())


# --- observability ---


def log(second, service, severity, message, **fields):
    return {
        "log_id": f"{service}-{second}",
        "timestamp": at(second),
        "severity": severity,
        "service": service,
        "message": message,
    } | fields


def requests(second, status, count, buckets, highest):
    return {
        "timestamp": at(second),
        "service": "orders",
        "metric": "http.server.request.duration",
        "unit": "s",
        "attributes": {"http.response.status_code": status},
        "count": count,
        "sum": 1.0,
        "max": highest,
        "bounds": BOUNDS,
        "bucket_counts": buckets,
    }


def gauge(second, metric, value, **attributes):
    return {
        "timestamp": at(second),
        "service": "orders",
        "metric": metric,
        "unit": "",
        "attributes": attributes,
        "value": value,
    }


@pytest.fixture(scope="module")
def telemetry_server(tmp_path_factory):
    root = tmp_path_factory.mktemp("telemetry")
    files = {
        # the older, rotated file comes first in time
        "logs/orders.jsonl.1": [log(10, "orders", "INFO", "request completed", status=201)],
        "logs/orders.jsonl": [
            log(100, "orders", "ERROR", "payments timed out", trace_id="t1", dependency="payments"),
            log(110, "orders", "ERROR", "payments timed out", trace_id="t2"),
            log(120, "orders", "INFO", "x" * 5000, exception="Traceback" + "y" * 5000 + "KeyError"),
        ],
        "logs/payments.jsonl": [log(99, "payments", "WARNING", "slow", trace_id="t1")],
        "logs/inventory.jsonl": [log(5, "inventory", "INFO", f"m{i}") for i in range(60)],
        "metrics/orders.jsonl": [
            requests(10, 201, 100, [100, 0, 0, 0], 0.05),
            requests(70, 201, 90, [90, 0, 0, 0], 0.05),
            requests(75, 504, 10, [0, 0, 10, 0], 3.0),
            gauge(10, "db.client.connection.count", 2, state="used"),
            gauge(10, "db.client.connection.count", 8, state="idle"),
            gauge(20, "db.client.connection.count", 9, state="used"),
        ],
    }
    for name, lines in files.items():
        path = root / name
        path.parent.mkdir(exist_ok=True)
        path.write_text("\n".join(json.dumps(x) for x in lines) + '\n{"half a li', "utf-8")
    return observability.build_server(LocalTelemetry(root))


def test_logs_filter_and_group(telemetry_server):
    found = ok(telemetry_server, "search_logs", **window(), min_severity="WARNING")
    assert found["total_matches"] == 3
    assert [e["log_id"] for e in found["entries"]] == ["payments-99", "orders-100", "orders-110"]
    top = found["groups"][0]
    assert (top["message"], top["count"]) == ("payments timed out", 2)
    assert (top["first_at"], top["last_at"]) == (at(100), at(110))


def test_logs_by_text_trace_order_and_rotated_file(telemetry_server):
    def ids(**arguments):
        entries = ok(telemetry_server, "search_logs", **window(), **arguments)["entries"]
        return [e["log_id"] for e in entries]

    assert ids(text="KEYERROR") == ["orders-120"]
    assert ids(text='"dependency": "payments"') == ["orders-100"]
    assert ids(trace_id="t1") == ["payments-99", "orders-100"]
    assert ids(service="orders", order="newest", limit=1) == ["orders-120"]
    assert ids(service="orders", limit=1) == ["orders-10"]
    assert ids(text="no such thing") == []


def test_log_results_stay_small(telemetry_server):
    found = ok(telemetry_server, "search_logs", **window(), service="inventory", limit=50)
    assert (found["total_matches"], len(found["entries"])) == (60, 50)
    assert (len(found["groups"]), found["groups_omitted"]) == (10, 50)
    long = ok(telemetry_server, "search_logs", **window(), text="KeyError")["entries"][0]
    assert len(long["message"]) < 600
    assert len(long["exception"]) == 800 and long["exception"].endswith("KeyError")


def test_metrics(telemetry_server):
    def values(metric, **more):
        series = ok(
            telemetry_server, "query_metrics", service="orders", metric=metric, **window(0, 180)
        )
        return [p["value"] for p in series["points"]]

    assert values("request_count") == [100, 100, 0]
    assert values("error_rate") == [0, 0.1, None]
    healthy, slow, empty = values("latency_p95_seconds")
    assert healthy < 0.06
    assert slow == 2.0  # halfway through the 1 to 3 second bucket
    assert empty is None
    assert values("db_connections_used") == [9, None, None]


def test_observability_bad_input(telemetry_server):
    def logs(**arguments):
        return error(telemetry_server, "search_logs", **(window() | arguments))

    def metrics(**arguments):
        base = {"service": "orders", "metric": "memory_mb"} | window()
        return error(telemetry_server, "query_metrics", **(base | arguments))

    assert "start must be before end" in logs(start=at(700))
    assert "at most 24 hours" in logs(end=at(200_000))
    assert "timezone" in logs(start="2026-01-05T12:00:00")
    assert "limit" in logs(limit=1000)
    assert "service" in logs(service="../secrets")
    assert "metric" in metrics(metric="cpu")
    assert "step_seconds of at least 10" in metrics(step_seconds=5)


def test_missing_telemetry_is_an_error_not_an_empty_result(tmp_path):
    server = observability.build_server(LocalTelemetry(tmp_path / "gone"))
    message = error(server, "search_logs", **window())
    assert "not checked" in message
    assert str(tmp_path) not in message


# --- repo ---


@pytest.fixture(scope="module")
def history(tmp_path_factory):
    return ReleaseHistory(tmp_path_factory.mktemp("shop"))


@pytest.fixture
def repo_server(history):
    return repo.build_server(repo.LocalRepo(history.repo.parent))


def recent(days=10):
    now = datetime.now(UTC)
    return {
        "start": (now - timedelta(days=days)).isoformat(),
        "end": (now + timedelta(hours=1)).isoformat(),
    }


@pytest.mark.parametrize("fault", CAUSES)
def test_deploy_and_diff_show_the_cause(history, repo_server, fault):
    cause = CAUSES[fault]
    history.before_fault(fault)
    try:
        cause_deploy, harmless = ok(repo_server, "list_deploys", **recent())["deploys"][:2]
        assert (cause_deploy["service"], cause_deploy["summary"]) == (cause.service, cause.message)
        assert harmless["service"] != cause.service
        diff = ok(repo_server, "get_diff", commit=cause_deploy["commit"])
        assert cause.path in diff["diff"]
        assert diff["message"] == cause.message
    finally:
        history.after_fault(fault)
    assert ok(repo_server, "list_deploys", **recent())["deploys"][0]["summary"].startswith("Revert")


@pytest.mark.parametrize("fault", ["payments-slow-gateway", "inventory-lock-contention"])
def test_faults_without_a_deploy_only_get_a_harmless_one(history, repo_server, fault):
    before = ok(repo_server, "list_deploys", **recent())["total_matches"]
    history.before_fault(fault)
    history.after_fault(fault)
    after = ok(repo_server, "list_deploys", **recent())
    assert after["total_matches"] == before + 1
    assert after["deploys"][0]["summary"] == "Tune health check interval"


def test_list_deploys_filters(repo_server):
    found = ok(repo_server, "list_deploys", **recent(), service="payments", limit=1)
    assert len(found["deploys"]) == 1 < found["total_matches"]
    assert found["deploys"][0]["service"] == "payments"


def test_repo_bad_input(repo_server, tmp_path):
    assert "commit" in error(repo_server, "get_diff", commit="--output=pwned")
    assert "commit" in error(repo_server, "get_diff", commit="HEAD")
    assert "No commit" in error(repo_server, "get_diff", commit="deadbeef")
    assert "at most 720 hours" in error(repo_server, "list_deploys", **recent(days=90))
    empty = repo.build_server(repo.LocalRepo(tmp_path))
    assert "was not checked" in error(empty, "list_deploys", **recent())
    assert "was not checked" in error(empty, "get_diff", commit="deadbeef")


def test_long_diff_is_cut(history, repo_server, monkeypatch):
    monkeypatch.setattr(repo, "MAX_DIFF", 50)
    commit = ok(repo_server, "list_deploys", **recent())["deploys"][0]["commit"]
    diff = ok(repo_server, "get_diff", commit=commit)
    assert diff["truncated"] and len(diff["diff"]) == 50


def test_opening_pull_requests_is_disabled(history, repo_server):
    assert set(tool_names(repo_server)) == {"list_deploys", "get_diff"}
    assert "Unknown tool" in error(repo_server, "open_pull_request", approval_id="x")
    writer = repo.build_server(repo.LocalRepo(history.repo.parent), allow_writes=True)
    assert "not available" in error(writer, "open_pull_request", approval_id="x")


# --- knowledge ---


class FakeLibrary:
    def __init__(self, found=()):
        self.found = list(found)

    def search(self, query, limit):
        if query == "down":
            raise OSError("postgresql://secret-host")
        return self.found[:limit]


PASSAGE = library.Passage(passage_id="a#b", document="A", heading="B", text="c")


@pytest.fixture
def knowledge_server():
    return knowledge.build_server(FakeLibrary([PASSAGE] * 4))


def test_search_knowledge(knowledge_server):
    found = ok(knowledge_server, "search_knowledge", query="slow")["passages"]
    assert len(found) == 3
    assert found[0]["passage_id"] == "a#b"
    empty = knowledge.build_server(FakeLibrary())
    assert ok(empty, "search_knowledge", query="slow")["passages"] == []


def test_knowledge_bad_input(knowledge_server):
    assert "query" in error(knowledge_server, "search_knowledge", query="")
    assert "at least one word" in error(knowledge_server, "search_knowledge", query="???")
    assert "limit" in error(knowledge_server, "search_knowledge", query="slow", limit=99)
    message = error(knowledge_server, "search_knowledge", query="down")
    assert "not checked" in message and "secret-host" not in message


# --- all servers ---


def test_every_tool_is_described_and_read_only(telemetry_server, repo_server, knowledge_server):
    for server in (telemetry_server, repo_server, knowledge_server):
        for tool in tool_names(server).values():
            assert len(tool.description) > 40
            assert tool.annotations.read_only_hint


@pytest.mark.parametrize("name", ["observability", "repo", "knowledge"])
def test_servers_run_over_stdio(name):
    process = StdioServerParameters(
        command=sys.executable, args=["-m", f"mcp_servers.{name}"], env={"OPENAI_API_KEY": "unused"}
    )
    assert tool_names(process)


def test_command_line_arguments():
    parsed = parse(["last=2h", "limit=5", "text=a=b"])
    length = datetime.fromisoformat(parsed["end"]) - datetime.fromisoformat(parsed["start"])
    assert (length, parsed["limit"], parsed["text"]) == (timedelta(hours=2), 5, "a=b")
    with pytest.raises(ValueError, match="key=value"):
        parse(["oops"])


def test_one_unreadable_service_is_named(telemetry_server, tmp_path):
    (tmp_path / "logs").mkdir()
    line = json.dumps(log(1, "orders", "ERROR", "boom"))
    (tmp_path / "logs" / "orders.jsonl").write_text(line, "utf-8")
    server = observability.build_server(LocalTelemetry(tmp_path))
    found = ok(server, "search_logs", **window())
    assert (found["total_matches"], found["not_checked"]) == (1, ["inventory", "payments"])
    assert "not checked" in error(server, "search_logs", **window(), service="payments")
    broken = {"service": "orders", "metric": "memory_mb"}
    assert "not checked" in error(server, "query_metrics", **broken, **window())
