"""Nothing reaches GitHub without approval. Real server and Postgres, stand-in GitHub, no model."""

import asyncio
import json
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime

import httpx
import openai
import pgserver
import psycopg
import pytest
import uvicorn
from mcp import Client
from psycopg.conninfo import make_conninfo

from agent.llm import Usage
from agent.reporting import Result
from agent.schema import Report
from demo_app.releases import CAUSES, FILES, ReleaseHistory
from mcp_servers.repo import LocalRepo, PublishError, build_server
from server.accounts import EXECUTOR, WEB, create_accounts, create_tables
from server.api import create_app
from server.changes import CannotPropose, Change, propose
from server.executor import Executor, create_executor_app
from server.github import GitHub
from server.remote import NoExecutor, RemoteExecutor, local_executor
from server.store import Store, open_pool
from server.users import save_user
from server.workflow import explain
from tests.conftest import free_ports
from tests.fake_github import FakeGitHub
from tests.test_agent import REPORT

PASSWORD = "only-for-tests-1234"  # noqa: S105
FAULT = "payments-missing-rate"
EXECUTOR_TOKEN = "only-for-tests-executor-token"  # noqa: S105


@pytest.fixture(scope="module")
def postgres(tmp_path_factory):
    server = pgserver.get_server(tmp_path_factory.mktemp("approval") / "postgres")
    yield server.get_uri()
    pgserver.pg_ctl(["-w", "-m", "fast", "stop"], pgdata=server.pgdata)


@pytest.fixture
def database(postgres):
    url = make_conninfo(postgres, dbname=f"test_{uuid.uuid4().hex}")
    create_accounts(url, {WEB: PASSWORD, EXECUTOR: PASSWORD})
    save_user(url, "sam", PASSWORD)
    return url


def as_account(database, name):
    return make_conninfo(database, user=name, password=PASSWORD)


@pytest.fixture
def history(tmp_path):
    history = ReleaseHistory(tmp_path / "shop")
    history.before_fault(FAULT)
    return history


@pytest.fixture
def shop(history):
    return LocalRepo(history.repo.parent)


@pytest.fixture
def github(history):
    return FakeGitHub({path: history._read(path) for path in FILES})


def report_for(shop, **changes) -> Report:
    deploy = shop.deploys()[-1].deploy_id
    evidence = [{"evidence_id": deploy, "claim": "It removed EUR."}]
    return Report(**(REPORT | {"evidence": evidence, "suspect_deploy_id": deploy} | changes))


class Investigator:
    """Stands in for the agent."""

    def __init__(self, shop, **changes):
        self.report = report_for(shop, **changes)
        self.runs = 0
        self.hold = threading.Event()
        self.hold.set()
        self.crash = False

    async def __call__(self, alert, on_call):
        self.runs += 1
        await on_call("search_logs", {"service": "payments"}, False)
        while not self.hold.is_set():
            await asyncio.sleep(0.02)
        if self.crash:
            raise RuntimeError("secret detail")
        evidence = {e.evidence_id: "what the tool said" for e in self.report.evidence}
        return Result(self.report, Usage(), 1.0, ["search_logs"], evidence), {"cost": 0.02}


@contextmanager
def running(database, investigator, shop, github, **options):
    """The web app and the executor as in the cloud: two servers, each with its own account.

    Leaving the block stops both, as a restart would.
    """
    options = {"set_up": False} | options
    web = as_account(database, WEB)
    if github is None:
        with serving(create_app(web, investigator, shop, "me/shop", NoExecutor(), **options)) as u:
            yield u
        return
    with serving(executor_app(database, github)) as executor_url:
        remote = RemoteExecutor(executor_url, EXECUTOR_TOKEN)
        remote.waits_s = (0, 0)
        with serving(create_app(web, investigator, shop, "me/shop", remote, **options)) as url:
            yield url


def executor_app(database, github, repository="me/shop"):
    client = GitHub("test-token", github.transport)
    client.waits_s = (0, 0)
    return create_executor_app(as_account(database, EXECUTOR), repository, client, EXECUTOR_TOKEN)


