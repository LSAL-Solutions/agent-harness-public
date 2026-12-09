"""The Work board's tables and rules in Postgres (`backend/board.sql`), as agents and the console use them.

Set HARNESS_TEST_POSTGRES_DSN to a scratch database: each test drops and recreates its `work` schema.
"""

import json
import os
import threading
import time
from datetime import UTC, datetime, timedelta

import pytest

psycopg = pytest.importorskip("psycopg")

DSN = os.environ.get("HARNESS_TEST_POSTGRES_DSN")
pytestmark = pytest.mark.skipif(not DSN, reason="set HARNESS_TEST_POSTGRES_DSN to a scratch Postgres database")


@pytest.fixture
def board():
    from agent_harness.backend.board import Board
    with psycopg.connect(DSN, autocommit=True) as conn:
        conn.execute("drop schema if exists work cascade")
    b = Board(DSN)
    b.setup()
    b.setup()   # safe to run again
    return b


def sql(query, *params):
    with psycopg.connect(DSN, autocommit=True) as conn:
        return conn.execute(query, params).fetchone()[0]


def test_the_seeded_board_is_the_consoles_contract(board):
    view = board.view()
    assert view["object"] == "QuantlayWorkV1" and view["version"] == 0 and view["nextId"] == 1
    assert [p["key"] for p in view["projects"]] == ["QL", "SB", "LR", "ES", "AL"]
    assert [t["key"] for t in view["teams"]] == ["product", "ml", "web", "platform", "ops"]
    assert view["agents"] == ["estate-ops"] and view["issues"] == []


def test_intents_answer_as_the_ops_service_did(board):
    from agent_harness.backend.board import BoardRefusal

    def say(intent, actor="leo@example.com"):
        return board.change([intent], actor=actor)["replies"][0]

    assert say({"intent": "add_project", "name": "Live résumé"}) == "Made the project. Give it an epic next."
    assert say({"intent": "add_epic", "project": "QL", "title": "Founding supporters", "target": "Oct 18"}) == \
        "Added it to Quantlay Sports."
    assert say({"intent": "add_issue", "epic": "QL-E1", "title": "Retry on 429", "kind": "fix", "priority": 1,
                "links": ["https://github.com/o/r/pull/3", "https://github.com/o/r/pull/3"]}) == "Filed #1. It sits in Todo."
    assert say({"intent": "add_issue", "project": "ES", "title": "Disk at 80%", "kind": "alert"}) == \
        "Filed #2. It waits in the inbox until it is filed."
    assert say({"intent": "move_issue", "id": 1, "to": "doing"}) == "Moved #1 to in progress."
    assert say({"intent": "move_issue", "id": 1, "to": "doing"}) == "#1 is already in progress."
    assert say({"intent": "assign_issue", "id": 1, "who": "Builder"}) == "#1 is with builder."
    assert say({"intent": "edit_issue", "id": 1, "priority": 0, "reviewer": "me", "branch": "fix/429"}) == \
        "Changed #1: priority → P0, reviewer → Leo, branch → fix/429."
    assert say({"intent": "link_issue", "id": 1, "url": "https://claude.ai/artifact/abcdef123456"}) == \
        "Linked canvas artifact abcdef12 to #1."
    assert say({"intent": "comment_issue", "id": 1, "text": "PR is up."}, actor="football") == "Commented on #1."
    assert say({"intent": "file_issue", "id": 2, "epic": "QL-E1"}) == "Filed #2 under QL-E1."
    assert say({"intent": "take_over", "id": 1}) == "#1 is yours now."
    issue = board.view()["issues"][0]
    assert issue["links"] == [{"url": "https://github.com/o/r/pull/3", "kind": "pr"},
                              {"url": "https://claude.ai/artifact/abcdef123456", "kind": "canvas"}]
    assert [t["who"] for t in issue["thread"]][-2:] == ["football", "board"]
    assert issue["thread"][-1]["card"]["meta"] == "builder → Leo" and issue["status"] == "doing"
    assert board.view()["issues"][1]["kind"] == "fix"   # an alert filed under an epic is a fix
    for intent, code, status in [({"intent": "move_issue", "id": 9, "to": "done"}, "WORK_NOT_FOUND", 404),
                                 ({"intent": "add_project", "name": "Live résumé", "key": "QL"}, "WORK_KEY_TAKEN", 409),
                                 ({"intent": "fly"}, "WORK_UNKNOWN_INTENT", 400),
                                 ({"intent": "move_issue", "id": 1}, "WORK_BAD_INTENT", 400),
                                 ({"intent": "add_issue", "epic": "QL-E1", "title": "x", "id": 7}, "WORK_KEY_TAKEN", 409)]:
        with pytest.raises(BoardRefusal) as refused:
            board.change([intent], actor="builder")
        assert (refused.value.code, refused.value.status) == (code, status)


