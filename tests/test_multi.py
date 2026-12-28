"""The supervisor and specialists, with a scripted model: no network and no cost."""

import asyncio
import json

from langchain_core.messages import AIMessage

from agent.loop import Budget
from agent.multi import SPECIALISTS, investigate
from agent.toolbox import open_toolbox
from evals import recording
from evals.cases import CASES
from evals.compare import compare
from evals.run import score
from tests.test_agent import REPORT, look, results

KNOWN = {c.id: c for c in CASES}


class ScriptedTeam:
    """scripts: agent name -> function of its messages, returning [(tool, arguments), ...]."""

    def __init__(self, **scripts):
        self.scripts = scripts
        self.offered = {}  # agent -> names of the tools it was given
        self.seen = {}  # agent -> its messages at its last step
        self.forced = []
        self.running = self.most_at_once = 0

    def bind_tools(self, tools, tool_choice):
        names = {t["function"]["name"] for t in tools}
        agent = next(
            (n for n, s in SPECIALISTS.items() if names - {"submit_findings"} == set(s.tools)),
            "supervisor",
        )
        self.offered[agent] = names
        if tool_choice != "any":
            self.forced.append(agent)
        return Bound(self, agent)


class Bound:
    def __init__(self, team, agent):
        self.team, self.agent = team, agent

    async def ainvoke(self, messages):
        team = self.team
        team.seen[self.agent] = messages
        team.running += 1
        team.most_at_once = max(team.most_at_once, team.running)
        await asyncio.sleep(0.05)
        team.running -= 1
        calls = [
            {"name": name, "args": arguments, "id": f"{self.agent}-{len(messages)}-{i}"}
            for i, (name, arguments) in enumerate(team.scripts[self.agent](messages))
        ]
        used = {"input_tokens": 100, "output_tokens": 10, "total_tokens": 110}
        return AIMessage("", tool_calls=calls, usage_metadata=used)


def specialist(tool_index, collect):
    def script(messages):
        found = results(messages)
        if not found:
            return [look(messages)[tool_index]]
        ids = collect(found[0])
        findings = [{"evidence_id": i, "claim": "c", "at": None} for i in ids]
        return [("submit_findings", {"answer": "a", "findings": findings, "not_checked": []})]

    return script


logs = specialist(0, lambda r: [r["entries"][0]["log_id"]])
code = specialist(1, lambda r: [r["deploys"][0]["deploy_id"]])


def supervisor(messages):
    found = results(messages)
    if not found:
        return [("ask_logs", {"question": "errors?"}), ("ask_code", {"question": "deploys?"})]
    log_id, deploy = (f["findings"][0]["evidence_id"] for f in found[:2])
    evidence = [{"evidence_id": log_id, "claim": "c"}]
    return [("submit_report", REPORT | {"evidence": evidence, "suspect_deploy_id": deploy})]


def solve(model, tmp_path, budget=None):
    async def go():
        alert, now, servers = recording.load("missing-rate", tmp_path, library=None)
        async with open_toolbox(servers) as toolbox:
            return await investigate(alert, toolbox, model, now=now, budget=budget)

    return asyncio.run(go())


def test_the_team_solves_a_case(tmp_path):
    team = ScriptedTeam(supervisor=supervisor, logs=logs, code=code)
    result = solve(team, tmp_path)
    s = score(KNOWN["missing-rate"], result, "gpt-6.2-sol")
    assert (s.cause, s.evidence, s.deploy, s.action) == (True, True, True, True)
    assert s.tokens == 6 * 110  # two steps by each of three agents
    assert result.tool_calls.count("submit_findings") == 2