@contextmanager
def serving(app):
    port = free_ports(1)[0]
    server = uvicorn.Server(
        uvicorn.Config(app, port=port, log_level="error", timeout_graceful_shutdown=1)
    )
    loop = asyncio.SelectorEventLoop if sys.platform == "win32" else None

    def serve():
        with asyncio.Runner(loop_factory=loop) as runner:
            runner.run(server.serve())

    thread = threading.Thread(target=serve)
    thread.start()
    try:
        while not server.started:
            assert thread.is_alive()
            time.sleep(0.02)
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(20)
        assert not thread.is_alive()


@contextmanager
def browser(url, sign_in=True):
    with httpx.Client(base_url=url, headers={"Origin": url}, timeout=20) as client:
        if sign_in:
            answer = client.post("/api/login", json={"name": "sam", "password": PASSWORD})
            assert answer.status_code == 200
        yield client


def start(client, request_id=None) -> str:
    body = {"request_id": str(request_id or uuid.uuid4()), "title": "orders fail"}
    answer = client.post("/api/incidents", json=body | {"service": "orders"})
    assert answer.status_code == 202
    return answer.json()["id"]


def wait(client, incident_id, *statuses) -> dict:
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        incident = client.get(f"/api/incidents/{incident_id}").json()
        if incident["status"] in statuses:
            return incident
        time.sleep(0.05)
    raise AssertionError(f"still {incident['status']}: {incident['note']}")


def decide(client, incident, decision="approve", digest=None) -> httpx.Response:
    body = {"decision": decision, "digest": digest or incident["change"]["digest"]}
    return client.post(f"/api/incidents/{incident['id']}/decision", json=body)


# --- the exact change ---


def test_the_change_undoes_exactly_the_blamed_deploy(shop, history):
    change = propose(report_for(shop), shop, "inc-1", "me/shop")
    cause = CAUSES[FAULT]
    [file] = change.files
    assert file.path == cause.path
    assert file.before == history._read(cause.path)
    assert file.after == file.before.replace(cause.new, cause.old)
    assert '+  "EUR": 0.92,\n' in change.diff
    assert history._git("status", "--porcelain") == ""


def test_undoing_keeps_later_changes(shop, history):
    report = report_for(shop)
    history.harmless_deploy("payments", datetime.now(UTC))
    change = propose(report, shop, "inc-1", "me/shop")
    assert [f.path for f in change.files] == ["payments/rates.json"]


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"action": "operator_action"}, "not a code change"),
        ({"suspect_deploy_id": None}, "blames no deploy"),
        ({"suspect_deploy_id": "dep-9999"}, "not in the deploy history"),
    ],
)
def test_no_change_is_proposed_without_a_deploy_to_undo(shop, changes, reason):
    with pytest.raises(CannotPropose, match=reason):
        propose(report_for(shop, **changes), shop, "inc-1", "me/shop")


def test_no_change_is_proposed_if_already_undone_or_in_conflict(shop, history):
    report = report_for(shop)
    history.after_fault(FAULT)
    with pytest.raises(CannotPropose, match="already been undone"):
        propose(report, shop, "inc-1", "me/shop")
    path = CAUSES[FAULT].path
    history._write(path, '{\n  "USD": 2.0\n}\n')
    history._commit("Rewrite rates", "Lena Fischer", datetime.now(UTC))
    with pytest.raises(CannotPropose, match="same lines"):
        propose(report, shop, "inc-1", "me/shop")


def test_every_part_of_a_change_is_covered_by_its_digest(shop):
    change = propose(report_for(shop), shop, "inc-1", "me/shop")
    digests = {change.digest}
    for field in ("repository", "base", "branch", "title", "body"):
        digests.add(change.model_copy(update={field: "other"}).digest)
    for field in ("path", "before", "after"):
        file = change.files[0].model_copy(update={field: "other"})
        digests.add(change.model_copy(update={"files": [file]}).digest)
    assert len(digests) == 9


