"""The agent loop and scoring, with a scripted model: no network and no cost."""

import asyncio
import json
import re
import zipfile
from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage

from agent.llm import PRICES, Usage, usage_of
from agent.loop import Budget
from agent.schema import Report
from agent.single import investigate
from agent.toolbox import open_toolbox
from demo_app.faultctl import FAULTS
from demo_app.releases import CAUSES
from evals import edits, recording
from evals.cases import CASES, CHECK
from evals.run import enough, same_causes, score, summary

SUBMIT = "submit_report"
KNOWN = {c.id: c for c in CASES}
REPORT = {
    "summary": "s",
    "component": "payments",
    "fault_type": "missing_reference_data",
    "started_at": None,
    "evidence": [],
    "suspect_deploy_id": None,
    "action": "rollback",
    "action_detail": "d",
    "ruled_out": [],
    "not_checked": [],
}


class ScriptedModel:
    """Each step is a function of the messages so far, returning [(tool, arguments), ...]."""

    def __init__(self, *steps):
        self.steps = list(steps)
        self.choices = []
        self.seen = []

    def bind_tools(self, tools, tool_choice):
        self.choices.append(tool_choice)
        return self

    async def ainvoke(self, messages):
        self.seen = messages
        step = self.steps.pop(0) if len(self.steps) > 1 else self.steps[0]
        calls = [
            {"name": name, "args": arguments, "id": f"{len(messages)}-{i}"}
            for i, (name, arguments) in enumerate(step(messages))
        ]
        used = {"input_tokens": 100, "output_tokens": 10, "total_tokens": 110}
        return AIMessage("", tool_calls=calls, usage_metadata=used)


def solve(model, tmp_path, case="missing-rate", budget=None):
    async def go():
        alert, now, servers = recording.load(case, tmp_path, library=None)
        async with open_toolbox(servers) as toolbox:
            return await investigate(alert, toolbox, model, now=now, budget=budget)

    return asyncio.run(go())


def look(messages):
    now = messages[1].content.split("Current time: ")[1].splitlines()[0]
    day = {"start": now[:10] + "T00:00:00Z", "end": now}
    return [
        ("search_logs", day | {"text": "KeyError", "limit": 1}),
        ("list_deploys", day | {"limit": 1}),
    ]


def results(messages):
    return [json.loads(m.content) for m in messages if m.type == "tool" and m.content[0] == "{"]


def good_report(messages):
    logs, deploys = results(messages)[:2]
    log_id = logs["entries"][0]["log_id"]
    evidence = [{"evidence_id": log_id, "claim": "c"}]
    deploy = deploys["deploys"][0]["deploy_id"]
    return [(SUBMIT, REPORT | {"evidence": evidence, "suspect_deploy_id": deploy})]


def test_a_correct_investigation_scores_full_marks(tmp_path):
    result = solve(ScriptedModel(look, good_report), tmp_path)
    s = score(KNOWN["missing-rate"], result, "gpt-6.2-sol")
    assert (s.cause, s.evidence, s.deploy, s.action) == (True, True, True, True)
    assert result.tool_calls == ["search_logs", "list_deploys", SUBMIT]
    assert s.tokens == 220


def test_wrong_answers_are_marked_wrong(tmp_path):
    result = solve(ScriptedModel(look, good_report), tmp_path)
    s = score(KNOWN["slow-gateway"], result, "gpt-6.2-sol")
    assert (s.cause, s.evidence, s.deploy, s.action) == (False, False, False, False)


def test_invented_evidence_is_sent_back(tmp_path):
    def invented(messages):
        return [(SUBMIT, REPORT | {"evidence": [{"evidence_id": "log-1", "claim": "c"}]})]

    model = ScriptedModel(look, invented, good_report)
    result = solve(model, tmp_path)
    assert any("No tool returned these IDs: log-1" in m.content for m in model.seen)
    assert len(result.report.evidence) == 1


def test_a_model_that_never_finishes_is_stopped(tmp_path):
    model = ScriptedModel(look)
    result = solve(model, tmp_path, budget=Budget(steps=4))
    assert model.choices == ["any", "any", "any", SUBMIT, SUBMIT]
    assert result.report.fault_type == "unknown"


