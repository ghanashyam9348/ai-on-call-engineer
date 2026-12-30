"""The recorded incidents that the cloud version shows. No model."""

import json
import uuid
from pathlib import Path

import pytest

import server.recorded
from agent.llm import Usage
from agent.reporting import Result
from agent.schema import Report
from demo_app.publish import recorded_history
from evals.record_demo import FAULTS
from mcp_servers.repo import LocalRepo
from server.changes import propose
from server.recorded import Recordings
from tests.fake_github import FakeGitHub
from tests.test_agent import REPORT
from tests.test_approval import (  # noqa: F401
    ALERT_TOKEN,
    browser,
    database,
    decide,
    postgres,
    running,
    send_alert,
    wait,
)

GUILTY = {
    "amber": "Refresh exchange rates",
    "cedar": "Commit order writes explicitly",
    "ember": "Speed up label reprints",
}


@pytest.fixture(scope="module")
def recordings(tmp_path_factory):
    return Recordings(Path("recordings"), tmp_path_factory.mktemp("recordings"))


@pytest.fixture
def github(tmp_path):
    repo = recorded_history(tmp_path / "shop")
    files = [p for p in repo.rglob("*") if p.is_file() and ".git" not in p.parts]
    return FakeGitHub({p.relative_to(repo).as_posix(): p.read_text("utf-8") for p in files})


def blame(shop: LocalRepo, message: str) -> Report:
    [*_, deploy] = [d for d in shop.deploys() if d.summary == message]
    changes = {"suspect_deploy_id": deploy.deploy_id, "action": "rollback"}
    return Report(**REPORT | changes)


def test_recordings_do_not_say_what_is_wrong(recordings):
    assert set(recordings.alerts) == set(FAULTS)
    assert len({a.title for a in recordings.alerts.values()}) == 1
    for name in recordings.alerts:
        for path in (recordings.unpacked / name).rglob("*"):
            if path.is_file():
                text = path.read_bytes().decode("utf-8", "ignore").lower()
                assert "inject" not in text, path
                assert not [f for f in FAULTS.values() if f in text], path


def test_every_fix_fits_the_code_on_github(recordings, github):
    main = github.files("main")
    for name, message in GUILTY.items():
        shop = recordings.shop(name)
        [file] = propose(blame(shop, message), shop, "inc-1", "me/shop").files
        assert main[file.path] == file.before
        main[file.path] = file.after  # merged, and the next one still fits


@pytest.fixture
def agent(monkeypatch):
    """Stands in for the model and notes what it was given."""
    given = []

    async def investigate(servers, alert, now, on_call):
        given.append((alert, now))
        report = blame(investigate.shop, GUILTY["cedar"])
        return Result(report, Usage(), 1.0, [], {}), {"cost": 0.02}

    monkeypatch.setattr(server.recorded, "investigate_with", investigate)
    monkeypatch.setattr(server.recorded, "open_library", lambda: None)
    investigate.given = given
    return investigate


def test_a_recording_can_go_all_the_way_to_a_pull_request(
    database,  # noqa: F811
    recordings,
    github,
    agent,
):
    agent.shop = recordings.shop("cedar")
    options = {"recordings": recordings, "alert_token": ALERT_TOKEN}
    with running(database, None, None, github, **options) as url, browser(url) as client:
        found = client.get("/api/sources").json()
        assert (found["live"], len(found["recordings"])) == (False, 5)
        assert not [f for f in FAULTS.values() if f in json.dumps(found)]

        body = {"request_id": str(uuid.uuid4()), "title": "ignored", "service": "payments"}
        assert client.post("/api/incidents", json=body).status_code == 409
        assert client.post("/api/incidents", json=body | {"recording": "../x"}).status_code == 404
        assert send_alert(url).status_code == 409
        assert send_alert(url, recording="cedar").json()["new"] is True

        answer = client.post("/api/incidents", json=body | {"recording": "cedar"})
        incident = wait(client, answer.json()["id"], "awaiting_approval")
        assert incident["alert"]["service"] == "orders"
        [listed] = [i for i in client.get("/api/incidents").json() if i["id"] == incident["id"]]
        cause = incident["report"]
        assert [listed[k] for k in ("component", "fault_type")] == [
            cause["component"],
            cause["fault_type"],
        ]
        decide(client, incident)
        wait(client, incident["id"], "opened")
    alert, now = agent.given[0]
    assert alert.fired_at < now
    [pull] = github.pulls
    assert "conn.commit()" not in github.files(pull["head"])["orders/store.py"]
