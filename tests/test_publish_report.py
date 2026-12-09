"""A workflow that names where its report goes ends with the tool call `publish_report(path)`: the report in that file,
the request it answers and the run's provenance go to the target's function in the tenant's database; what is wrong
with the file (its JSON, its shape, the datastore's contract) comes back to the model to mend. Nothing else steers the
run."""

import json
import os
from types import SimpleNamespace

import pytest

pytest.importorskip("deepagents")
psycopg = pytest.importorskip("psycopg")

from langchain.tools import ToolRuntime
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.store.memory import InMemoryStore
from test_quantlay_report import valid_report
from test_workflows import Recording, calls, follower

from agent_harness.agents import (
    AgentBuilder,
    AgentRegistry,
    Memory,
    Options,
    Planning,
    Publishing,
    Routing,
    ToolErrors,
    Workflows,
)
from agent_harness.backend.workflows import load, parse
from agent_harness.context import FLEET, RunContext
from agent_harness.tools import publish
from agent_harness.tools.publish import TOOL, Publisher, PublishFailed, request_of

TENANT = "quantlay-research-lab"
DSNS = {"HARNESS_PUBLISH_DSNS": json.dumps({"quantlay-reports": {TENANT: "postgresql://writer@reports/quantlay"}})}
REQUEST = {"object": "QuantlayResearchReadyV1", "environment": "lab", "gameId": "2026_06_DAL_PHI",
           "checkpoint": "pregame", "input": {"path": "current_week/v1/abc.json", "sha256": "a" * 64},
           "sourceRevision": 0, "cutoff": "2026-10-11T16:00:00Z", "requestedAt": "2026-10-11T16:00:00Z", "id": "r-1"}
REPORT = valid_report()
PATH = "/knowledge/game-reports/r-1/report.json"
PUBLISHED = {"status": "published", "reportId": "r-1", "sha256": "f" * 64}


def event_message(data=REQUEST):
    """The message agent-protocol starts a subscribed run with: the event, as JSON in a fence."""
    e = {"id": "ev-1", "tenant": TENANT, "source": "quantlay-research", "kind": "game.ready", "data": data}
    return HumanMessage(f"Event ev-1 matched your subscription decl-1 to quantlay-research.game.ready. Handle it."
                        f"\n\n```json\n{json.dumps(e, indent=1)}\n```")


class Database:
    """Stands in for the target's database: answers each call from its script and keeps what it was sent."""

    def __init__(self, *answers):
        self.answers, self.calls = list(answers), []

    def connect(self, dsn):
        database = self

        class Connection:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def execute(self, query, values):
                database.calls.append((dsn, query.as_string(None) if hasattr(query, "as_string") else str(query),
                                       [json.loads(v) for v in values]))
                answer = database.answers.pop(0) if database.answers else PUBLISHED
                if isinstance(answer, Exception):
                    raise answer
                return SimpleNamespace(fetchone=lambda: (answer,))

        return Connection()


class Refusal(psycopg.Error):
    sqlstate = "PB400"


class NotHere(psycopg.Error):
    sqlstate = "PB500"


class Files:
    """Stands in for the agent's backend: the files it wrote, as `download_files` gives them."""

    def __init__(self, **files):
        self.files = {PATH if name == "report" else name: text for name, text in files.items()}

    def download_files(self, paths):
        return [SimpleNamespace(path=p, error=None if p in self.files else "file_not_found",
                                content=self.files[p].encode() if p in self.files else None) for p in paths]


def report_file(report=None, **more):
    return Files(report=json.dumps(report if report is not None else REPORT), **more)


def tool_runtime(messages=None, tenant=TENANT, **state):
    state = {"_workflow": "quantlay-game-report", "messages": [event_message()] if messages is None else messages,
             **state}
    return ToolRuntime(state=state, context=RunContext(tenant_id=tenant, team_id="research",
                                                       acting_for="platform:events"),
                       config={"configurable": {"thread_id": "t-1"}}, stream_writer=None, tool_call_id="call-1",
                       store=None)


def publisher(database, files=None, **kw):
    return Publisher(DSNS, backend=files if files is not None else report_file(), connect=database.connect,
                     sleep=lambda s: None, **kw)


def test_a_workflow_names_where_its_report_goes():
    assert load("quantlay-game-report").publish == {"target": "quantlay-reports",
                                                    "function": "writer.publish_game_report"}
    assert load("skill-corpus").publish is None
    head = "---\nname: w\ndescription: d\nagent: a\ntodos: [one]\n"
    assert parse("w", head + "publish: {target: t-1, function: s.f}\n---\nBody").publish == {"target": "t-1",
                                                                                           "function": "s.f"}
    for bad in ("{target: t}", "{target: t, function: f}", "{target: T!, function: s.f}",
                "{target: t, function: s.f, extra: 1}", "s.f"):
        with pytest.raises(ValueError, match="publish is"):
            parse("w", head + f"publish: {bad}\n---\nBody")


