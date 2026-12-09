"""The board's dispatcher: a card assigned to an online agent wakes it over A2A, and the run's end comes back to the
card. A fake board keeps the board's rules for the intents it sends (board.sql; tests/test_board_postgres.py runs
the real ones), and a fake A2A plays the agent server."""

import asyncio
import copy
import itertools

import pytest

pytest.importorskip("langgraph")

from agent_harness.backend.board_dispatch import ME, Dispatcher, graph  # noqa: E402
from agent_harness.tools.agents import card_context  # noqa: E402

AT = "2026-10-10T12:00:00.000Z"


class TaskNotFoundError(Exception):
    pass


class FakeA2A:
    def __init__(self, online=("estate-ops", "engineering-manager", ME)):
        self.agents = [{"agent_id": a, "tenants": ["estate-internal"]} for a in online]
        self.tasks, self.sent, self.cancelled, self.ids = {}, [], [], itertools.count(1)

    async def online(self, *, fresh=False):
        return copy.deepcopy(self.agents)

    async def send(self, agent_id, text, *, context=None, task=None, data=None, tenant=None, run_metadata=None):
        self.sent.append({"agent": agent_id, "text": text, "context": context, "task": task, "data": data,
                          "run_metadata": run_metadata})
        task = task or f"t{next(self.ids)}"
        self.tasks[task] = {"task": task, "context": context, "state": "working"}
        return dict(self.tasks[task])

    async def task(self, task, *, tenant=None):
        if task not in self.tasks:
            raise TaskNotFoundError(task)
        return dict(self.tasks[task])

    async def cancel(self, task, *, tenant=None):
        self.cancelled.append(task)
        self.tasks.setdefault(task, {"task": task})["state"] = "canceled"


class FakeBoard:
    """The board's rules for what the dispatcher sends: run_issue, set_agents, move_issue, assign_issue."""

    def __init__(self, *issues):
        self.board = {"agents": ["builder"], "people": ["Leo"], "issues": [copy.deepcopy(i) for i in issues]}
        self.changes = []

    def view(self):
        return copy.deepcopy(self.board)

    def issue(self, n):
        return next(i for i in self.board["issues"] if i["id"] == n)

    def change(self, intents, *, actor):
        self.changes.append(list(intents))
        for intent in intents:
            kind = intent["intent"]
            if kind == "set_agents":
                self.board["agents"] = list(intent["agents"])
                continue
            issue = self.issue(intent["id"])
            if kind == "run_issue":
                for key in ("run", "ask"):
                    if key in intent:
                        if intent[key] is None:
                            issue.pop(key, None)
                        else:
                            issue[key] = intent[key]
                            if key == "ask":
                                issue.pop("answer", None)
                if intent.get("note"):
                    issue.setdefault("thread", []).append({"who": intent.get("who") or "board", "text": intent["note"],
                                                           "at": AT})
            elif kind == "move_issue":
                issue["status"] = intent["to"]
                if intent["to"] != "doing":
                    issue.pop("run", None)
                    issue.pop("ask", None)
            elif kind == "assign_issue":
                issue["assignee"] = intent["who"]
                if intent["who"] not in self.board["agents"]:
                    issue.pop("run", None)
        return {"changed": True}


def card(n=41, assignee="estate-ops", status="todo", **more):
    return {"id": n, "project": "ES", "epic": "ES-E1", "title": "Rotate the key", "kind": "chore", "priority": 1,
            "status": status, "assignee": assignee, "description": "The GitHub App key.", "links": [], "thread": [],
            **more}


def clock():
    return AT


def tick(board, a2a):
    return asyncio.run(Dispatcher(board, a2a, clock=clock).tick())


def test_the_boards_agents_are_the_agents_online_and_an_assigned_card_wakes_its_agent():
    board, a2a = FakeBoard(card(), card(42, assignee="Leo"), card(43, status="backlog")), FakeA2A()
    said = tick(board, a2a)
    assert board.board["agents"] == ["estate-ops", "engineering-manager"]          # online, less the dispatcher
    assert said == ["agents: estate-ops, engineering-manager", "#41: woke estate-ops"]
    (sent,) = a2a.sent
    assert sent["agent"] == "estate-ops" and sent["context"] == card_context(41, "estate-ops")
    assert "Card #41" in sent["text"] and "/board/ES/ES-E1/41.md" in sent["text"] and "Rotate the key" in sent["text"]
    assert sent["run_metadata"] == {"board": "dispatch", "card": 41}   # its run's end wakes the dispatcher
    woken = board.issue(41)
    assert woken["status"] == "doing" and woken["run"]["agent"] == "estate-ops" and woken["run"]["task"] == "t1"
    assert woken["run"]["tool"] == "A2A" and woken["thread"][-1]["text"] == "Woke estate-ops over A2A (task t1)."
    assert tick(board, a2a) == [] and len(a2a.sent) == 1                            # working: left alone


def test_a_finished_run_answers_on_the_card_and_moves_it_to_review():
    board, a2a = FakeBoard(card()), FakeA2A()
    tick(board, a2a)
    a2a.tasks["t1"].update(state="completed", answer="Rotated; PR #12.")
    assert tick(board, a2a) == ["#41: estate-ops finished; in review"]
    done = board.issue(41)
    assert done["status"] == "review" and "run" not in done
    assert done["thread"][-1] == {"who": "estate-ops", "text": "Rotated; PR #12.", "at": AT}
    assert tick(board, a2a) == []                                                    # in review: not worked


