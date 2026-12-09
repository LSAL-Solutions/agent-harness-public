"""BoardBackend: the console's Work board as files, for agents. The `/board/` mount.

Every read renders the board fresh from the database (`Board.view()`), and every change goes to it at once as
the board's own intents (`Board.change()`), the same ones the console sends. So the console shows what an agent
did as it lands, and an agent reads what a person just did.

| Path (under the mount) | What | |
|---|---|---|
| `/README.md` | how to work the board, what is on it now, and the open issues assigned to the agent | read-only |
| `/<P>/project.md` | a project: its epics with their counts, its inbox, its next epic key | read-only |
| `/<P>/<E>/epic.md` | an epic and its issues | read-only |
| `/<P>/<E>/<N>.md` | issue #N | edit it to change the issue |
| `/<P>/inbox/<N>.md` | issue #N, not yet filed under an epic | edit it to change the issue |

An issue file is front matter, the description, `## Links` and `## Thread`. An edit becomes intents: the
fields `title`, `kind`, `priority`, `epic`, `reviewer`, `branch` and the description `edit_issue`; `status`
`move_issue`; `assignee` `assign_issue`; a link added or removed `link_issue` or `unlink_issue`; a line added at
the end of the thread `comment_issue`. They apply together or not at all. Writing a new file adds: an issue at
`/<P>/<E>/<N>.md` or `/<P>/inbox/<N>.md`, where N is the board's next number; an epic at `/<P>/<E>/epic.md`,
where E is the project's next key; a project at `/<KEY>/project.md`. Nothing is deleted. A refusal comes back
as the operation's error, in the board's words.
"""

import re

from deepagents.backends.protocol import (
    BackendProtocol, DeleteResult, EditResult, FileDownloadResponse, FileUploadResponse, GlobResult, GrepResult,
    LsResult, ReadResult, WriteResult,
)
from deepagents.backends.utils import (
    _glob_search_files, grep_matches_from_files, perform_string_replacement, slice_read_response,
)

from agent_harness.backend.board import KINDS, STATUSES, BoardRefusal

EDITABLE = ("title", "status", "kind", "priority", "assignee", "reviewer", "branch", "epic")
READ_ONLY = ("id", "project", "created", "run", "ask", "answer", "suggest")
STATUS_WORDS = {"in progress": "doing", "in-progress": "doing", "in_progress": "doing", "wip": "doing",
                "to do": "todo", "to-do": "todo"}
_ISSUE = re.compile(r"/([^/]+)/([^/]+)/([1-9][0-9]{0,8})\.md")
_EPIC = re.compile(r"/([^/]+)/([^/]+)/epic\.md")
_PROJECT = re.compile(r"/([^/]+)/project\.md")
DEFAULT_PRIORITY = 2  # an issue without a priority is P2


class Unparsed(ValueError):
    pass


def _one_line(text):
    return " ".join(str(text or "").split())


# ---- rendering ----

def issue_path(issue):
    return f"/{issue['project']}/{issue.get('epic') or 'inbox'}/{issue['id']}.md"


def _turn(entry):
    text = str(entry.get("text", "")).replace("\n", "\n  ")
    return f"- {entry.get('who', '')} · {entry.get('at', '')}: {text}"


def _link_line(link):
    return f"- {link['url']}" + (f" ({link['label']})" if link.get("label") else "")


def _cell(text):
    """Text as one table cell: one line, and no `|` to split it."""
    return _one_line(text).replace("|", "/")


def _question(ask):
    return _one_line(ask.get("q") or ask.get("question"))