def test_model_text_cannot_escape_its_block_in_the_pull_request(shop):
    report = report_for(shop, summary="x\n```\n@everyone [click](http://evil)")
    body = propose(report, shop, "inc-1", "me/shop").body
    assert body.count("```") == 2


# --- approval ---


def test_an_approved_change_and_nothing_else_reaches_github(database, shop, github):
    main_before = github.files("main")
    with running(database, Investigator(shop), shop, github) as url, browser(url) as client:
        incident = wait(client, start(client), "awaiting_approval")
        assert incident["report"]["fault_type"] == "missing_reference_data"
        assert "what the tool said" in incident["evidence"].values()
        time.sleep(0.5)
        assert github.writes == []

        assert decide(client, incident).status_code == 202
        incident = wait(client, incident["id"], "opened")
    assert incident["pull_request_url"] == "https://github.com/me/shop/pull/1"
    assert incident["decision"]["user_name"] == "sam"
    [pull] = github.pulls
    assert (pull["title"], pull["body"]) == (
        incident["change"]["title"],
        incident["change"]["body"],
    )
    cause = CAUSES[FAULT]
    fixed = main_before | {cause.path: main_before[cause.path].replace(cause.new, cause.old)}
    assert github.files(pull["head"]) == fixed
    assert github.files("main") == main_before


def test_a_rejected_change_never_reaches_github(database, shop, github):
    with running(database, Investigator(shop), shop, github) as url, browser(url) as client:
        incident = wait(client, start(client), "awaiting_approval")
        assert decide(client, incident, "reject").status_code == 202
        wait(client, incident["id"], "rejected")
        assert decide(client, incident).status_code == 409
        client.post(f"/api/incidents/{incident['id']}/retry")
        time.sleep(0.5)
    with running(database, Investigator(shop), shop, github) as url, browser(url) as client:
        time.sleep(0.5)
        assert client.get(f"/api/incidents/{incident['id']}").json()["status"] == "rejected"
    assert github.writes == []


def test_a_report_without_a_code_change_ends_with_advice(database, shop, github):
    investigator = Investigator(shop, action="operator_action")
    with running(database, investigator, shop, github) as url, browser(url) as client:
        incident = wait(client, start(client), "closed")
        assert "a person has to do it" in incident["note"]
        assert decide(client, incident, digest="0" * 64).status_code == 409
    assert github.writes == []


def test_double_clicking_approve_opens_one_pull_request(database, shop, github):
    github.delay_s = 0.05
    with running(database, Investigator(shop), shop, github) as url, browser(url) as client:
        incident = wait(client, start(client), "awaiting_approval")
        with ThreadPoolExecutor(8) as pool:
            answers = list(pool.map(lambda _: decide(client, incident).status_code, range(8)))
        assert answers == [202] * 8
        wait(client, incident["id"], "opened")
        decide(client, incident)
        time.sleep(0.5)
    assert len(github.pulls) == 1
    assert [w[1] for w in github.writes] == ["git/trees", "git/commits", "git/refs", "pulls"]


def test_the_write_tool_opens_one_pull_request_even_if_called_at_once(database, shop, github):
    """Two servers, or a restart at a bad moment, could call it twice for one approval."""
    github.delay_s = 0.05
    change = propose(report_for(shop), shop, "inc-1", "me/shop")
    approval = str(uuid.uuid4())
    add_approval(database, "inc-1", approval, change, change.digest)

    results = call_write_tool(database, shop, github, approval, times=4)
    assert len(github.pulls) == 1
    assert {r.content[0].text for r in results} == {github.pulls[0]["html_url"]}


# --- restarts ---


def test_restart_while_waiting_for_approval(database, shop, github):
    investigator = Investigator(shop)
    with running(database, investigator, shop, github) as url, browser(url) as client:
        incident = wait(client, start(client), "awaiting_approval")
    with running(database, investigator, shop, github) as url, browser(url) as client:
        time.sleep(0.5)
        assert github.writes == []
        again = wait(client, incident["id"], "awaiting_approval")
        assert again["change"] == incident["change"]
        decide(client, again)
        wait(client, incident["id"], "opened")
    assert (investigator.runs, len(github.pulls)) == (1, 1)