def test_a_change_is_all_or_nothing_and_logged(board):
    from agent_harness.backend.board import BoardRefusal
    board.change([{"intent": "add_epic", "project": "QL", "title": "One"}], actor="leo@example.com")
    with pytest.raises(BoardRefusal):
        board.change([{"intent": "add_issue", "epic": "QL-E1", "title": "Kept?"},
                      {"intent": "move_issue", "id": 1, "to": "inbox"}], actor="builder")
    assert board.view()["issues"] == [] and board.view()["version"] == 1
    done = board.change([{"intent": "add_issue", "epic": "QL-E1", "title": "Kept", "id": 1},
                         {"intent": "move_issue", "id": 1, "to": "review"}], actor="builder")
    assert done == {"replies": ["Filed #1. It sits in Todo.", "Moved #1 to review."], "changed": True, "version": 2}
    assert board.change([{"intent": "move_issue", "id": 1, "to": "review"}], actor="builder")["changed"] is False
    assert sql("select json_agg(actor order by version) from work.log") == ["leo@example.com", "builder"]


def test_the_console_waits_for_any_change_and_sees_who_made_it(board):
    assert sql("select work.changes(0, 0)") == {"version": 0, "changed": False}
    threading.Timer(0.6, lambda: board.change([{"intent": "add_epic", "project": "ES", "title": "Disks"}],
                                              actor="football")).start()
    started = time.monotonic()
    answer = sql("select work.changes(0, 10)")
    assert time.monotonic() - started < 3
    assert answer["changed"] is True and answer["version"] == 1 and answer["board"]["epics"][0]["key"] == "ES-E1"
    assert [(c["actor"], c["replies"]) for c in answer["changes"]] == [("football", ["Added it to Estate."])]


def test_the_consoles_change_names_its_person(board):
    with pytest.raises(psycopg.Error) as refused:
        sql("select work.intents(%s::jsonb, %s::json)", json.dumps({"intent": "add_epic", "project": "QL", "title": "x"}),
            json.dumps({"Accept": "application/json"}))
    assert refused.value.sqlstate == "WK403"
    answer = sql("select work.intents(%s::jsonb, %s::json)", json.dumps({"intent": "add_epic", "project": "QL", "title": "x"}),
                 json.dumps({"X-Work-Actor": "leo@example.com"}))
    assert answer["reply"] == "Added it to Quantlay Sports." and answer["board"]["version"] == 1


DAY_AGO = (datetime.now(UTC) - timedelta(days=1, minutes=1)).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def test_an_ops_service_board_moves_in(board):
    moved = {"object": "QuantlayWorkV1", "nextId": 8, "teams": [{"key": "ops", "label": "Ops"}], "people": ["Leo"],
             "agents": ["builder"], "projects": [{"key": "ES", "name": "Estate", "health": "Watch"}],
             "epics": [{"key": "ES-E1", "project": "ES", "title": "Disks", "team": "ops", "target": "—", "baseDone": 3}],
             "issues": [{"id": 7, "epic": "ES-E1", "project": "ES", "title": "spark2", "kind": "fix", "priority": 1,
                         "status": "todo", "assignee": "unassigned", "description": "", "links": [], "thread": [],
                         "createdAt": DAY_AGO, "age": "1d"}], "version": 40}
    assert board.load(moved, actor="migration") == 1
    view = board.view()
    assert view["nextId"] == 8 and [p["key"] for p in view["projects"]] == ["ES"] and view["issues"][0]["age"] == "1d"
    assert board.change([{"intent": "add_issue", "epic": "ES-E1", "title": "next"}], actor="x")["replies"] == \
        ["Filed #8. It sits in Todo."]