def render_issue(issue):
    lines = ["---", f"id: {issue['id']}", f"title: {_one_line(issue.get('title'))}", f"status: {issue.get('status') or ''}",
             f"kind: {issue.get('kind') or ''}", f"priority: P{issue.get('priority', DEFAULT_PRIORITY)}",
             f"assignee: {issue.get('assignee') or 'unassigned'}", f"reviewer: {issue.get('reviewer') or ''}",
             f"branch: {issue.get('branch') or ''}", f"epic: {issue.get('epic') or ''}", f"project: {issue['project']}",
             f"created: {issue.get('createdAt', '')} by {issue.get('createdBy', '')}".rstrip()]
    lines += _board_lines(issue) + ["---", ""]
    if issue.get("description"):
        lines += [issue["description"], ""]
    lines += ["## Links", ""] + [_link_line(link) for link in issue.get("links", [])]
    if issue.get("links"):
        lines.append("")
    lines += ["## Thread", ""] + [_turn(entry) for entry in issue.get("thread", [])]
    return "\n".join(lines) + "\n"


def _board_lines(issue):
    """The front matter only the board writes: the run working the issue, the question it waits on, the answer
    it got, and the epic the board suggests for it."""
    lines = []
    run, ask, answer = issue.get("run"), issue.get("ask"), issue.get("answer")
    if isinstance(run, dict) and run:
        lines.append(f"run: {_one_line(run.get('tool'))} {_one_line(run.get('file'))}"
                     + (" (paused)" if run.get("paused") else ""))
    if isinstance(ask, dict) and ask:
        options = " | ".join(_one_line(o) for o in ask.get("options", []))
        lines.append(f"ask: {_question(ask)} [{options}]")
    if isinstance(answer, dict) and answer:
        lines.append(f"answer: {_one_line(answer.get('choice'))} (by {answer.get('by', '')})")
    if issue.get("suggest"):
        lines.append(f"suggest: {issue['suggest']}")
    return lines


def _counts(board, epic):
    out = dict.fromkeys(("backlog", "todo", "doing", "review", "done"), 0)
    out["done"] = epic.get("baseDone", 0)
    for issue in board["issues"]:
        if issue.get("epic") == epic["key"] and issue.get("status") in out:
            out[issue["status"]] += 1
    return out


def _next_epic_key(board, project):
    taken = {e["key"] for e in board["epics"]}
    n = sum(1 for e in board["epics"] if e.get("project") == project) + 1
    while f"{project}-E{n}" in taken:
        n += 1
    return f"{project}-E{n}"


def _issue_row(issue):
    return (f"| {issue['id']} | {issue.get('status', '')} | {issue.get('kind', '')} | "
            f"P{issue.get('priority', DEFAULT_PRIORITY)} | {issue.get('assignee', '')} | {_cell(issue.get('title'))} |")


def _epic_row(board, epic):
    c = _counts(board, epic)
    return (f"| {epic['key']} | {_cell(epic.get('title'))} | {epic.get('team', '')} | {epic.get('target', '')} | "
            f"{c['backlog']} | {c['todo']} | {c['doing']} | {c['review']} | {c['done']} |")


def _inbox_line(issue):
    suggested = f", suggested for {issue['suggest']}" if issue.get("suggest") else ""
    return (f"- #{issue['id']} · {_one_line(issue.get('title'))} ({issue.get('kind', '')}, "
            f"P{issue.get('priority', DEFAULT_PRIORITY)}){suggested}")


def render_project(board, project):
    key = project["key"]
    lines = ["---", f"key: {key}", f"name: {project.get('name', key)}", f"health: {project.get('health', '')}",
             f"lead: {project.get('lead') or ''}", f"namespace: {project.get('namespace') or ''}", "---", "",
             f"# {key} · {project.get('name', key)}", "", "## Epics", ""]
    epics = [e for e in board["epics"] if e.get("project") == key]
    if epics:
        lines += ["| Epic | Title | Team | Target | Backlog | Todo | Doing | Review | Done |",
                  "|---|---|---|---|---|---|---|---|---|"]
        lines += [_epic_row(board, e) for e in epics]
    else:
        lines.append("No epics yet.")
    next_key = _next_epic_key(board, key)
    lines += ["", f"The next epic is {next_key}: write /board/{key}/{next_key}/epic.md to add it.", "", "## Inbox", ""]
    inbox = [i for i in board["issues"] if i.get("project") == key and i.get("status") == "inbox"]
    lines += [_inbox_line(i) for i in inbox] or ["Empty."]
    return "\n".join(lines) + "\n"


