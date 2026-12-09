"""The shipped workflows (`src/agent_harness/workflows/`): read-only at `/workflows/` for an agent with the
`workflows` memory scope (`agents.capabilities.Memory`), and read here for a run that follows one
(`middleware.workflows`).

A workflow is a directory with a `WORKFLOW.md`: YAML frontmatter, then the instructions the agent reads.

| Field | What |
|---|---|
| `name` | the directory's name |
| `description` | what it produces |
| `agent` | the agent that runs it |
| `todos` | its steps: a run that follows it starts with them as its to-do list |
| `rubric` | optional: what the run's answer is graded against, in place of the agent record's own rubric |
| `publish` | optional: where the agent's `publish_report` call sends its report, `{target, function}` (`tools.publish`) |
"""

import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import yaml

WORKFLOWS_DIR = Path(__file__).resolve().parent.parent / "workflows"
WORKFLOWS_PREFIX = "/workflows/"
NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,62}")
FIELDS = {"name", "description", "agent", "todos", "rubric", "publish"}
FUNCTION = re.compile(r"[a-z_][a-z0-9_]{0,62}\.[a-z_][a-z0-9_]{0,62}")  # schema.function


def workflows_backend():
    from deepagents.backends.filesystem import FilesystemBackend
    return FilesystemBackend(root_dir=WORKFLOWS_DIR, virtual_mode=True)


@dataclass(frozen=True)
class Workflow:
    name: str
    description: str
    agent: str
    todos: tuple
    rubric: str | None
    instructions: str
    publish: dict | None = None  # {"target": "quantlay-reports", "function": "writer.publish_game_report"}
    lines: int = 0  # the file's length, so the agent knows how many pages of it to read

    @property
    def path(self):
        return f"{WORKFLOWS_PREFIX}{self.name}/WORKFLOW.md"


def parse(name, text):
    """A `WORKFLOW.md`'s text as a `Workflow`, checked."""
    match = re.match(r"---\n(.*?)\n---\n?(.*)", text, re.DOTALL)
    if match is None:
        raise ValueError(f"workflow {name}: WORKFLOW.md starts with YAML frontmatter between --- lines")
    head = yaml.safe_load(match.group(1))
    if not isinstance(head, dict):
        raise ValueError(f"workflow {name}: the frontmatter is a mapping")
    unknown = sorted(set(head) - FIELDS)
    if unknown:
        raise ValueError(f"workflow {name}: {', '.join(unknown)} isn't one of {', '.join(sorted(FIELDS))}")
    if head.get("name") != name:
        raise ValueError(f"workflow {name}: its name is its directory's, {name}")
    for key in ("description", "agent"):
        if not isinstance(head.get(key), str) or not head[key].strip():
            raise ValueError(f"workflow {name}: {key} is text")
    todos = head.get("todos")
    if not isinstance(todos, list) or not todos or not all(isinstance(t, str) and t.strip() for t in todos):
        raise ValueError(f"workflow {name}: todos is a list of its steps, each one text (quote a step with ': ' in it)")
    rubric = head.get("rubric")
    if rubric is not None and not (isinstance(rubric, str) and rubric.strip()):
        raise ValueError(f"workflow {name}: rubric is text")
    publish = head.get("publish")
    if publish is not None and not (
            isinstance(publish, dict) and set(publish) == {"target", "function"}
            and isinstance(publish["target"], str) and NAME.fullmatch(publish["target"])
            and isinstance(publish["function"], str) and FUNCTION.fullmatch(publish["function"])):
        raise ValueError(f"workflow {name}: publish is {{target: <name>, function: <schema>.<function>}}")
    return Workflow(name, head["description"].strip(), head["agent"].strip(), tuple(t.strip() for t in todos),
                    rubric.strip() if rubric else None, match.group(2).strip(), dict(publish) if publish else None,
                    text.count("\n") + 1)


def shipped():
    """The shipped workflows' names."""
    return sorted(p.parent.name for p in WORKFLOWS_DIR.glob("*/WORKFLOW.md"))


@cache
def load(name):
    """The shipped workflow `name`."""
    file = WORKFLOWS_DIR / name / "WORKFLOW.md" if isinstance(name, str) and NAME.fullmatch(name) else None
    if file is None or not file.is_file():
        raise LookupError(f"no workflow {name!r}; the shipped ones are {', '.join(shipped()) or 'none'}")
    return parse(name, file.read_text(encoding="utf-8"))