def test_setup_hands_the_old_agents_names_and_open_issues_to_estate_ops(board):
    old = {"object": "QuantlayWorkV1", "nextId": 4, "teams": [{"key": "ops", "label": "Ops"}], "people": ["Leo"],
           "agents": ["builder", "reviewer", "scout"], "projects": [{"key": "ES", "name": "Estate", "health": "Watch"}],
           "epics": [{"key": "ES-E1", "project": "ES", "title": "Disks", "team": "ops", "target": "—", "baseDone": 0}],
           "issues": [{"id": n, "epic": "ES-E1", "project": "ES", "title": f"#{n}", "kind": "fix", "priority": 2,
                       "status": status, "assignee": who, "description": "", "links": [], "thread": [],
                       "createdAt": "2026-10-06T07:00:00.000Z"}
                      for n, status, who in ((1, "doing", "builder"), (2, "done", "reviewer"), (3, "todo", "Leo"))]}
    board.load(old, actor="migration")
    board.setup()
    view = board.view()
    assert view["agents"] == ["estate-ops", "scout"]
    issues = {i["id"]: i for i in view["issues"]}
    assert issues[1]["assignee"] == "estate-ops" and issues[1]["thread"][-1]["text"] == "Assigned to estate-ops."
    assert issues[2]["assignee"] == "reviewer" and issues[3]["assignee"] == "Leo"       # done, and a person's
    version = view["version"]
    board.setup()                                                                       # once
    assert board.view()["version"] == version


def test_an_agent_works_the_board_as_files(board):
    from agent_harness.backend.board_files import BoardBackend
    files = BoardBackend(board, actor="football")
    assert files.write("/QL/QL-E1/epic.md", "---\ntitle: Founding supporters\n---\n").error is None
    assert files.write("/QL/QL-E1/1.md", "---\ntitle: Retry on 429\nkind: fix\npriority: P1\n---\n\nBack off.\n").error is None
    path = "/QL/QL-E1/1.md"
    assert files.edit(path, "status: todo", "status: review").error is None
    assert files.edit(path, "Back off.", "Back off twice.").error is None
    text = files.read(path).file_data["content"]
    assert files.edit(path, text, text + "- Ready for review.\n").error is None
    assert files.edit(path, "status: review", "status: inbox").error == \
        "the board refused it: an issue moves to backlog, todo, doing, review or done"
    issue = board.view()["issues"][0]
    assert (issue["status"], issue["description"], issue["thread"][-1]["who"], issue["thread"][-1]["text"]) == \
        ("review", "Back off twice.", "football", "Ready for review.")
    assert "next issue is #2" in files.write("/QL/QL-E1/5.md", "---\ntitle: x\n---\n").error


def test_the_api_login_runs_the_three_endpoints_and_nothing_else(board):
    from psycopg.conninfo import conninfo_to_dict, make_conninfo
    board.grant_api("work_api_test", "not-a-secret")
    board.grant_api("work_api_test", "not-a-secret")   # again: sets the password
    api = make_conninfo(**{**conninfo_to_dict(DSN), "user": "work_api_test", "password": "not-a-secret"})
    with psycopg.connect(api, autocommit=True) as conn:
        assert conn.execute("select work.board()").fetchone()[0]["version"] == 0
        answer = conn.execute("select work.intents(%s::jsonb, %s::json)",
                              (json.dumps({"intent": "add_epic", "project": "QL", "title": "x"}),
                               json.dumps({"x-work-actor": "leo@example.com"}))).fetchone()[0]
        assert answer["changed"] is True
        assert conn.execute("select work.changes(0, 0)").fetchone()[0]["version"] == 1
        for forbidden in ("select * from work.issues", "select work.apply_all('[]', 'me')",
                          "select work.load('{}', 'me')", "select work._refuse('X', 'y')"):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                conn.execute(forbidden)