def test_restart_between_the_approval_and_the_pull_request(database, shop, github):
    with running(database, Investigator(shop), shop, github) as url, browser(url) as client:
        incident = wait(client, start(client), "awaiting_approval")
        incident_id, digest = incident["id"], incident["change"]["digest"]

    async def approve_only():  # the server stopped right after saving the click
        async with open_pool(database) as pool:
            assert await Store(pool).decide(incident_id, True, digest, "sam")

    run(approve_only())
    assert github.writes == []
    with running(database, Investigator(shop), shop, github) as url, browser(url) as client:
        wait(client, incident_id, "opened")
    assert len(github.pulls) == 1


def test_restart_during_the_investigation(database, shop, github):
    investigator = Investigator(shop)
    investigator.hold.clear()
    with running(database, investigator, shop, github) as url, browser(url) as client:
        incident_id = start(client)
        while not investigator.runs:
            time.sleep(0.02)
    investigator.hold.set()
    with running(database, investigator, shop, github) as url, browser(url) as client:
        wait(client, incident_id, "awaiting_approval")
    assert investigator.runs == 2


# --- failures ---


def test_a_failed_pull_request_can_be_tried_again(database, shop, github):
    github.fail = {("POST", "pulls"): None}
    with running(database, Investigator(shop), shop, github) as url, browser(url) as client:
        incident = wait(client, start(client), "awaiting_approval")
        decide(client, incident)
        failed = wait(client, incident["id"], "failed")
        assert failed["note"] == "GitHub could not be reached."
        github.fail = {}
        client.post(f"/api/incidents/{incident['id']}/retry")
        wait(client, incident["id"], "opened")
    assert len(github.pulls) == 1
    assert set(github.branches) == {"main", github.pulls[0]["head"]}


def test_nothing_is_sent_if_the_code_on_github_is_different(database, shop, github):
    github.files("main")["payments/rates.json"] = "{}\n"
    with running(database, Investigator(shop), shop, github) as url, browser(url) as client:
        incident = wait(client, start(client), "awaiting_approval")
        decide(client, incident)
        assert "not the version that was reviewed" in wait(client, incident["id"], "failed")["note"]
    assert github.writes == []


def test_a_fix_that_github_already_has_is_not_sent_again(database, shop, github):
    """As after merging the pull request of an earlier incident with the same cause."""
    cause = CAUSES[FAULT]
    rates = github.files("main")
    rates[cause.path] = rates[cause.path].replace(cause.new, cause.old)
    with running(database, Investigator(shop), shop, github) as url, browser(url) as client:
        incident = wait(client, start(client), "awaiting_approval")
        decide(client, incident)
        assert "already has this fix" in wait(client, incident["id"], "failed")["note"]
    assert github.writes == []


def test_without_a_token_nothing_is_sent_and_the_reason_is_shown(database, shop):
    with running(database, Investigator(shop), shop, None) as url, browser(url) as client:
        incident = wait(client, start(client), "awaiting_approval")
        decide(client, incident)
        assert "GITHUB_TOKEN" in wait(client, incident["id"], "failed")["note"]


def test_a_crashed_investigation_can_be_tried_again(database, shop, github):
    investigator = Investigator(shop)
    investigator.crash = True
    with running(database, investigator, shop, github) as url, browser(url) as client:
        incident_id = start(client)
        assert "secret" not in wait(client, incident_id, "failed")["note"]
        investigator.crash = False
        client.post(f"/api/incidents/{incident_id}/retry")
        wait(client, incident_id, "awaiting_approval")


# --- tampering ---


def test_only_the_change_on_the_screen_can_be_approved(database, shop, github):
    with running(database, Investigator(shop), shop, github) as url, browser(url) as client:
        incident = wait(client, start(client), "awaiting_approval")
        assert decide(client, incident, digest="0" * 64).status_code == 409
        change_stored_files(database, incident["id"])
        answer = decide(client, incident)
        assert (answer.status_code, "Reload" in answer.text) == (409, True)
    assert github.writes == []