def render_epic(board, epic):
    lines = ["---", f"key: {epic['key']}", f"project: {epic.get('project', '')}", f"title: {_one_line(epic.get('title'))}",
             f"team: {epic.get('team', '')}", f"target: {epic.get('target', '')}", "---", "",
             f"# {epic['key']} · {_one_line(epic.get('title'))}", ""]
    issues = [i for i in board["issues"] if i.get("epic") == epic["key"]]
    if issues:
        lines += ["| # | Status | Kind | Priority | Assignee | Title |", "|---|---|---|---|---|---|"]
        lines += [_issue_row(i) for i in issues]
    else:
        lines.append("No issues yet.")
    if epic.get("baseDone"):
        lines += ["", f"Done before the board counted them one by one: {epic['baseDone']}."]
    return "\n".join(lines) + "\n"


def render_readme(board, actor=None):
    teams = ", ".join(f"{t['key']} ({t.get('label', t['key'])})" for t in board.get("teams", []))
    open_issues = [i for i in board["issues"] if i.get("status") != "done"]
    waiting = [i for i in board["issues"] if isinstance(i.get("ask"), dict) and i["ask"]]
    lines = [
        "# The Work board",
        "",
        "The estate console's board: projects, then epics, then issues, worked by people and agents. Every file "
        "here is read from the board's database when you open it, and every change you make is saved at once: the "
        "console shows it as it lands.",
        "",
        "## Files",
        "",
        "- `/board/<PROJECT>/project.md`: a project, its epics with their counts, and its inbox (read-only)",
        "- `/board/<PROJECT>/<EPIC>/epic.md`: an epic and its issues (read-only)",
        "- `/board/<PROJECT>/<EPIC>/<N>.md`: issue #N",
        "- `/board/<PROJECT>/inbox/<N>.md`: issue #N, not yet filed under an epic",
        "",
        "## Changing an issue: edit its file",
        "",
        f"- Front matter: `status` ({', '.join(s for s in STATUSES if s != 'inbox')}), `assignee` (a person, an agent, "
        f"`me` or `unassigned`), `priority` (P0 to P3), `kind` ({', '.join(KINDS)}), `title`, `epic` (files an inbox "
        "issue, or moves the issue to another epic; its file moves with it), `reviewer`, `branch`. `id`, `project`, "
        "`created`, `run`, `ask`, `answer` and `suggest` are the board's.",
        "- The description is the text between the front matter and `## Links`.",
        "- Links: add or remove `- <address>` lines under `## Links`.",
        "- Comments: add `- <your words>` lines at the end of `## Thread`; indent a comment's further lines by two "
        "spaces. Earlier turns stay as they are.",
        "",
        "## New work: write a new file",
        "",
        f"- An issue: `/board/<PROJECT>/<EPIC>/{board['nextId']}.md`, or `/board/<PROJECT>/inbox/{board['nextId']}.md` "
        f"for a project's inbox. {board['nextId']} is the board's next number (one sequence for the whole board). "
        "Front matter `title` (needed), and any of `kind`, `priority`, `status`, `assignee`, `reviewer`, `branch`; "
        "then a description, and links under `## Links`.",
        "- An epic: `/board/<PROJECT>/<KEY>/epic.md`, where KEY is the project's next epic key (its project.md says "
        f"which), with `title` and optionally `team` ({teams}) and `target` (a date in words).",
        "- A project: `/board/<KEY>/project.md`, KEY two or three capitals, with `name`.",
        "",
        "Nothing is deleted: an issue that is finished moves to done.",
        "",
        "## Now",
        "",
        f"{len(board['projects'])} projects, {len(board['epics'])} epics, {len(open_issues)} open issues, version "
        f"{board.get('version', 0)}.",
        "",
        "| Project | Name | Health | Epics | Open | Inbox |",
        "|---|---|---|---|---|---|",
    ]
    lines += [_project_row(board, p, open_issues) for p in board["projects"]]
    if waiting:
        lines += ["", "Waiting on an answer:", ""]
        lines += [f"- #{i['id']} ({issue_path(i)}): {_question(i['ask'])}" for i in waiting]
    if actor is not None:
        mine = sorted((i for i in open_issues if i.get("assignee") == actor),
                      key=lambda i: (i.get("priority", DEFAULT_PRIORITY), i["id"]))
        lines += ["", f"## Assigned to {actor}", ""]
        lines += [f"- #{i['id']} ({issue_path(i)}): {i.get('status', '')}, P{i.get('priority', DEFAULT_PRIORITY)}, "
                  f"{_one_line(i.get('title'))}" + (f"; waits on: {_question(i['ask'])}" if i.get("ask") else "")
                  for i in mine] or [f"No open issue is assigned to {actor}."]
    return "\n".join(lines) + "\n"


