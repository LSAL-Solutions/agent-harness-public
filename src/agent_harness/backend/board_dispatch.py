"""The board's dispatcher: a card assigned to an agent wakes that agent over A2A, and its answer comes back to the card.

agent-protocol serves it as a graph (`APS_AGENTS`: `agent_harness.backend.board_dispatch:graph`, the agent
`board-dispatch`): no model, one pass over the board each time. It runs when something changes, from the server's
events (JetStream), never on a clock: the board announces each change (`work._announce`: `board.changed`; a
restart's `board.listening` isn't one), and each run it starts carries `RUN_METADATA`, so that run's end
(`runs.<status>`, in whatever tenant it ran) wakes it too (docs/BOARD.md).

1. **The board's agents are the agents online** (the agent server's A2A card, `tools.agents`), so the console offers
   whoever is there now. When the card can't be read, the pass changes nothing.
2. **An open card (todo or doing) assigned to an online agent** that has no run of that agent on it wakes the agent:
   a message with the card, on the card's own conversation (`tools.agents.card_context`), so a later wake for the
   same card picks up where it left off. The card shows the run (`run`) and moves to doing.
3. **Each run on a card is followed:**
   - done: its answer goes in the card's thread, as the agent, and the card moves to review;
   - waiting for a person: its question becomes the card's `ask`, with approve and reject as the options when it
     waits on an approval; the console's answer, or for a question a person's comment after it, resumes the run;
   - failed: the card goes back to the board's first person, with why;
   - paused in the console: the run is cancelled; unpaused, the agent is woken again on the same conversation;
   - unknown to the server (it restarted), or stopped: the agent is woken again on the same conversation.

A card moved off doing, reassigned or taken over drops its run (the board's rules), and the pass leaves it.
"""

import asyncio
import os
from datetime import UTC, datetime

from agent_harness.backend.board_files import issue_path, render_issue
from agent_harness.tools.agents import card_context, tenant_for

ME = "board-dispatch"
TOOL = "A2A"            # the run's `tool`, as the console shows it
WORKED = ("todo", "doing")
FOLLOWED = ("submitted", "working")
DECISIONS = ("approve", "reject")


def run_metadata(n):
    """What a run the dispatcher starts carries, for its end to wake the dispatcher (`metadata.board` = `dispatch`)."""
    return {"board": "dispatch", "card": n}


def now():
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def brief(issue, agent_id):
    """What a woken agent is asked: the card, and what to do with it."""
    return (f"Card #{issue['id']} on the estate console's Work board is assigned to you ({agent_id}). Do the work it "
            "asks for. Answer with what you did, what you found, and the links (branch, pull request, run): your answer "
            "goes in the card's thread and the card moves to review. If you have the board at /board/, the card is "
            f"/board{issue_path(issue)}; record your progress there as you go. If you need a person's decision, ask it "
            "and wait.\n\n" + render_issue(issue))


def options(interrupts):
    """The answers a waiting run's question takes on the card: the approval decisions it allows, else Continue."""
    allowed = [d for i in interrupts for c in (i.get("value") or {}).get("review_configs", [])
               for d in c.get("allowed_decisions", []) if d in DECISIONS]
    return list(dict.fromkeys(allowed)) or ["Continue"]


def calls(interrupts):
    """How many tool calls a waiting run asks about: one decision answers each."""
    return sum(len((i.get("value") or {}).get("action_requests", [])) or 1 for i in interrupts) or 1


def later(at, since):
    return bool(at) and bool(since) and str(at) > str(since)