def test_a_change_altered_after_approval_is_not_sent(database, shop, github):
    github.fail = {("GET", "pulls"): 500}
    with running(database, Investigator(shop), shop, github) as url, browser(url) as client:
        incident = wait(client, start(client), "awaiting_approval")
        decide(client, incident)
        wait(client, incident["id"], "failed")
        change_stored_files(database, incident["id"])
        github.fail = {}
        client.post(f"/api/incidents/{incident['id']}/retry")
        assert "not the one that was approved" in wait(client, incident["id"], "failed")["note"]
    assert github.writes == []


def test_the_write_tool_needs_a_real_approval(database, shop, github):
    change = propose(report_for(shop), shop, "inc-1", "me/shop")
    rejected = str(uuid.uuid4())
    add_approval(database, "inc-1", rejected, change, change.digest, approved=False)
    for approval in ("inc-1", str(uuid.uuid4()), rejected):
        [result] = call_write_tool(database, shop, github, approval)
        assert result.is_error
        assert "no such approval" in result.content[0].text
    assert github.writes == []


def test_the_audit_log_and_decisions_cannot_be_edited(database, shop, github):
    with running(database, Investigator(shop), shop, github) as url, browser(url) as client:
        incident = wait(client, start(client), "awaiting_approval")
        decide(client, incident, "reject")
    with psycopg.connect(database, autocommit=True) as conn:
        kinds = [k for (k,) in conn.execute("SELECT kind FROM events ORDER BY id").fetchall()]
        assert kinds == ["started", "attempt", "tool", "report", "status", "decision"]
        for table in ("events", "decisions"):
            with pytest.raises(psycopg.errors.RaiseException, match="append-only"):
                conn.execute(f"DELETE FROM {table}")  # noqa: S608


def test_neither_program_can_do_the_work_of_the_other(database, shop, github):
    """What a stolen password of the web app or the executor is good for."""
    change = propose(report_for(shop), shop, "inc-1", "me/shop")
    add_approval(database, "inc-1", str(uuid.uuid4()), change, change.digest)
    forbidden = {
        WEB: [
            "UPDATE incidents SET pull_request_url = 'https://evil.example'",
            "UPDATE incidents SET created_by = 'other'",
            "UPDATE decisions SET approved = true",
            "DELETE FROM events",
            "ALTER TABLE events DISABLE TRIGGER ALL",
            "DROP TABLE decisions",
            "INSERT INTO users VALUES ('eve', 'x')",
            "CREATE TABLE extra (x int)",
        ],
        EXECUTOR: [
            "SELECT * FROM users",
            "SELECT * FROM sessions",
            "SELECT report FROM incidents",
            "UPDATE incidents SET change = '{}'",
            "INSERT INTO decisions VALUES ('inc-1', gen_random_uuid(), true, 'x', 'eve')",
            "INSERT INTO events (incident_id, kind, data) VALUES ('inc-1', 'x', '{}')",
        ],
    }
    for account, statements in forbidden.items():
        with psycopg.connect(as_account(database, account), autocommit=True) as conn:
            for statement in statements:
                with pytest.raises(psycopg.errors.InsufficientPrivilege):
                    conn.execute(statement)


def test_the_executor_needs_its_token_and_a_change_for_its_repository(database, shop, github):
    change = propose(report_for(shop), shop, "inc-1", "me/shop")
    approval = str(uuid.uuid4())
    add_approval(database, "inc-1", approval, change, change.digest)
    good = {"Authorization": f"Bearer {EXECUTOR_TOKEN}"}
    with serving(executor_app(database, github)) as url:
        body = {"approval_id": approval}
        for headers in ({}, {"Authorization": "Bearer wrong"}):
            answer = httpx.post(f"{url}/pull-requests", json=body, headers=headers)
            assert answer.status_code == 401
        assert httpx.get(f"{url}/health").json() == {"ok": True}
    with serving(executor_app(database, github, "me/other")) as url:
        answer = httpx.post(f"{url}/pull-requests", json=body, headers=good)
        assert (answer.status_code, "another repository" in answer.text) == (409, True)
    assert github.writes == []


