"""BoardBackend: the Work board as files. A fake board records the intents each edit or write becomes; the rules
themselves are Postgres's (tests/test_board_postgres.py)."""

import copy

import pytest

pytest.importorskip("deepagents")

from agent_harness.backend.board import BoardRefusal  # noqa: E402
from agent_harness.backend.board_files import BoardBackend, render_issue  # noqa: E402

BOARD = {
    "object": "QuantlayWorkV1", "version": 7, "nextId": 43,
    "teams": [{"key": "product", "label": "Product"}, {"key": "ops", "label": "Ops crew"}],
    "people": ["Leo"], "agents": ["builder"],
    "projects": [{"key": "QL", "name": "Quantlay Sports", "health": "On track", "lead": "Leo"},
                 {"key": "ES", "name": "Estate", "health": "New"}],
    "epics": [{"key": "QL-E1", "project": "QL", "title": "Founding supporters", "team": "product", "target": "Oct 18",
               "baseDone": 2}],
    "issues": [
        {"id": 41, "epic": "QL-E1", "project": "QL", "title": "Retry on 429", "kind": "fix", "priority": 1,
         "status": "todo", "assignee": "builder", "description": "Back off and retry.\n\nTwice at most.",
         "links": [{"url": "https://github.com/o/r/pull/3", "kind": "pr"}],
         "thread": [{"who": "board", "text": "Filed under QL-E1.", "at": "2026-10-07T09:00:00.000Z"},
                    {"who": "leo@example.com", "text": "Cite the docs.\nWith the date.", "at": "2026-10-07T09:05:00.000Z"}],
         "createdAt": "2026-10-07T09:00:00.000Z", "createdBy": "leo@example.com",
         "ask": {"q": "Which client?", "options": ["httpx", "urllib"]}},
        {"id": 42, "epic": None, "project": "ES", "title": "Disk at 80% on spark2", "kind": "alert", "priority": 0,
         "status": "inbox", "assignee": "from the estate", "description": "", "links": [], "thread": [],
         "suggest": "QL-E1", "createdAt": "2026-10-07T10:00:00.000Z", "createdBy": "watcher"},
    ],
}


class FakeBoard:
    def __init__(self, refuse=None, down=False):
        self.board, self.changes, self.refuse, self.down = copy.deepcopy(BOARD), [], refuse, down

    def view(self):
        if self.down:
            raise ConnectionError("connection refused")
        return copy.deepcopy(self.board)

    def change(self, intents, *, actor):
        if self.refuse:
            raise BoardRefusal("WORK_NOT_FILED", self.refuse, 409)
        self.changes.append((actor, list(intents)))
        return {"replies": [], "changed": True, "version": 8}


@pytest.fixture
def fake():
    return FakeBoard()


@pytest.fixture
def files(fake):
    return BoardBackend(fake, actor="football")


def edit(files, path, old, new):
    return files.edit(path, old, new)


def test_the_board_is_a_tree_of_projects_epics_and_issues(files):
    assert [e["path"] for e in files.ls("/").entries] == ["/ES/", "/QL/", "/README.md"]
    assert [e["path"] for e in files.ls("/QL/").entries] == ["/QL/QL-E1/", "/QL/project.md"]
    assert [e["path"] for e in files.ls("/QL/QL-E1").entries] == ["/QL/QL-E1/41.md", "/QL/QL-E1/epic.md"]
    assert [e["path"] for e in files.ls("/ES/inbox/").entries] == ["/ES/inbox/42.md"]
    readme = files.read("/README.md").file_data["content"]
    assert "/board/<PROJECT>/<EPIC>/43.md" in readme and "#41 (/QL/QL-E1/41.md): Which client?" in readme
    project = files.read("/QL/project.md").file_data["content"]
    assert "| QL-E1 | Founding supporters | product | Oct 18 | 0 | 1 | 0 | 0 | 2 |" in project
    assert "The next epic is QL-E2" in project
    assert "#42 · Disk at 80% on spark2" in files.read("/ES/project.md").file_data["content"]
    assert "| 41 | todo | fix | P1 | builder | Retry on 429 |" in files.read("/QL/QL-E1/epic.md").file_data["content"]


