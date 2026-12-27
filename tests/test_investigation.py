"""Stage 2 check on the running app: the tools alone are enough to find a cause."""

import time
from datetime import UTC, datetime, timedelta

from demo_app.faultctl import FAULTS, current_state, set_fault
from demo_app.load import run
from demo_app.releases import ReleaseHistory
from mcp_servers import observability, repo
from mcp_servers.telemetry_source import LocalTelemetry
from tests.test_mcp_servers import ok


def test_tools_lead_from_symptom_to_deploy(stack, telemetry, tmp_path):
    history = ReleaseHistory(tmp_path)
    logs = observability.build_server(LocalTelemetry(stack.data_dir / "telemetry"))
    deploys = repo.build_server(repo.LocalRepo(tmp_path))

    start = datetime.now(UTC)
    set_fault("payments-missing-rate", True, history, stack.urls)
    count = len(ok(deploys, "list_deploys", **around(start))["deploys"])
    set_fault("payments-missing-rate", True, history, stack.urls)  # no second deploy
    run(stack.urls["orders"], rps=10, seconds=3)
    time.sleep(1.5)

    # From the fault onwards: earlier tests on the same app left other errors just before.
    window = around(start, minutes=0)
    found = ok(logs, "search_logs", **window, min_severity="ERROR")
    assert {g["service"] for g in found["groups"]} == {"orders", "payments"}
    trace = found["entries"][0]["trace_id"]
    one_request = ok(logs, "search_logs", **window, trace_id=trace)
    crash = next(e for e in one_request["entries"] if e["exception"])
    assert crash["service"] == "payments" and "KeyError: 'EUR'" in crash["exception"]

    rate = ok(logs, "query_metrics", service="payments", metric="error_rate", **window)
    assert 0.2 < rate["highest"] < 0.5

    listed = ok(deploys, "list_deploys", **around(start))["deploys"]
    assert len(listed) == count
    assert listed[0]["service"] == "payments"
    diff = ok(deploys, "get_diff", commit=listed[0]["commit"])
    assert '-  "EUR": 0.92' in diff["diff"]

    set_fault("payments-missing-rate", False, history, stack.urls)
    assert not any(current_state(stack.urls).values())

    seen = f"{found}{one_request}{listed}{diff}".lower()
    assert "fault" not in seen
    assert not any(name in seen for name in FAULTS)


def around(moment, minutes=10):
    return {
        "start": (moment - timedelta(minutes=minutes)).isoformat(),
        "end": (moment + timedelta(minutes=2)).isoformat(),
    }