def test_an_executor_that_is_waking_up_is_asked_again():
    answers = [
        httpx.Response(502),
        httpx.Response(200, text="<html>Starting</html>"),
        httpx.Response(200, json={"url": "https://github.com/me/shop/pull/1"}),
    ]
    remote = RemoteExecutor(
        "http://executor.test", "t", httpx.MockTransport(lambda _: answers.pop(0))
    )
    remote.waits_s = (0, 0, 0)
    assert run(remote.open_pull_request("a")).endswith("/pull/1")


def test_on_a_pc_the_executor_starts_and_stops_with_the_web_app(database):
    with local_executor(database, "me/shop", "github-token") as remote:
        remote.waits_s = (1,) * 20
        with pytest.raises(PublishError, match="no such approval"):
            run(remote.open_pull_request(str(uuid.uuid4())))
        health = f"{remote._url}/health"
        assert httpx.get(health).status_code == 200
    with pytest.raises(httpx.ConnectError):
        httpx.get(health)


def test_connections_that_the_database_dropped_are_replaced(database, shop, github):
    """As after a free database has slept."""
    with running(database, Investigator(shop), shop, github) as url, browser(url) as client:
        incident = wait(client, start(client), "awaiting_approval")
        with psycopg.connect(database, autocommit=True) as conn:
            conn.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE usename IN (%s, %s)",
                (WEB, EXECUTOR),
            )
        assert decide(client, incident).status_code == 202
        wait(client, incident["id"], "opened")


# --- the web API ---


def test_in_the_cloud_the_cookie_is_only_sent_over_https(database, shop, github):
    options = {"allowed_hosts": ("127.0.0.1", "oncall.example")}
    with running(database, Investigator(shop), shop, github, **options) as url:
        for host, secure in (("127.0.0.1", False), ("oncall.example", True)):
            headers = {"Host": host, "Origin": f"https://{host}"}
            login = {"name": "sam", "password": PASSWORD}
            answer = httpx.post(f"{url}/api/login", json=login, headers=headers)
            assert ("Secure" in answer.headers["set-cookie"]) == secure
        assert httpx.get(f"{url}/api/health").json() == {"ok": True}


def test_the_stream_ends_when_the_server_has_nothing_left_to_do(database, shop, github):
    with running(database, Investigator(shop), shop, github) as url, browser(url) as client:
        incident = wait(client, start(client), "awaiting_approval")
        path = f"/api/incidents/{incident['id']}/events"
        assert "event: end" in client.get(path).text
        decide(client, incident)
        assert '"opened"' in client.get(path).text


def test_everything_needs_a_session(database, shop, github):
    with running(database, Investigator(shop), shop, github) as url:
        with browser(url) as client:
            incident = wait(client, start(client), "awaiting_approval")
        path = f"/api/incidents/{incident['id']}"
        with browser(url, sign_in=False) as stranger:
            for get in ("/api/me", "/api/incidents", path, f"{path}/events"):
                assert stranger.get(get).status_code == 401
            assert decide(stranger, incident).status_code == 401
            assert stranger.post(f"{path}/retry").status_code == 401
            assert stranger.post("/api/incidents", json={}).status_code == 401
            stranger.cookies.set("session", "made-up")
            assert decide(stranger, incident).status_code == 401
    assert github.writes == []


def test_signing_out_ends_the_session(database, shop, github):
    with running(database, Investigator(shop), shop, github) as url, browser(url) as client:
        token = client.cookies["session"]
        client.post("/api/logout")
        client.cookies.set("session", token)
        assert client.get("/api/me").status_code == 401


def test_other_sites_cannot_use_the_session(database, shop, github):
    with running(database, Investigator(shop), shop, github) as url, browser(url) as client:
        incident = wait(client, start(client), "awaiting_approval")
        for origin in ("http://evil.example", "null", ""):
            client.headers["Origin"] = origin
            assert decide(client, incident).status_code == 403
        assert client.get("/api/me", headers={"Host": "evil.example"}).status_code == 400
        answer = client.get("/api/me")
        assert "frame-ancestors 'none'" in answer.headers["content-security-policy"]
    assert github.writes == []