def test_the_request_is_read_from_the_run():
    # the event the server carries in the config first, else the first message's
    assert request_of([], {"aps_event": {"id": "ev-1", "data": REQUEST}}) == REQUEST
    assert request_of([event_message()], {}) == REQUEST
    assert request_of([HumanMessage(json.dumps(REQUEST))], {}) == REQUEST
    assert request_of([HumanMessage("Write a report.")], {}) is None


def test_the_call_publishes_the_report_in_the_file_for_the_request():
    database = Database()
    done = publisher(database)._publish(PATH, tool_runtime())
    assert json.loads(done) == {"target": "quantlay-reports", "tenant": TENANT, **PUBLISHED}
    ((dsn, query, values),) = database.calls
    assert dsn == "postgresql://writer@reports/quantlay" and "publish_game_report" in query
    assert values[0] == valid_report() and values[1] == REQUEST and values[2]["threadId"] == "t-1"


def test_a_file_that_is_not_json_comes_back_with_its_line_and_column_and_the_text_around_it():
    broken = json.dumps(REPORT, indent=1)[:-2] + "}]"           # closed the wrong way, as the model closed a 22 KB one
    out = publisher(Database(), Files(report=broken))._publish(PATH, tool_runtime())
    assert out.startswith(publish.REFUSED) and "isn't valid JSON" in out and "line " in out and "column " in out
    assert "}]" in out and "edit_file" in out and PATH in out


def test_a_file_of_the_wrong_shape_comes_back_with_each_field_named():
    short = {**REPORT, "sections": REPORT["sections"][:2], "status": "done"}
    out = publisher(Database(), report_file(short))._publish(PATH, tool_runtime())
    assert out.startswith(publish.REFUSED) and "is the wrong shape" in out
    assert "sections:" in out and "status:" in out and "at least 3" in out and "edit_file" in out


def test_a_file_that_is_not_there_says_to_write_it():
    out = publisher(Database(), Files())._publish(PATH, tool_runtime())
    assert "can't be read" in out and "write_file" in out
    out = publisher(Database())._publish("report.json", tool_runtime())
    assert "not a path" in out
    out = Publisher(DSNS, backend=None, connect=Database().connect)._publish(PATH, tool_runtime())
    assert "no files" in out


def test_the_datastores_refusal_goes_back_to_the_model_and_the_mended_file_publishes():
    database = Database(Refusal("The report breaks its contract: Unbound claim: claim-1"))
    first = publisher(database)._publish(PATH, tool_runtime())
    assert first.startswith(publish.REFUSED) and "Unbound claim" in first and "edit_file" in first
    again = publisher(database)._publish(PATH, tool_runtime())
    assert json.loads(again)["status"] == "published" and len(database.calls) == 2


def test_a_report_that_cant_be_placed_comes_back_not_published_with_the_reason():
    database = Database()
    out = publisher(database)._publish(PATH, tool_runtime(tenant="quantlay-research-prod"))
    assert "no database for tenant quantlay-research-prod" in out
    out = publisher(database)._publish(PATH, tool_runtime([HumanMessage("Write it.")]))
    assert "answers no request" in out
    out = publisher(Database(NotHere("PB500 The request is not a ready game here")))._publish(PATH, tool_runtime())
    assert "not published" in out and "PB500" in out
    assert database.calls == []
    # a workflow that names no target, or no workflow at all, has nowhere to publish
    out = publisher(database)._publish(PATH, tool_runtime(_workflow="skill-corpus"))
    assert "names nowhere to publish" in out


def test_a_database_that_is_down_is_tried_again_and_then_said_so():
    down = psycopg.OperationalError("connection refused")
    waited = []
    out = Publisher(DSNS, backend=report_file(), connect=Database(down, down, down, down).connect,
                    sleep=waited.append)._publish(PATH, tool_runtime())
    assert waited == list(publish.RETRIES) and "not published: connection refused" in out
    back = Publisher(DSNS, backend=report_file(), connect=Database(down, PUBLISHED).connect,
                     sleep=lambda s: None)._publish(PATH, tool_runtime())
    assert json.loads(back)["status"] == "published"


def build(script, monkeypatch, database, **record):
    store = InMemoryStore()
    registry = AgentRegistry(store)
    registry.save(follower(tools=("harness.publish",), **record))
    agent = Recording(name="agent", script=script)
    builder = AgentBuilder(registry, FLEET, [ToolErrors(), Memory(), Workflows(), Publishing(DSNS), Planning(),
                                             Options(), Routing()],
                           store=store, checkpointer=InMemorySaver(), model_for=lambda card: agent)
    monkeypatch.setattr(Publisher, "connect", lambda self, dsn: database.connect(dsn))
    return builder.build("follower"), agent