def test_a_run_waiting_on_an_approval_asks_on_the_card_and_the_answer_resumes_it():
    board, a2a = FakeBoard(card()), FakeA2A()
    tick(board, a2a)
    interrupts = [{"id": "i1", "value": {"action_requests": [{"name": "merge"}, {"name": "deploy"}],
                                         "review_configs": [{"allowed_decisions": ["approve", "edit", "reject"]}]}}]
    a2a.tasks["t1"].update(state="input-required", asks="Merge #12 and deploy?", interrupts=interrupts)
    assert tick(board, a2a) == ["#41: estate-ops asks"]
    asked = board.issue(41)
    assert asked["ask"] == {"q": "Merge #12 and deploy?", "options": ["approve", "reject"]}
    assert asked["run"]["calls"] == 2 and asked["thread"][-1]["who"] == "estate-ops"
    assert tick(board, a2a) == []                                                    # asked once, no answer yet
    board.issue(41).pop("ask")
    board.issue(41)["answer"] = {"question": "Merge #12 and deploy?", "choice": "approve", "by": "Leo",
                                 "at": "2026-10-10T12:05:00.000Z"}
    assert tick(board, a2a) == ["#41: answered estate-ops"]
    assert a2a.sent[-1]["task"] == "t1" and a2a.sent[-1]["data"] == {"decisions": [{"type": "approve"}] * 2}
    assert a2a.sent[-1]["run_metadata"]["board"] == "dispatch"
    assert "asked" not in board.issue(41)["run"] and "ask" not in board.issue(41)


def test_a_plain_question_is_answered_by_a_persons_comment():
    board, a2a = FakeBoard(card()), FakeA2A()
    tick(board, a2a)
    a2a.tasks["t1"].update(state="input-required", asks="Which repository?")
    tick(board, a2a)
    assert board.issue(41)["ask"]["options"] == ["Continue"]
    board.issue(41)["thread"].append({"who": "leo@example.com", "text": "quantlay-infra", "at": "2026-10-10T12:06:00Z"})
    assert tick(board, a2a) == ["#41: answered estate-ops"]
    assert a2a.sent[-1]["data"] == {"resume": "quantlay-infra"}


def test_a_failed_run_goes_back_to_a_person_and_is_not_woken_again():
    board, a2a = FakeBoard(card()), FakeA2A()
    tick(board, a2a)
    a2a.tasks["t1"].update(state="failed", error="no access to the repository")
    assert tick(board, a2a) == ["#41: estate-ops's run failed; back to Leo"]
    back = board.issue(41)
    assert back["assignee"] == "Leo" and "run" not in back
    assert back["thread"][-1]["text"] == "estate-ops's run failed: no access to the repository. Back to Leo."
    assert tick(board, a2a) == [] and len(a2a.sent) == 1


def test_a_paused_card_stops_its_run_and_resuming_wakes_the_agent_on_the_same_conversation():
    board, a2a = FakeBoard(card()), FakeA2A()
    tick(board, a2a)
    board.issue(41)["run"]["paused"] = True                                          # the console's pause_run
    assert tick(board, a2a) == ["#41: paused, estate-ops's run stopped"] and a2a.cancelled == ["t1"]
    assert tick(board, a2a) == []
    board.issue(41)["run"]["paused"] = False
    assert tick(board, a2a) == ["#41: woke estate-ops"]
    assert a2a.sent[-1]["context"] == card_context(41, "estate-ops") and board.issue(41)["run"]["task"] == "t2"
    assert "stopped" not in board.issue(41)["run"]


def test_a_run_the_server_lost_is_woken_again_and_a_card_handed_on_stops_the_first_agent():
    board, a2a = FakeBoard(card()), FakeA2A()
    tick(board, a2a)
    del a2a.tasks["t1"]                                                              # the server restarted
    assert tick(board, a2a) == ["#41: woke estate-ops"] and "stopped before it finished" in a2a.sent[-1]["text"]
    board.issue(41)["assignee"] = "engineering-manager"                              # an agent to an agent: run kept
    assert tick(board, a2a) == ["#41: woke engineering-manager"] and a2a.cancelled == ["t2"]
    assert a2a.sent[-1]["context"] == card_context(41, "engineering-manager")


def test_a_card_for_an_agent_not_online_waits_and_one_cards_trouble_doesnt_stop_the_pass():
    board = FakeBoard(card(assignee="harness-engineer"), card(42))

    class Shaky(FakeA2A):
        async def send(self, agent_id, text, **kwargs):
            if "Card #42" in text:
                raise ConnectionError("refused")
            return await super().send(agent_id, text, **kwargs)
    shaky = Shaky()
    said = tick(board, shaky)
    assert said[-1] == "#42: ConnectionError: refused" and "run" not in board.issue(41) and "run" not in board.issue(42)


def test_the_dispatcher_is_a_graph_agent_protocol_serves():
    assert graph.name == ME and set(graph.nodes) >= {"dispatch"}