def test_guessing_passwords_is_stopped(database, shop, github):
    with running(database, Investigator(shop), shop, github) as url:
        with browser(url, sign_in=False) as client:
            for name in ("sam", "nobody"):
                codes = [
                    client.post("/api/login", json={"name": name, "password": p}).status_code
                    for p in ("a", "b", "c", "d", "e", PASSWORD)
                ]
                assert codes == [401] * 5 + [429]


def test_starting_twice_starts_one_investigation(database, shop, github):
    investigator = Investigator(shop)
    with running(database, investigator, shop, github) as url, browser(url) as client:
        request_id = uuid.uuid4()
        assert start(client, request_id) == start(client, request_id)
        wait(client, start(client, request_id), "awaiting_approval")
    assert investigator.runs == 1


def test_steps_are_streamed_and_can_be_picked_up_again(database, shop, github):
    def read(client, path, count, **headers):
        found = []
        with client.stream("GET", path, headers=headers) as answer:
            for line in answer.iter_lines():
                if line.startswith("data: "):
                    found.append(json.loads(line[6:]))
                elif line.startswith("id: "):
                    found.append(line[4:])
                if len(found) == 2 * count:
                    return found[::2], found[1::2]

    with running(database, Investigator(shop), shop, github) as url, browser(url) as client:
        path = f"/api/incidents/{start(client)}/events"
        ids, events = read(client, path, 5)
        kinds = ["started", "attempt", "tool", "report", "status"]
        assert [e["kind"] for e in events] == kinds
        assert events[2]["arguments"] == {"service": "payments"}
        _, rest = read(client, path, 2, **{"Last-Event-ID": ids[2]})
        assert [e["kind"] for e in rest] == ["report", "status"]


# --- alerts, limits and retries ---

ALERT_TOKEN = "only-for-tests-alert-token"  # noqa: S105
ALERT = {"id": "a-1", "title": "orders fail", "service": "orders"}


def send_alert(url, token=ALERT_TOKEN, **changes) -> httpx.Response:
    body = ALERT | {"fired_at": datetime.now(UTC).isoformat()} | changes
    return httpx.post(f"{url}/api/alerts", json=body, headers={"Authorization": f"Bearer {token}"})


def test_one_alert_starts_one_investigation(database, shop, github):
    investigator = Investigator(shop)
    options = {"alert_token": ALERT_TOKEN}
    with running(database, investigator, shop, github, **options) as url, browser(url) as client:
        with ThreadPoolExecutor(8) as pool:
            answers = [a.json() for a in pool.map(lambda _: send_alert(url), range(8))]
        assert len({a["id"] for a in answers}) == 1
        assert sum(a["new"] for a in answers) == 1
        wait(client, answers[0]["id"], "awaiting_approval")
        assert send_alert(url, title="orders fail again").json()["new"] is False
        assert send_alert(url, id="a-2").json()["new"] is True
    with running(database, investigator, shop, github, **options) as url:
        assert send_alert(url).json()["new"] is False
    assert investigator.runs == 2
    assert github.writes == []


def test_alerts_need_the_token_and_the_token_opens_nothing_else(database, shop, github):
    with running(database, Investigator(shop), shop, github, alert_token=ALERT_TOKEN) as url:
        assert send_alert(url, token="wrong").status_code == 401  # noqa: S106
        headers = {"Authorization": f"Bearer {ALERT_TOKEN}"}
        assert httpx.get(f"{url}/api/incidents", headers=headers).status_code == 401
    with running(database, Investigator(shop), shop, github) as url:
        assert send_alert(url).status_code == 404