class Dispatcher:
    """One pass over `board` (`backend.board.Board`) with `a2a` (`tools.agents.A2A`), as the run's tenant."""

    def __init__(self, board, a2a, *, me=ME, clock=now):
        self.board, self.a2a, self.me, self.clock = board, a2a, me, clock

    async def _change(self, intents):
        if intents:
            await asyncio.to_thread(self.board.change, intents, actor="board")

    async def tick(self):
        """One pass: what it did, a line each."""
        online = [a["agent_id"] for a in await self.a2a.online(fresh=True) if a["agent_id"] != self.me]
        view = await asyncio.to_thread(self.board.view)
        done = []
        if list(view.get("agents") or []) != online:
            await self._change([{"intent": "set_agents", "agents": online}])
            done.append(f"agents: {', '.join(online) or 'none online'}")
        person = (view.get("people") or ["unassigned"])[0]
        for issue in view.get("issues", []):
            try:
                said = await self.follow(issue, set(online), person)
            except Exception as exc:  # one card's trouble never stops the pass
                said = f"#{issue.get('id')}: {type(exc).__name__}: {exc}"
            if said:
                done.append(said)
        return done

    async def follow(self, issue, online, person):
        n, who, status = issue["id"], issue.get("assignee"), issue.get("status")
        run = issue.get("run") if isinstance(issue.get("run"), dict) and issue["run"].get("tool") == TOOL else None
        if status not in WORKED or who not in online:
            return None
        if run is None or run.get("agent") != who:
            if run is not None:   # handed from one agent to another: the first one stops
                await self._cancel(run)
            return await self.wake(issue, who, brief(issue, who))
        if run.get("paused"):
            if not run.get("stopped"):
                await self._cancel(run)
                await self._change([{"intent": "run_issue", "id": n, "run": {**run, "stopped": True},
                                     "note": f"Stopped {who}'s run while the card is paused."}])
                return f"#{n}: paused, {who}'s run stopped"
            return None
        if run.get("stopped"):
            return await self.wake(issue, who, f"Card #{n} was paused and is resumed: continue where you left off.\n\n"
                                   + render_issue(issue), resumed=True)
        try:
            task = await self.a2a.task(run["task"], tenant=await tenant_for(self.a2a, who))
        except Exception as exc:
            if type(exc).__name__ != "TaskNotFoundError":
                raise
            return await self.wake(issue, who, f"Your run on card #{n} stopped before it finished: continue where you "
                                   "left off.\n\n" + render_issue(issue), resumed=True)
        state = task["state"]
        if state in FOLLOWED:
            return None
        if state == "completed":
            await self._change([{"intent": "run_issue", "id": n, "run": None, "who": who,
                                 "note": task.get("answer") or "Done."},
                                {"intent": "move_issue", "id": n, "to": "review"}])
            return f"#{n}: {who} finished; in review"
        if state in ("input-required", "auth-required"):
            return await self.ask(issue, run, task)
        if state == "canceled" and not run.get("stopped"):
            return await self.wake(issue, who, f"Your run on card #{n} was cancelled: continue where you left off.\n\n"
                                   + render_issue(issue), resumed=True)
        await self._change([{"intent": "run_issue", "id": n, "run": None,
                             "note": f"{who}'s run failed: {task.get('error') or state}. Back to {person}."},
                            {"intent": "assign_issue", "id": n, "who": person}])
        return f"#{n}: {who}'s run failed; back to {person}"

    async def wake(self, issue, who, text, *, resumed=False):
        n = issue["id"]
        started = await self.a2a.send(who, text, context=card_context(n, who), tenant=await tenant_for(self.a2a, who),
                                      run_metadata=run_metadata(n))
        run = {"tool": TOOL, "file": f"{who} · task {str(started['task'])[:8]}", "agent": who,
               "task": started["task"], "context": started["context"], "at": self.clock()}
        intents = [{"intent": "run_issue", "id": n, "run": run,
                    "note": f"{'Woke' if not resumed else 'Woke again'} {who} over A2A (task {started['task']})."}]
        if issue.get("status") != "doing":
            intents.append({"intent": "move_issue", "id": n, "to": "doing"})
        await self._change(intents)
        return f"#{n}: woke {who}"

    async def ask(self, issue, run, task):
        """A waiting run: its question on the card once, then its answer back to it."""
        n, who = issue["id"], run["agent"]
        interrupts = task.get("interrupts") or []
        if not run.get("asked"):
            question = task.get("asks") or "It waits on a person."
            await self._change([{"intent": "run_issue", "id": n, "who": who, "note": question,
                                 "run": {**run, "asked": self.clock(), "calls": calls(interrupts)},
                                 "ask": {"q": question[:500], "options": options(interrupts)}}])
            return f"#{n}: {who} asks"
        answer = issue.get("answer") if isinstance(issue.get("answer"), dict) else {}
        said = [t for t in issue.get("thread", []) if later(t.get("at"), run["asked"]) and t.get("who") not in (who, "board")]
        if later(answer.get("at"), run["asked"]) and answer.get("choice") in DECISIONS:
            data = {"decisions": [{"type": answer["choice"]}] * int(run.get("calls") or 1)}
        elif said and not interrupts_need_decisions(interrupts):
            data = {"resume": said[-1].get("text", "")}
        elif later(answer.get("at"), run["asked"]):
            data = {"resume": answer.get("choice", "")}
        else:
            return None
        resumed = await self.a2a.send(who, "", context=run["context"], task=run["task"], data=data,
                                      tenant=await tenant_for(self.a2a, who), run_metadata=run_metadata(n))
        rest = {k: v for k, v in run.items() if k not in ("asked", "calls")}
        await self._change([{"intent": "run_issue", "id": n, "run": {**rest, "task": resumed["task"] or run["task"]},
                             "ask": None, "note": f"Answered {who}; its run goes on."}])
        return f"#{n}: answered {who}"

    async def _cancel(self, run):
        try:
            await self.a2a.cancel(run["task"], tenant=await tenant_for(self.a2a, run["agent"]))
        except Exception:  # gone already: nothing to stop
            pass


def interrupts_need_decisions(interrupts):
    return any((i.get("value") or {}).get("review_configs") for i in interrupts)


def server_url(env=None):
    env = os.environ if env is None else env
    return env.get("HARNESS_AGENT_SERVER") or env.get("APS_PUBLIC_URL", "http://localhost:2026")


async def dispatch(state, config=None):
    """The graph's one node: a pass over the deployment's board, as the run calling (its token)."""
    from langchain_core.messages import AIMessage

    from agent_harness.agents.builder import RunHeaders
    from agent_harness.backend.board import Board
    from agent_harness.tools.agents import A2A
    done = await Dispatcher(Board(), A2A(server_url(), RunHeaders())).tick()
    return {"messages": [AIMessage("\n".join(done) or "Nothing to do on the board.")]}


def _graph():
    from langgraph.graph import END, START, MessagesState, StateGraph
    built = StateGraph(MessagesState)
    built.add_node("dispatch", dispatch)
    built.add_edge(START, "dispatch")
    built.add_edge("dispatch", END)
    return built.compile(name=ME)


graph = _graph()