def test_unsupported_claims_become_unknown_when_the_budget_ends(tmp_path):
    def invented(messages):
        return [(SUBMIT, REPORT | {"evidence": [{"evidence_id": "log-1", "claim": "c"}]})]

    result = solve(ScriptedModel(invented), tmp_path, budget=Budget(steps=1))
    assert (result.report.component, result.report.fault_type) == ("unknown", "unknown")
    assert result.report.evidence == []


def test_token_budget_forces_a_report(tmp_path):
    model = ScriptedModel(look, good_report)
    solve(model, tmp_path, budget=Budget(tokens=50))
    assert model.choices == ["any", SUBMIT]


def test_tool_errors_and_unknown_tools_reach_the_model(tmp_path):
    def mistakes(messages):
        return [("search_logs", {"start": "yesterday"}), ("open_pull_request", {})]

    model = ScriptedModel(mistakes, look, good_report)
    result = solve(model, tmp_path)
    errors = [m for m in model.seen if m.type == "tool" and m.status == "error"]
    assert len(errors) == 2
    assert "no tool named open_pull_request" in errors[1].content
    assert result.report.component == "payments"


def test_cost_counts_cached_tokens_once():
    usage = Usage(1, input_tokens=1_000_000, cached_tokens=900_000, output_tokens=100_000)
    assert usage.cost("gpt-6.2-sol") == pytest.approx(0.2 + 0.09 + 1.0)
    assert usage_of([]).cost(next(iter(PRICES))) == 0


def test_crashed_cases_count_as_wrong(tmp_path):
    result = solve(ScriptedModel(look, good_report), tmp_path)
    right = score(KNOWN["missing-rate"], result, "gpt-6.2-sol")
    assert summary([right], ["other: crashed"])["cause_accuracy"] == 0.5


def test_the_pull_request_check_needs_enough_right_causes():
    right, wrong = (SimpleNamespace(cause=c) for c in (True, False))
    assert enough([right] * 9 + [wrong], 9)
    assert not enough([right] * 8 + [wrong] * 2, 9)
    assert not enough([right] * 8, 9)
    assert len(CHECK) == 10
    assert not [c.id for c in CHECK if c.held_out]


def test_report_types_cover_every_case():
    for case in CASES:
        for cause in "|".join(case.causes).split("|"):
            component, fault_type = cause.split("/")
            Report.model_validate(REPORT | {"component": component, "fault_type": fault_type})
        assert set(case.faults) <= set(FAULTS)


def test_every_cause_must_be_found_and_none_added():
    two = ("payments/a", "inventory/b|unknown/b")
    assert same_causes(two, ["inventory/b", "payments/a"])
    assert same_causes(two, ["payments/a", "unknown/b"])
    assert not same_causes(two, ["payments/a"])
    assert not same_causes(two, ["payments/a", "inventory/b", "orders/c"])
    assert not same_causes(("payments/a",), ["payments/a", "orders/c"])


def test_log_edits():
    def log(second, **more):
        return {"timestamp": f"2026-01-01T00:00:{second:02}+00:00", "message": "m"} | more

    logs = [log(0), log(20, exception="LockNotAvailable")]
    noisy = edits.add_noise("payments", logs)
    assert len(noisy) == 2 + 5
    assert all(x in noisy for x in logs)
    assert "Lock" not in json.dumps(edits.make_vague("inventory", logs))
    assert edits.make_vague("orders", logs) == logs


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.id)
def test_recordings_do_not_leak_the_answer(case):
    with zipfile.ZipFile(recording.RECORDINGS / f"{case.id}.zip") as archive:
        text = "".join(archive.read(n).decode() for n in archive.namelist() if n[-1] != "/")
    for secret in [case.id, *FAULTS, "_faults", "held_out", "key_evidence"]:
        assert secret not in text
    assert not re.search(r"[A-Za-z]:\\\\|Users", text), "a local path, which can hold a user name"
    # A guilty deploy must be there to find, and there must be none when the cause is another.
    for change in case.guilty_changes:
        assert change.message in text
    for change in CAUSES.values():
        ordinary = change.message == "Refresh exchange rates"  # also in the older history
        if change not in case.guilty_changes and not ordinary:
            assert change.message not in text