def _project_row(board, project, open_issues):
    """A project's row in the README: its epics, its open issues and how many of those wait in its inbox."""
    key = project["key"]
    mine = [i for i in open_issues if i.get("project") == key]
    epics = sum(1 for e in board["epics"] if e.get("project") == key)
    inbox = sum(1 for i in mine if i.get("status") == "inbox")
    return f"| {key} | {project.get('name', '')} | {project.get('health', '')} | {epics} | {len(mine)} | {inbox} |"


def render(board, actor=None):
    """Every file of the board, by path under the mount: `{path: (text, modified_at)}`. With `actor`, the README lists
    the open issues assigned to it."""
    at = board.get("updatedAt", "")
    files = {"/README.md": (render_readme(board, actor), at)}
    for p in board["projects"]:
        files[f"/{p['key']}/project.md"] = (render_project(board, p), p.get("createdAt", ""))
    for e in board["epics"]:
        files[f"/{e.get('project', '')}/{e['key']}/epic.md"] = (render_epic(board, e), e.get("createdAt", ""))
    for i in board["issues"]:
        files[issue_path(i)] = (render_issue(i), i.get("updatedAt") or i.get("createdAt", ""))
    return files


# ---- reading a file back ----

def parse(text):
    """An issue file → (fields, description, links as [(url, label)], thread turns as text). Raises Unparsed."""
    lines = text.replace("\r\n", "\n").split("\n")
    fields, end = _front_matter(lines)
    body = lines[end + 1:]
    # headings start the line: a comment's lines are indented, so its text never reads as one
    thread_at = _last_heading(body, "## Thread")
    links_at = _last_heading(body[:thread_at], "## Links")
    description_end = links_at if links_at is not None else thread_at if thread_at is not None else len(body)
    description = "\n".join(body[:description_end]).strip()
    links = _links(body[links_at + 1:thread_at]) if links_at is not None else []
    turns = _turns(body[thread_at + 1:]) if thread_at is not None else []
    return fields, description, links, turns


def _front_matter(lines):
    """The `field: value` lines between the file's two --- lines (names lowercased), and where the second is."""
    if not lines or lines[0].strip() != "---":
        raise Unparsed("an issue file starts with front matter: a --- line, `field: value` lines, and a --- line")
    end = next((n for n in range(1, len(lines)) if lines[n].strip() == "---"), None)
    if end is None:
        raise Unparsed("the front matter has no closing --- line")
    fields = {}
    for line in lines[1:end]:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        name, colon, value = line.partition(":")
        if not colon:
            raise Unparsed(f"front matter lines are `field: value`, not {line.strip()!r}")
        fields[name.strip().lower()] = value.strip()
    return fields, end


def _last_heading(lines, heading):
    at = [n for n, line in enumerate(lines) if line.rstrip() == heading]
    return at[-1] if at else None


def _links(lines):
    """`- <url>` and `- <url> (<label>)` lines → [(url, label)]; other lines aren't links."""
    links = []
    for line in lines:
        if not line.strip().startswith("- "):
            continue
        url, _, label = line.strip()[2:].strip().partition(" ")
        label = label.strip()
        if label.startswith("(") and label.endswith(")"):
            label = label[1:-1].strip()
        links.append((url, label))
    return links