def test_an_issue_reads_as_front_matter_description_links_and_thread(files):
    text = files.read("/QL/QL-E1/41.md").file_data["content"]
    assert text.startswith("---\nid: 41\ntitle: Retry on 429\nstatus: todo\nkind: fix\npriority: P1\nassignee: builder\n")
    assert "ask: Which client? [httpx | urllib]\n---\n\nBack off and retry.\n\nTwice at most.\n\n## Links\n\n" in text
    assert "- https://github.com/o/r/pull/3\n" in text
    assert text.endswith("- leo@example.com · 2026-10-07T09:05:00.000Z: Cite the docs.\n  With the date.\n")
    assert {m["path"] for m in files.grep("Retry", "/").matches} == {"/QL/QL-E1/41.md", "/QL/QL-E1/epic.md"}
    assert sorted(m["path"] for m in files.glob("**/*.md", "/QL/").matches) == ["/QL/QL-E1/41.md", "/QL/QL-E1/epic.md",
                                                                                 "/QL/project.md"]


def test_an_edit_becomes_the_boards_intents_made_as_the_team(files, fake):
    path = "/QL/QL-E1/41.md"
    assert edit(files, path, "status: todo\n", "status: in progress\n").error is None
    assert edit(files, path, "priority: P1", "priority: P0").error is None
    assert edit(files, path, "assignee: builder", "assignee: me").error is None
    assert edit(files, path, "Twice at most.", "Three times at most.").error is None
    assert edit(files, path, "reviewer: \n", "reviewer: Leo\n").error is None
    assert edit(files, path, "- https://github.com/o/r/pull/3\n",
                "- https://github.com/o/r/pull/3\n- https://claude.ai/artifact/abc (the design)\n").error is None
    assert edit(files, path, "  With the date.\n", "  With the date.\n- On it: PR soon.\n  ## Thread\n").error is None
    assert edit(files, path, "- https://github.com/o/r/pull/3\n", "").error is None
    assert [c for c in fake.changes] == [
        ("football", [{"intent": "move_issue", "id": 41, "to": "doing"}]),
        ("football", [{"intent": "edit_issue", "id": 41, "priority": 0}]),
        ("football", [{"intent": "assign_issue", "id": 41, "who": "me"}]),
        ("football", [{"intent": "edit_issue", "id": 41, "description": "Back off and retry.\n\nThree times at most."}]),
        ("football", [{"intent": "edit_issue", "id": 41, "reviewer": "Leo"}]),
        ("football", [{"intent": "link_issue", "id": 41, "url": "https://claude.ai/artifact/abc", "label": "the design"}]),
        ("football", [{"intent": "comment_issue", "id": 41, "text": "On it: PR soon.\n## Thread"}]),
        ("football", [{"intent": "unlink_issue", "id": 41, "url": "https://github.com/o/r/pull/3"}]),
    ]


def test_one_edit_that_changes_several_things_is_one_change(files, fake):
    path = "/ES/inbox/42.md"
    text = files.read(path).file_data["content"]
    new = text.replace("epic: \n", "epic: QL-E1\n").replace("status: inbox", "status: doing").replace(
        "assignee: from the estate", "assignee: builder")
    assert files.edit(path, text, new).error is None
    assert fake.changes == [("football", [{"intent": "edit_issue", "id": 42, "epic": "QL-E1"},
                                          {"intent": "move_issue", "id": 42, "to": "doing"},
                                          {"intent": "assign_issue", "id": 42, "who": "builder"}])]


def test_edits_the_board_cant_take_say_why_and_change_nothing(files, fake):
    path = "/QL/QL-E1/41.md"
    assert "id is the board's" in edit(files, path, "id: 41", "id: 9").error
    assert "ask is the board's" in edit(files, path, "Which client?", "Which?").error
    assert "no field owner" in edit(files, path, "kind: fix", "kind: fix\nowner: me").error
    assert "earlier turns" in edit(files, path, "Cite the docs.", "Cite nothing.").error
    assert "priority is P0" in edit(files, path, "priority: P1", "priority: high").error
    assert "changes nothing" in edit(files, path, "## Links\n", "## Links\n\n").error
    assert "written by the board" in edit(files, "/QL/project.md", "On track", "At risk").error
    assert "can't be deleted" not in (files.delete(path).error or "")
    assert "keeps every issue" in files.delete(path).error
    assert fake.changes == []


