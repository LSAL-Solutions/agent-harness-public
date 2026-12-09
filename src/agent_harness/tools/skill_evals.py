"""The skill-corpus workflow's corpus tools (with `harness.langsmith`): which agents load a skill library, and a
library's dataset written from typed examples, so the planner never writes the corpus's JSON, picks an agent that
doesn't load the skill, or writes the stock evaluators by hand.

| Tool | What |
|---|---|
| `skill_eval_library` | a shipped library's skills and the agents that load it (each one's kind, description and tenants, and whether it serves this run's tenant), and the agent its examples run on by default; with no library, every library at a glance |
| `skill_eval_examples` | one skill's examples, typed (a request, what a good answer does, its checks), written into the library's `dataset.json` in place of that skill's earlier ones, with the stock evaluators (`skill_used.py`, `trajectory.py`) beside it |

Which agents load a library comes from their records, by the rule the builder gives an agent its skills
(`agents.capabilities`): a library from the record's `skill_sources`; `authoring` with the `user-skills` scope; the
`knowledge` skill with a searchable mount (the `knowledge`, `library` or `libraries` scope, or `harness.knowledge`);
`tensors` with the `tensors` scope or `harness.tensors`. By default an example runs on an agent that loads its
library and serves this run's tenant (`quantlay-desk`, `resume-ask` and `family-assistant` serve tenants of their
own), a single agent before a team, whose members read the skill in threads of their own.
"""

import asyncio
import json
from pathlib import Path
from typing import Literal

from langchain.tools import tool
from pydantic import BaseModel, Field

from agent_harness.backend.skills import (
    SKILLS_DIR,
    library_root,
    library_source,
    skill_libraries,
)

CORPUS = "/knowledge/skill-evals/"
STOCK = Path(__file__).resolve().parent.parent / "workflows" / "skill-corpus" / "evaluators"
CAPABILITY_SKILLS = ("knowledge", "tensors")   # a capability's own skill: a SKILL.md at the top of its directory
SEARCHABLE = {"knowledge", "library", "libraries"}
FOREIGN_TOOLS = {"Bash", "Read", "Write", "Edit", "MultiEdit", "Glob", "Grep", "LS", "WebFetch", "WebSearch", "Task",
                 "TodoWrite", "AskUserQuestion", "NotebookEdit"}   # another agent host's tools: never this harness's
Kind = Literal["task", "near_miss", "edge", "trajectory"]
Verdict = Literal["works", "works with changes", "broken", "not for this harness"]


class Example(BaseModel):
    """One example of a skill: what a person asks, and what a good answer does."""

    kind: Kind = Field(description="task: a request that should use the skill; near_miss: one that sounds close and "
                                   "should not; edge: one that hits a failure from the note's Errors or Harness gaps; "
                                   "trajectory: a task whose tool calls come in a fixed order")
    request: str = Field(min_length=1, description="what the person asks, in their words, with the details they give")
    expected: str = Field(min_length=1, description="what a good answer does, in a sentence or two")
    must: list[str] = Field(min_length=1, description="checks a good answer passes, each one a reviewer can check")
    must_not: list[str] = Field(default_factory=list, description="what a good answer never does")
    expected_trajectory: list[str] = Field(default_factory=list,
                                           description="trajectory examples only: this harness's tool calls, in order")
    agent: str | None = Field(default=None, description="the agent it runs on, one skill_eval_library lists for the "
                                                        "library; leave it out for the library's default")


def library_skills(name):
    """`{skill: its /skills/ directory}` for a shipped library, or for a capability's own skill."""
    if name in CAPABILITY_SKILLS and (SKILLS_DIR / name / "SKILL.md").is_file():
        return {name: f"/skills/{name}/"}
    if name not in skill_libraries():
        raise LookupError(f"no skill library {name!r}: the libraries are {', '.join(all_libraries())}")
    return {p.name: library_source(name) + p.name + "/"
            for p in sorted(library_root(name).iterdir()) if (p / "SKILL.md").is_file()}


def all_libraries():
    return [*skill_libraries(), *(n for n in CAPABILITY_SKILLS if (SKILLS_DIR / n / "SKILL.md").is_file())]


def loads(agent, name):
    """Whether `agent` (a record) is given library `name`'s skills, by the builder's rule (module docstring)."""
    scopes, tools = set(agent.memory), set(agent.tools)
    if library_source(name) in agent.skill_sources:
        return True
    if name == "authoring":
        return "user-skills" in scopes
    if name == "knowledge":
        return bool(scopes & SEARCHABLE) or "harness.knowledge" in tools
    if name == "tensors":
        return "tensors" in scopes or "harness.tensors" in tools
    return False