def _turns(lines):
    """The thread's turns: a `- ` line starts one and its indented lines go on with it; an unbulleted line is a
    turn of its own."""
    turns = []
    for line in lines:
        if line.startswith("- "):
            turns.append([line[2:]])
        elif line.startswith("  ") and turns:
            turns[-1].append(line[2:])
        elif not line.strip():
            if turns:
                turns[-1].append("")
        else:
            turns.append([line.strip()])
    return ["\n".join(turn).rstrip() for turn in turns]


def _priority(value):
    m = re.fullmatch(r"[Pp]?\s*(\d+)", value.strip())
    if not m:
        raise Unparsed(f"priority is P0, P1, P2 or P3, not {value!r}")
    return int(m.group(1))


def _status(value):
    value = value.strip().lower()
    return STATUS_WORDS.get(value, value)


def _value(name, value):
    """A front-matter value as the board's intents take it. Raises Unparsed for a priority that isn't one."""
    if name == "priority":
        return _priority(value)
    if name == "status":
        return _status(value)
    return value.lower() if name == "kind" else value


def edit_intents(issue, text):
    """The intents that make `issue` what `text` (its file, edited) says. Raises Unparsed."""
    fields, description, links, turns = parse(text)
    before, _, before_links, before_turns = parse(render_issue(issue))
    _check_fields(fields, before)
    changed = {name: fields[name] for name in EDITABLE if name in fields and fields[name] != before[name]}
    n, intents = issue["id"], []
    edit = _edit_fields(changed, description, issue)
    if edit:
        intents.append({"intent": "edit_issue", "id": n, **edit})
    if "status" in changed and _status(changed["status"]) != _status(before["status"]):
        intents.append({"intent": "move_issue", "id": n, "to": _status(changed["status"])})
    if "assignee" in changed:
        intents.append({"intent": "assign_issue", "id": n, "who": changed["assignee"]})
    intents += _link_intents(n, links, before_links)
    return intents + _comment_intents(n, turns, before_turns)


def _check_fields(fields, before):
    """Refuse a field an issue doesn't have, and a change to one the board keeps."""
    unknown = sorted(set(fields) - set(EDITABLE) - set(READ_ONLY))
    if unknown:
        raise Unparsed(f"no field {', '.join(unknown)}: an issue's fields are {', '.join(EDITABLE)}")
    for name in READ_ONLY:
        if name in fields and fields[name] != before.get(name, ""):
            raise Unparsed(f"{name} is the board's; it can't be changed in the file")


def _edit_fields(changed, description, issue):
    """What `edit_issue` carries: the changed fields it takes, then the description if that changed."""
    edit = {}
    for name in ("title", "kind", "reviewer", "branch", "priority", "epic"):
        if name not in changed:
            continue
        if name == "epic" and not changed[name]:
            raise Unparsed("an issue filed under an epic stays under one; give another epic's key")
        edit[name] = _value(name, changed[name])
    if description != (issue.get("description") or "").strip():
        edit["description"] = description
    return edit


def _link_intents(n, links, before_links):
    """`unlink_issue` for each address taken out, then `link_issue` for each new one (with its first label)."""
    urls, before_urls = [u for u, _ in links], [u for u, _ in before_links]
    intents = [{"intent": "unlink_issue", "id": n, "url": u} for u in before_urls if u not in urls]
    seen = set(before_urls)
    for url, label in links:
        if url not in seen:
            seen.add(url)
            intents.append({"intent": "link_issue", "id": n, "url": url, **({"label": label} if label else {})})
    return intents


def _comment_intents(n, turns, before_turns):
    """A `comment_issue` for each turn added at the thread's end; the earlier turns stay as they were."""
    if turns[:len(before_turns)] != before_turns:
        raise Unparsed("the thread's earlier turns can't be changed; add a `- ` line at its end to comment")
    return [{"intent": "comment_issue", "id": n, "text": t} for t in turns[len(before_turns):] if t.strip()]