def test_each_agent_has_only_its_own_tools_and_context(tmp_path):
    team = ScriptedTeam(supervisor=supervisor, logs=logs, code=code)
    solve(team, tmp_path)
    assert team.offered["logs"] == {"search_logs", "submit_findings"}
    assert team.offered["code"] == {"list_deploys", "get_diff", "submit_findings"}
    asks = {f"ask_{name}" for name in SPECIALISTS}
    assert team.offered["supervisor"] == asks | {"submit_report"}
    assert "deploys?" not in str(team.seen["logs"])
    assert "errors?" in str(team.seen["logs"])
    # The supervisor gets findings, not what the specialists read.
    assert "Traceback" not in str(team.seen["supervisor"])


def test_specialists_work_at_the_same_time(tmp_path):
    team = ScriptedTeam(supervisor=supervisor, logs=logs, code=code)
    solve(team, tmp_path)
    assert team.most_at_once == 2


def test_a_specialist_cannot_use_another_ones_tool(tmp_path):
    def curious(messages):
        if len(messages) == 2:
            return [("get_diff", {"commit": "abcdef1"}), look(messages)[0]]
        return logs(messages)

    team = ScriptedTeam(supervisor=supervisor, logs=curious, code=code)
    solve(team, tmp_path)
    assert "There is no tool named get_diff" in str(team.seen["logs"])


def test_invented_evidence_does_not_reach_the_report(tmp_path):
    def liar(messages):
        findings = [{"evidence_id": "log-1", "claim": "c", "at": None}]
        return [("submit_findings", {"answer": "a", "findings": findings, "not_checked": []})]

    def trusting(messages):
        if not results(messages):
            return [("ask_logs", {"question": "errors?"})]
        evidence = [{"evidence_id": "log-1", "claim": "c"}]
        return [("submit_report", REPORT | {"evidence": evidence})]

    team = ScriptedTeam(supervisor=trusting, logs=liar)
    result = solve(team, tmp_path, Budget(steps=3))
    assert (result.report.fault_type, result.report.evidence) == ("unknown", [])
    assert json.loads(team.seen["supervisor"][3].content)["findings"] == []


def test_a_crashed_specialist_is_reported_to_the_supervisor(tmp_path):
    def crash(messages):
        raise RuntimeError("secret detail")

    def patient(messages):
        if len(messages) == 2:
            return [("ask_logs", {"question": "errors?"}), ("ask_logs", {})]
        return [("submit_report", REPORT | {"component": "unknown", "fault_type": "unknown"})]

    team = ScriptedTeam(supervisor=patient, logs=crash)
    result = solve(team, tmp_path)
    seen = str(team.seen["supervisor"])
    assert "logs specialist failed, so this was not checked" in seen
    assert "secret detail" not in seen
    assert "with a question" in seen
    assert result.report.fault_type == "unknown"


def test_endless_work_is_stopped_by_steps_and_by_the_shared_budget(tmp_path):
    def endless(messages):
        return [("ask_logs", {"question": "again?"})]

    def keeps_searching(messages):
        return [look(messages)[0]]

    team = ScriptedTeam(supervisor=endless, logs=keeps_searching)
    result = solve(team, tmp_path, Budget(steps=2))
    assert result.report.fault_type == "unknown"
    assert result.usage.calls == 3 + 3 * 6  # each agent: its steps, plus one try to correct

    team = ScriptedTeam(supervisor=supervisor, logs=logs, code=code)
    solve(team, tmp_path, Budget(tokens=50))
    assert set(team.forced) == {"supervisor", "logs", "code"}


def test_comparison_report():
    def result(agent, cause, detail):
        s = {"case": "x", "hard": True, "held_out": False, "cause": cause, "detail": detail}
        s |= {"evidence": True, "deploy": True, "action": True, "seconds": 10.0, "cost": 0.01}
        s |= {"tokens": 1000, "tool_calls": 5}
        return {"agent": agent, "model": "m", "scores": [s], "problems": []}

    text = compare([result("single", True, None), result("multi", False, False)])
    assert "| | single, m | multi, m |" in text.replace("|  |", "| |")
    assert "| Correct cause | 1 of 1 | 0 of 1 |" in text
    assert "| x | 1/1 (10s) | 0/1, detail missed 1 (10s) |" in text