def test_a_refusal_comes_back_in_the_boards_words():
    files = BoardBackend(FakeBoard(refuse="#42 is still in the inbox; file it under an epic first"), actor="football")
    result = files.edit("/ES/inbox/42.md", "status: inbox", "status: todo")
    assert result.error == "the board refused it: #42 is still in the inbox; file it under an epic first"
    assert "can't be read (connection refused)" in BoardBackend(FakeBoard(down=True), actor="x").read("/README.md").error


def test_new_files_add_issues_epics_and_projects(files, fake):
    issue = ("---\ntitle: Cache the odds\nkind: feat\npriority: P2\nassignee: builder\nbranch: feat/cache\n---\n\n"
             "Cache them for a minute.\n\n## Links\n\n- https://github.com/o/r/pull/9\n- https://x.com/spec.md (spec)\n")
    assert files.write("/QL/QL-E1/43.md", issue).error is None
    assert files.write("/ES/inbox/43.md", "---\ntitle: Look at spark2\n---\n").error is None
    assert files.write("/QL/QL-E2/epic.md", "---\ntitle: Payments\nteam: ops\ntarget: Nov 1\n---\n").error is None
    assert files.write("/AX/project.md", "---\nname: Axis\n---\n").error is None
    assert fake.changes == [
        ("football", [{"intent": "add_issue", "id": 43, "title": "Cache the odds", "description": "Cache them for a minute.",
                       "links": ["https://github.com/o/r/pull/9"], "epic": "QL-E1", "kind": "feat", "assignee": "builder",
                       "priority": 2},
                      {"intent": "edit_issue", "id": 43, "branch": "feat/cache"},
                      {"intent": "link_issue", "id": 43, "url": "https://x.com/spec.md", "label": "spec"}]),
        ("football", [{"intent": "add_issue", "id": 43, "title": "Look at spark2", "description": "", "links": [],
                       "project": "ES"}]),
        ("football", [{"intent": "add_epic", "project": "QL", "key": "QL-E2", "title": "Payments", "team": "ops",
                       "target": "Nov 1"}]),
        ("football", [{"intent": "add_project", "key": "AX", "name": "Axis"}]),
    ]


def test_new_files_the_board_cant_take(files, fake):
    assert "next issue is #43" in files.write("/QL/QL-E1/50.md", "---\ntitle: x\n---\n").error
    assert "already" in files.write("/QL/QL-E1/41.md", "---\ntitle: x\n---\n").error
    assert "starts with front matter" in files.write("/QL/QL-E1/43.md", "no front matter\n").error
    assert "needs a title" in files.write("/QL/QL-E1/43.md", "---\nkind: fix\n---\n").error
    assert "new files are" in files.write("/QL/notes.md", "hello").error
    assert "QL-E1 is in QL" in files.write("/ES/QL-E1/43.md", "---\ntitle: x\n---\n").error
    assert fake.changes == []


def test_files_the_board_cant_read_say_which_line(files, fake):
    path = "/QL/QL-E1/43.md"
    assert "no closing ---" in files.write(path, "---\ntitle: x\n").error
    assert "not 'just words'" in files.write(path, "---\ntitle: x\njust words\n---\n").error
    assert "a new issue takes title" in files.write(path, "---\ntitle: x\nowner: me\n---\n").error
    assert "stays under one" in edit(files, "/QL/QL-E1/41.md", "epic: QL-E1", "epic:").error
    assert "needs `title:`" in files.write("/QL/QL-E2/epic.md", "---\nteam: ops\n---\n").error
    assert "this file takes title, team, target" in files.write("/QL/QL-E2/epic.md", "---\ntitle: x\nowner: me\n---\n").error
    assert fake.changes == []