def run(graph, thread):
    config = {"configurable": {"thread_id": thread}}
    graph.invoke({"workflow": "quantlay-game-report", "messages": [event_message()]}, config,
                 context=RunContext(tenant_id=TENANT, team_id="research", acting_for="platform:events"))
    return graph.get_state(config).values


def told(state):
    return [m.content for m in state["messages"] if isinstance(m, ToolMessage) and m.name == TOOL]


FILE = "/memories/team/report.json"


def test_a_run_writes_the_report_to_a_file_and_publishes_it_by_its_path(monkeypatch):
    """The call is small, however long the report: it is written once, to a file, and read from there."""
    database = Database()
    graph, _ = build([calls(("c1", "write_file", {"file_path": FILE, "content": json.dumps(REPORT)})),
                      calls(("c2", TOOL, {"path": FILE})), AIMessage("Published.")], monkeypatch, database)
    state = run(graph, "report-1")
    assert json.loads(told(state)[0])["status"] == "published" and len(database.calls) == 1
    assert database.calls[0][2][0] == valid_report()
    assert not state.get("rubric")            # nothing graded it


def test_a_run_mends_a_broken_file_with_an_edit_and_publishes_it_again(monkeypatch):
    database = Database()
    broken = json.dumps(REPORT).replace('"limitations": []', '"limitations": [}]')
    graph, _ = build([calls(("c1", "write_file", {"file_path": FILE, "content": broken})),
                      calls(("c2", TOOL, {"path": FILE})),
                      calls(("c3", "edit_file", {"file_path": FILE, "old_string": "[}]", "new_string": "[]"})),
                      calls(("c4", TOOL, {"path": FILE})), AIMessage("Published.")], monkeypatch, database)
    state = run(graph, "report-2")
    said = told(state)
    assert said[0].startswith(publish.REFUSED) and "isn't valid JSON" in said[0]
    assert json.loads(said[1])["status"] == "published" and len(database.calls) == 1


def test_nothing_steers_the_run_a_turn_without_a_tool_call_ends_it(monkeypatch):
    """Owner, 2026-10-16: "remove all these guards, the model was not claiming to be done": no reminder to publish and
    nothing asks again for an announced step (the stops those caught came from the history sent without its tool
    calls: `context.nvidia.with_tool_calls`). The run ends where the model stopped."""
    database = Database()
    graph, agent = build([AIMessage("Let me check the notes and try the internal data API.")], monkeypatch, database)
    state = run(graph, "report-3")
    assert len(agent.seen) == 1 and database.calls == [] and told(state) == []
    assert [m for m in state["messages"] if isinstance(m, HumanMessage)] == [state["messages"][0]]


DSN = os.environ.get("HARNESS_TEST_POSTGRES_DSN")


@pytest.mark.skipif(not DSN, reason="set HARNESS_TEST_POSTGRES_DSN to a scratch Postgres database")
def test_a_real_function_publishes_and_refuses():
    with psycopg.connect(DSN, autocommit=True) as conn:
        conn.execute("drop schema if exists pubtest cascade; create schema pubtest")
        conn.execute("create table pubtest.kept (id text primary key, answer jsonb, provenance jsonb)")
        conn.execute("""
            create function pubtest.publish(answer jsonb, request jsonb, provenance jsonb) returns jsonb
            language plpgsql as $$
            begin
              if request ->> 'id' is null then
                raise exception using errcode = 'PB500', message = 'The request is not a ready game here: no id';
              end if;
              if answer ->> 'headline' is null then
                raise exception using errcode = 'PB400', message = 'The report breaks its contract: no headline';
              end if;
              insert into pubtest.kept values (request ->> 'id', answer, provenance) on conflict do nothing;
              return jsonb_build_object('status', case when found then 'published' else 'duplicate' end);
            end $$""")
    plan = {"target": "t", "function": "pubtest.publish", "tenant": TENANT, "dsn": DSN, "answer": REPORT,
            "request": REQUEST, "provenance": {"runId": "run-1"}}
    writer = Publisher({}, sleep=lambda s: None)
    assert writer._write(plan) == {"status": "published"}
    assert writer._write(plan) == {"status": "duplicate"}
    with pytest.raises(publish.Refused, match="no headline"):
        writer._write({**plan, "answer": {"object": "QuantlayResearchReportV2"}})
    with pytest.raises(PublishFailed, match="no id"):
        writer._write({**plan, "request": {}})
    with psycopg.connect(DSN, autocommit=True) as conn:
        assert conn.execute("select provenance from pubtest.kept").fetchone()[0] == {"runId": "run-1"}
        conn.execute("drop schema pubtest cascade")