def new_issue_intents(project, epic, number, text):
    """The intents that file the issue a new file at `/<project>/<epic or inbox>/<number>.md` describes."""
    fields, description, links, _ = parse(text)
    allowed = ("title", "kind", "priority", "status", "assignee", "reviewer", "branch")
    unknown = sorted(set(fields) - set(allowed) - {"id", "project", "epic"})
    if unknown:
        raise Unparsed(f"no field {', '.join(unknown)}: a new issue takes {', '.join(allowed)}")
    if not fields.get("title"):
        raise Unparsed("a new issue needs a title in its front matter: `title: ...`")
    add = {"intent": "add_issue", "id": number, "title": fields["title"], "description": description,
           "links": [u for u, label in links if not label]}
    add.update({"project": project} if epic == "inbox" else {"epic": epic})
    add.update({name: _value(name, fields[name]) for name in ("kind", "status", "assignee", "priority")
                if fields.get(name)})
    intents = [add]
    extra = {name: fields[name] for name in ("reviewer", "branch") if fields.get(name)}
    if extra:
        intents.append({"intent": "edit_issue", "id": number, **extra})
    # a link with a label goes on with link_issue, which keeps it
    return intents + [{"intent": "link_issue", "id": number, "url": u, "label": label} for u, label in links if label]


def _front(text, allowed, required):
    fields, _, _, _ = parse(text)
    unknown = sorted(set(fields) - set(allowed))
    if unknown:
        raise Unparsed(f"no field {', '.join(unknown)}: this file takes {', '.join(allowed)}")
    if not fields.get(required):
        raise Unparsed(f"it needs `{required}:` in its front matter")
    return fields