def test_front_matter_notes_are_skipped_and_an_unbulleted_thread_line_is_a_comment(files, fake):
    path = "/QL/QL-E1/41.md"
    text = files.read(path).file_data["content"]
    edited = text.replace("---\nid: 41\n", "---\n\n# the board's fields\nid: 41\n", 1) + "Noted, no dash.\n"
    assert files.edit(path, text, edited).error is None
    assert fake.changes == [("football", [{"intent": "comment_issue", "id": 41, "text": "Noted, no dash."}])]


def test_files_show_a_run_and_an_answer_and_a_taken_epic_key_is_skipped():
    board = FakeBoard()
    board.board["epics"].append({"key": "QL-E3", "project": "QL", "title": "Later"})
    board.board["issues"][0].update(run={"tool": "pytest", "file": "tests/x.py", "paused": True},
                                    answer={"choice": "httpx", "by": "leo"})
    files = BoardBackend(board, actor="football")
    issue = files.read("/QL/QL-E1/41.md").file_data["content"]
    assert "run: pytest tests/x.py (paused)\n" in issue and "answer: httpx (by leo)\n" in issue
    assert "The next epic is QL-E4" in files.read("/QL/project.md").file_data["content"]
    assert "No issues yet." in files.read("/QL/QL-E3/epic.md").file_data["content"]


def test_render_survives_odd_issues():
    text = render_issue({"id": 5, "project": "QL", "title": "Two\nlines", "thread": [], "links": []})
    assert "title: Two lines\n" in text and "epic: \n" in text


def test_the_readme_lists_the_open_issues_assigned_to_the_agent(fake):
    mine = BoardBackend(fake, actor="builder").read("/README.md").file_data["content"]
    assert "## Assigned to builder\n\n- #41 (/QL/QL-E1/41.md): todo, P1, Retry on 429; waits on: Which client?\n" in mine
    assert "No open issue is assigned to estate-ops." in BoardBackend(fake, actor="estate-ops").read(
        "/README.md").file_data["content"]
    fake.board["issues"][0]["status"] = "done"
    assert "No open issue is assigned to builder." in BoardBackend(fake, actor="builder").read(
        "/README.md").file_data["content"]


def test_the_board_scope_mounts_the_board_for_the_agent_as_itself(fake):
    from types import SimpleNamespace

    from agent_harness.agents import AgentVersion, Memory
    agent = AgentVersion(agent_id="estate-ops", kind="deep-agent", description="d", model="nemotron-3-super",
                         memory=("board",))
    backend = Memory(board=fake).contribute(SimpleNamespace(agent=agent, backend=None)).backend
    assert backend.read("/board/QL/QL-E1/41.md").file_data["content"].startswith("---\nid: 41\n")
    assert "## Assigned to estate-ops" in backend.read("/board/README.md").file_data["content"]
    assert backend.edit("/board/QL/QL-E1/41.md", "status: todo", "status: review").error is None
    assert "can't be deleted" in backend.delete("/board/QL/QL-E1/41.md").error
    assert fake.changes == [("estate-ops", [{"intent": "move_issue", "id": 41, "to": "review"}])]


def test_the_boards_database_is_its_own_else_the_agent_servers():
    from agent_harness.backend.board import database_address
    assert database_address({"APS_DATABASE": "postgresql://aps"}) == "postgresql://aps"
    assert database_address({"HARNESS_BOARD_DATABASE": "postgresql://board", "APS_DATABASE": "postgresql://aps"}) \
        == "postgresql://board"
    with pytest.raises(LookupError, match="APS_DATABASE"):
        database_address({})


def test_without_its_database_the_board_says_so_when_read_not_when_built(monkeypatch):
    from agent_harness.backend.board import Board
    monkeypatch.delenv("HARNESS_BOARD_DATABASE", raising=False)
    monkeypatch.delenv("APS_DATABASE", raising=False)
    files = BoardBackend(Board(), actor="estate-ops")
    assert "the board can't be read" in files.read("/README.md").error
    assert "APS_DATABASE" in files.read("/README.md").error