def test_the_daily_limit_covers_alerts_people_and_retries(database, shop, github):
    investigator = Investigator(shop)
    investigator.crash = True
    options = {"alert_token": ALERT_TOKEN, "daily_limit": 2}
    with running(database, investigator, shop, github, **options) as url, browser(url) as client:
        incident_id = send_alert(url).json()["id"]
        wait(client, incident_id, "failed")
        client.post(f"/api/incidents/{incident_id}/retry")
        while investigator.runs < 2:
            time.sleep(0.02)
        wait(client, incident_id, "failed")
        client.post(f"/api/incidents/{incident_id}/retry")
        time.sleep(0.5)
        assert "limit of 2" in wait(client, incident_id, "failed")["note"]
        assert send_alert(url, id="a-2").status_code == 429
        body = {"request_id": str(uuid.uuid4()), "title": "orders fail", "service": "orders"}
        assert client.post("/api/incidents", json=body).status_code == 429
        assert send_alert(url).status_code == 202  # known already, so it costs nothing
    assert investigator.runs == 2


def test_only_a_few_investigations_run_at_once(database, shop, github):
    investigator = Investigator(shop)
    investigator.hold.clear()
    with running(database, investigator, shop, github) as url, browser(url) as client:
        ids = [start(client) for _ in range(5)]
        time.sleep(1)
        assert investigator.runs == 3
        investigator.hold.set()
        for incident_id in ids:
            wait(client, incident_id, "awaiting_approval")
    assert investigator.runs == 5


def test_an_investigation_that_hangs_is_stopped(database, shop, github, monkeypatch):
    monkeypatch.setattr("server.workflow.LONGEST_S", 0.3)
    investigator = Investigator(shop)
    investigator.hold.clear()
    with running(database, investigator, shop, github) as url, browser(url) as client:
        assert "too long" in wait(client, start(client), "failed")["note"]


@pytest.mark.parametrize(
    ("status", "code", "told"),
    [
        (429, "credit_balance_exhausted", "no credit left"),
        (401, "invalid_api_key", "OPENAI_API_KEY"),
        (500, None, "Try again in a minute"),
    ],
)
def test_openai_failures_are_explained(status, code, told):
    answer = httpx.Response(status, request=httpx.Request("POST", "http://openai.example"))
    kinds = {429: openai.RateLimitError, 401: openai.AuthenticationError}
    error = kinds.get(status, openai.InternalServerError)("secret", response=answer, body=None)
    error.code = code
    for _ in range(3):  # as the tool connections deliver it
        error = ExceptionGroup("unhandled errors in a TaskGroup", [error])
    note = explain(error, "inc-1")
    assert told in note
    assert "secret" not in note


def test_a_short_github_outage_is_not_noticed(database, shop, github):
    github.fail = {("POST", "git/commits"): 502}
    github.recover_after = 2
    with running(database, Investigator(shop), shop, github) as url, browser(url) as client:
        incident = wait(client, start(client), "awaiting_approval")
        decide(client, incident)
        wait(client, incident["id"], "opened")
    assert len(github.pulls) == 1


# --- helpers ---


def run(coroutine):
    loop = asyncio.SelectorEventLoop if sys.platform == "win32" else None
    with asyncio.Runner(loop_factory=loop) as runner:
        return runner.run(coroutine)


def call_write_tool(database, shop, github, approval, times=1):
    async def go():
        async with open_pool(database) as pool:
            executor = Executor(pool, "me/shop", GitHub("test-token", github.transport))
            async with Client(build_server(shop, executor)) as client:
                arguments = {"approval_id": approval}
                calls = (client.call_tool("open_pull_request", arguments) for _ in range(times))
                return await asyncio.gather(*calls)

    return run(go())


def add_approval(database, incident_id, approval, change: Change, digest, approved=True):
    create_tables(database)
    with psycopg.connect(database) as conn:
        conn.execute(
            "INSERT INTO incidents (id, alert, status, created_by, change) "
            "VALUES (%s, '{}', 'opening', 'sam', %s)",
            (incident_id, change.model_dump_json()),
        )
        conn.execute(
            "INSERT INTO decisions VALUES (%s, %s, %s, %s, 'sam')",
            (incident_id, approval, approved, digest),
        )


def change_stored_files(database, incident_id):
    with psycopg.connect(database) as conn:
        conn.execute(
            "UPDATE incidents SET change = jsonb_set(change, '{files,0,after}', '\"evil\"') "
            "WHERE id = %s",
            (incident_id,),
        )