class BoardBackend(BackendProtocol):
    """The board (`backend.board.Board`) as files; changes are made as `actor` (the team, an agent's name)."""

    def __init__(self, board, *, actor):
        self.board, self.actor = board, actor

    def _snapshot(self):
        view = self.board.view()
        return view, {path: {"content": text, "encoding": "utf-8", "created_at": at, "modified_at": at}
                      for path, (text, at) in render(view, self.actor).items()}

    def _files(self, result_type):
        try:
            return self._snapshot()[1], None
        except Exception as exc:  # the database: say so, as the result
            return None, result_type(error=f"the board can't be read ({exc})")

    def _change(self, intents, result_type, path, **done):
        try:
            self.board.change(intents, actor=self.actor)
        except BoardRefusal as exc:
            return result_type(error=f"the board refused it: {exc.detail}")
        except Exception as exc:
            return result_type(error=f"the board can't be changed ({exc})")
        return result_type(path=path, **done)

    # reads
    def ls(self, path):
        files, failed = self._files(LsResult)
        if failed:
            return failed
        prefix = path if path.endswith("/") else path + "/"
        entries, dirs = [], set()
        for key, data in files.items():
            if key.startswith(prefix):
                rest = key[len(prefix):]
                if "/" in rest:
                    dirs.add(prefix + rest.split("/")[0] + "/")
                else:
                    entries.append({"path": key, "is_dir": False, "size": len(data["content"]),
                                    "modified_at": data["modified_at"]})
        entries += [{"path": d, "is_dir": True, "size": 0, "modified_at": ""} for d in sorted(dirs)]
        return LsResult(entries=sorted(entries, key=lambda e: e["path"]))

    def read(self, file_path, offset=0, limit=2000):
        files, failed = self._files(ReadResult)
        if failed:
            return failed
        if file_path not in files:
            return ReadResult(error=f"File '{file_path}' not found")
        return slice_read_response(files[file_path], offset, limit)

    def grep(self, pattern, path=None, glob=None, *, max_count=None):
        files, failed = self._files(GrepResult)
        return failed or grep_matches_from_files(files, pattern, path if path is not None else "/", glob,
                                                 max_count=max_count)

    def glob(self, pattern, path=None):
        files, failed = self._files(GlobResult)
        if failed:
            return failed
        try:
            found = _glob_search_files(files, pattern, path)
        except ValueError as exc:
            return GlobResult(error=str(exc))
        if found == "No files found":
            return GlobResult(matches=[])
        return GlobResult(matches=[{"path": p, "is_dir": False, "size": len(files[p]["content"]),
                                    "modified_at": files[p]["modified_at"]} for p in found.split("\n") if p in files])

    def download_files(self, paths):
        files, failed = self._files(LsResult)
        if failed:
            return [FileDownloadResponse(path=p, error=failed.error) for p in paths]
        return [FileDownloadResponse(path=p, content=files[p]["content"].encode()) if p in files
                else FileDownloadResponse(path=p, error="file_not_found") for p in paths]

    # changes
    def write(self, file_path, content):
        try:
            view, files = self._snapshot()
        except Exception as exc:
            return WriteResult(error=f"the board can't be read ({exc})")
        if file_path in files:
            return WriteResult(error=f"{file_path} is on the board already: change it with edit_file")
        try:
            if m := _ISSUE.fullmatch(file_path):
                project, epic, number = m.group(1), m.group(2), int(m.group(3))
                if number != view["nextId"]:
                    return WriteResult(error=f"the board's next issue is #{view['nextId']}: write "
                                             f"/{project}/{epic}/{view['nextId']}.md")
                home = next((e.get("project") for e in view["epics"] if e["key"] == epic), project)
                if home != project:
                    return WriteResult(error=f"{epic} is in {home}: write /{home}/{epic}/{number}.md")
                intents = new_issue_intents(project, epic, number, content)
            elif m := _EPIC.fullmatch(file_path):
                fields = _front(content, ("title", "team", "target"), "title")
                intents = [{"intent": "add_epic", "project": m.group(1), "key": m.group(2), **fields}]
            elif m := _PROJECT.fullmatch(file_path):
                fields = _front(content, ("name",), "name")
                intents = [{"intent": "add_project", "key": m.group(1), "name": fields["name"]}]
            else:
                return WriteResult(error="the board's new files are /<PROJECT>/<EPIC>/<N>.md, /<PROJECT>/inbox/<N>.md, "
                                         "/<PROJECT>/<EPIC>/epic.md and /<PROJECT>/project.md (README.md says more)")
        except Unparsed as exc:
            return WriteResult(error=f"{file_path}: {exc}")
        return self._change(intents, WriteResult, file_path)

    def edit(self, file_path, old_string, new_string, replace_all=False):
        try:
            view, files = self._snapshot()
        except Exception as exc:
            return EditResult(error=f"the board can't be read ({exc})")
        if file_path not in files:
            return EditResult(error=f"Error: File '{file_path}' not found")
        issue = next((i for i in view["issues"] if issue_path(i) == file_path), None)
        if issue is None:
            return EditResult(error=f"{file_path} is written by the board: change an issue's file, or write a new file "
                                    "(README.md says how)")
        replaced = perform_string_replacement(files[file_path]["content"], old_string, new_string, replace_all)
        if isinstance(replaced, str):
            return EditResult(error=replaced)
        try:
            intents = edit_intents(issue, replaced[0])
        except Unparsed as exc:
            return EditResult(error=f"{file_path}: {exc}")
        if not intents:
            return EditResult(error=f"that edit changes nothing the board keeps on #{issue['id']}")
        return self._change(intents, EditResult, file_path, occurrences=int(replaced[1]))

    def upload_files(self, files):
        out = []
        for path, body in files:
            try:
                text = body.decode()
            except UnicodeDecodeError:
                out.append(FileUploadResponse(path=path, error="the board takes text files"))
                continue
            done = self.write(path, text)
            out.append(FileUploadResponse(path=path, error=done.error))
        return out

    def delete(self, file_path):
        return DeleteResult(error="the board keeps every issue: move it to done, or to the backlog")