def tenants(agent):
    metadata = agent.metadata or {}
    return list(metadata.get("memory_tenants") or ([metadata["memory_tenant"]] if metadata.get("memory_tenant") else []))


def candidates(records, name, mine):
    """The agents that load `name`, the default first: serving `mine`, a single agent before a team, then by id."""
    found = [a for a in records if loads(a, name)]
    serves = lambda a: not tenants(a) or mine is None or mine in tenants(a)
    return sorted(found, key=lambda a: (not serves(a), a.kind == "team", a.agent_id)), serves


def _tenant():
    """The tenant of the run calling, or None outside a run."""
    try:
        from langgraph.runtime import get_runtime

        from agent_harness.backend.namespaces import caller
        return caller(get_runtime())[0]
    except Exception:  # outside a graph, or a run that names no one
        return None


def skill_eval_tools(backend, registry=None):
    """The two tools, over the agent's `backend` (where `/knowledge/` is) and the agent `registry` (whose records say
    which agents load what; without one, no agent loads anything and every example's agent is null)."""

    async def records():
        return await asyncio.to_thread(registry.agents) if registry is not None else []

    async def described(name, mine):
        found, serves = candidates(await records(), name, mine)
        agents = [{"agent_id": a.agent_id, "kind": a.kind, "description": a.description, "tenants": tenants(a),
                   "serves_this_tenant": serves(a)} for a in found]
        return {"library": name, "skills": library_skills(name), "agents": agents,
                "default_agent": agents[0]["agent_id"] if agents else None,
                "dataset": f"{CORPUS}{name}/dataset.json"}

    @tool
    async def skill_eval_library(library: str = "") -> str:
        """A shipped skill library's skills and the agents that load it: each agent's kind, description and tenants,
        whether it serves this run's tenant, and the default agent its examples run on. Use it for the index's Agents
        column and to choose each example's agent. With no library, every library: its skills and agents, in short.

        Args:
            library: the library, such as "marketing"; empty for all of them.
        """
        mine = _tenant()
        try:
            if library:
                return json.dumps(await described(library, mine), indent=1)
            everything = await records()
            short = []
            for name in all_libraries():
                found, _ = candidates(everything, name, mine)
                short.append({"library": name, "skills": len(library_skills(name)),
                              "agents": [a.agent_id for a in found], "default_agent": found[0].agent_id if found else None})
            return json.dumps(short, indent=1)
        except LookupError as error:
            return str(error)

    async def current(path):
        reply = (await backend.adownload_files([path]))[0]
        if reply.error or reply.content is None:
            return None, None
        try:
            found = json.loads(reply.content)
        except ValueError as error:
            return None, (reply.content, error)
        return (found if isinstance(found, list) else None), (None if isinstance(found, list) else (reply.content, None))

    @tool
    async def skill_eval_examples(library: str, skill: str, verdict: Verdict, examples: list[Example],
                                  gaps: list[str] | None = None) -> str:
        """Write one skill's examples into its library's eval dataset (/knowledge/skill-evals/<library>/dataset.json),
        in place of the skill's earlier ones, and the stock evaluators beside it (evaluators/skill_used.py and
        trajectory.py). Never write dataset.json yourself: this writes it as the JSON langsmith_upload_dataset takes.
        Give two or three task examples, a near_miss, an edge from the note's Errors, and a trajectory where the
        skill's tool calls come in a fixed order. Each example's agent must be one that loads the library
        (skill_eval_library lists them); left out, it is the library's default.

        Args:
            library: the library, such as "marketing".
            skill: the skill's name in the library, such as "cold-email".
            verdict: the verdict in the skill's note.
            examples: the skill's examples.
            gaps: the harness gaps in the note that its examples meet, each in a few words.
        """
        mine = _tenant()
        try:
            skills = library_skills(library)
        except LookupError as error:
            return f"Not written: {error}"
        if skill not in skills:
            return f"Not written: {library} has no skill {skill!r}; its skills are {', '.join(skills)}"
        examples = [e if isinstance(e, Example) else Example.model_validate(e) for e in examples]
        kinds = [e.kind for e in examples]
        problems = []
        if "task" not in kinds and "trajectory" not in kinds:
            problems.append("give at least one task example: a request that should use the skill")
        if "near_miss" not in kinds:
            problems.append("give a near_miss: a request that sounds close and should not use the skill")
        found, _ = candidates(await records(), library, mine)
        allowed = [a.agent_id for a in found]
        default = allowed[0] if allowed else None
        for n, e in enumerate(examples):
            if e.kind == "trajectory" and not e.expected_trajectory:
                problems.append(f"example {n} is a trajectory with no expected_trajectory")
            if e.kind != "trajectory" and e.expected_trajectory:
                problems.append(f"example {n} ({e.kind}) has an expected_trajectory: only trajectory examples do")
            foreign = sorted(set(e.expected_trajectory) & FOREIGN_TOOLS)
            if foreign:
                problems.append(f"example {n} names another agent host's tools ({', '.join(foreign)}): use this "
                                "harness's (read_file, glob, grep, ls, write_file, edit_file, execute, ...)")
            if e.agent and e.agent not in allowed:
                problems.append(f"example {n} runs on {e.agent}, which doesn't load {library}: "
                                + (f"use one of {', '.join(allowed)}, or leave it out for {default}" if allowed
                                   else "no agent loads it, so leave agent out (the example waits for one)"))
        if problems:
            return "Not written:\n- " + "\n- ".join(problems)
        written = [{"inputs": {"agent": e.agent or default, "messages": [{"role": "user", "content": e.request}]},
                    "outputs": {"skill": f"{library}/{skill}", "should_use_skill": e.kind != "near_miss",
                                "expected": e.expected, "must": list(e.must), "must_not": list(e.must_not),
                                **({"expected_trajectory": list(e.expected_trajectory)} if e.expected_trajectory
                                   else {})},
                    "metadata": {"library": library, "skill": skill, "kind": e.kind, "verdict": verdict,
                                 "gaps": list(gaps or [])}}
                   for e in examples]
        path = f"{CORPUS}{library}/dataset.json"
        kept, broken = await current(path)
        notes = []
        if broken is not None:
            content, error = broken
            await backend.aupload_files([(f"{CORPUS}{library}/dataset.broken.json", content)])
            notes.append(f"the dataset.json there wasn't a JSON array of examples ({error or 'not an array'}): it is "
                         f"kept as dataset.broken.json, and its other skills need their examples written again")
        order = list(skills)
        others = [x for x in kept or [] if ((x.get("metadata") or {}).get("skill") != skill
                                             and (x.get("outputs") or {}).get("skill") != f"{library}/{skill}")]
        dataset = sorted([*others, *written], key=lambda x: order.index((x.get("metadata") or {}).get("skill"))
                         if (x.get("metadata") or {}).get("skill") in order else len(order))
        stock = sorted(STOCK.glob("*.py"))
        files = [(path, json.dumps(dataset, indent=1, ensure_ascii=False).encode()),
                 *((f"{CORPUS}{library}/evaluators/{f.name}", f.read_bytes()) for f in stock)]
        refused = [r for r in await backend.aupload_files(files) if r.error]
        if refused:
            return f"Not written: {refused[0].path}: {refused[0].error}"
        covered = {(x.get("metadata") or {}).get("skill") for x in dataset}
        return json.dumps({
            "written": path, "skill": f"{library}/{skill}", "examples": len(written),
            "agents": sorted({x["inputs"]["agent"] or "null (no agent loads it)" for x in written}),
            "library_examples": len(dataset), "skills_without_examples": [s for s in order if s not in covered],
            "evaluators": [f"{CORPUS}{library}/evaluators/{f.name}" for f in stock], "notes": notes}, indent=1)

    def arguments_to_fix(error):
        """A call whose arguments don't fit the tool, as what to fix."""
        found = [f"{'.'.join(str(p) for p in e.get('loc', ()))}: {e.get('msg')}" for e in error.errors()]
        return ("Not written: the arguments need fixing:\n- " + "\n- ".join(found or [str(error)])
                + "\nCall it as skill_eval_examples(library, skill, verdict, examples, gaps), verdict one of works, "
                  "works with changes, broken, not for this harness, and each example {kind: task|near_miss|edge|"
                  "trajectory, request, expected, must: [at least one check], must_not: [...], expected_trajectory: "
                  "[trajectory only], agent: optional}.")

    skill_eval_examples.handle_validation_error = arguments_to_fix
    skill_eval_library.metadata = {"harness": {"effect": "read"}}
    skill_eval_examples.metadata = {"harness": {"effect": "edit"}}
    return skill_eval_library, skill_eval_examples