def test_setup_imports_the_ops_services_board_once(board, monkeypatch):
    import http.server

    from agent_harness.backend import board as module
    served = {"object": "QuantlayWorkV1", "nextId": 3, "teams": [{"key": "product", "label": "Product"}], "people": ["Leo"],
              "agents": [], "version": 12,
              "projects": [{"key": "ES", "name": "Estate"}], "epics": [], "issues": []}

    class Ops(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = json.dumps(served).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Ops)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("HARNESS_BOARD_DATABASE", DSN)
    url = f"http://127.0.0.1:{server.server_port}/work"
    try:
        module.main(["setup", "--import-from", url, "--actor", "ops-service"])
        assert board.view()["nextId"] == 3 and board.view()["version"] == 1
        board.change([{"intent": "add_epic", "project": "ES", "title": "Disks"}], actor="leo@example.com")
        module.main(["setup", "--import-from", url])   # written since: not imported again
        assert [e["key"] for e in board.view()["epics"]] == ["ES-E1"] and board.view()["version"] == 2
    finally:
        server.shutdown()


def test_the_harness_sets_a_runs_record_and_the_boards_agents_and_the_console_cannot(board):
    from agent_harness.backend.board import BoardRefusal
    board.change([{"intent": "add_epic", "project": "ES", "title": "Keys"},
                  {"intent": "add_issue", "epic": "ES-E1", "title": "Rotate the key", "assignee": "estate-ops"}],
                 actor="leo@example.com")
    run = {"tool": "A2A", "file": "estate-ops · task t1", "agent": "estate-ops", "task": "t1"}
    board.change([{"intent": "run_issue", "id": 1, "run": run, "note": "Woke estate-ops over A2A (task t1)."}],
                 actor="board")
    issue = board.view()["issues"][0]
    assert issue["run"] == run and issue["thread"][-1]["who"] == "board"
    board.change([{"intent": "run_issue", "id": 1, "ask": {"q": "Merge it?", "options": ["approve", "reject"]},
                   "note": "Merge it?", "who": "estate-ops"}], actor="board")
    board.change([{"intent": "answer_ask", "id": 1, "option": 0}], actor="leo@example.com")
    issue = board.view()["issues"][0]
    assert "ask" not in issue and issue["answer"]["choice"] == "approve" and issue["thread"][-2]["who"] == "estate-ops"
    board.change([{"intent": "run_issue", "id": 1, "run": None, "ask": None, "note": "Done.", "who": "estate-ops"}],
                 actor="board")
    assert "run" not in board.view()["issues"][0]
    version = board.view()["version"]
    assert board.change([{"intent": "set_agents", "agents": ["estate-ops", "harness-engineer"]}], actor="board")["changed"]
    assert board.view()["agents"] == ["estate-ops", "harness-engineer"] and board.view()["version"] == version + 1
    assert not board.change([{"intent": "set_agents", "agents": ["estate-ops", "harness-engineer"]}], actor="board")["changed"]
    with pytest.raises(BoardRefusal):
        board.change([{"intent": "set_agents", "agents": "estate-ops"}], actor="board")
    for intent in ({"intent": "set_agents", "agents": []}, {"intent": "run_issue", "id": 1, "run": None}):
        with pytest.raises(psycopg.Error) as refused:
            sql("select work.intents(%s::jsonb, %s::json)", json.dumps(intent), json.dumps({"X-Work-Actor": "leo"}))
        assert "the harness's to set" in str(refused.value)


def test_a_change_is_announced_once_it_commits_and_the_dispatchers_own_are_not(board):
    """The board's NOTIFY (`work._announce`), which the agent server publishes as `board.changed`."""
    board.change([{"intent": "add_epic", "project": "QL", "title": "One"},
                  {"intent": "add_issue", "epic": "QL-E1", "title": "Rotate the key", "id": 1}], actor="builder")
    with psycopg.connect(DSN, autocommit=True) as listener:
        listener.execute("LISTEN work_board")
        board.change([{"intent": "comment_issue", "id": 1, "text": "Looking now."}], actor="leo@example.com")
        board.change([{"intent": "set_agents", "agents": ["estate-ops"]}], actor="board")       # the dispatcher's
        with pytest.raises(Exception):                                                          # rolled back: none
            board.change([{"intent": "comment_issue", "id": 1, "text": "x"}, {"intent": "no_such_intent"}],
                         actor="leo@example.com")
        heard = [json.loads(n.payload) for n in listener.notifies(timeout=1, stop_after=5)]
    assert len(heard) == 1
    [note] = heard
    assert note["kind"] == "changed" and note["actor"] == "leo@example.com" and note["intents"] == ["comment_issue"]
    assert note["id"] == f"work-{note['version']}"
