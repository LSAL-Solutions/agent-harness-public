# Workflows

A workflow is a piece of work a team runs again and again: its steps, the agent that runs it, and what its result is graded against. Each one is a directory here with a `WORKFLOW.md`: YAML frontmatter, then the instructions the agent reads.

| Field | What |
| --- | --- |
| `name` | the directory's name |
| `description` | what it produces |
| `agent` | the agent that runs it |
| `todos` | its steps; a run that follows it starts with them as its to-do list |
| `rubric` | optional; what the run's answer is graded against |

An agent with the `workflows` memory scope reads this directory at `/workflows/`, read-only (`agents.capabilities.Memory`). A run follows a workflow when its input names one:

```json
{"workflow": "skill-corpus", "messages": [{"role": "user", "content": "Run the skill-corpus workflow."}]}
```

Agent-protocol's schedules (`APS_SCHEDULES`, `input`) or any other caller can start one. The workflow's steps become the run's to-do list. Its rubric replaces the agent record's own for that run, unless the run brought its own rubric. The agent's grader (Deep Agents' `RubricMiddleware`) then checks the answer against it, reading the files the run wrote, and sends it back with what to fix until every criterion passes or `max_iterations` runs out (`middleware.workflows`, `agents.capabilities.Workflows`). On a checkpointed thread, the rubric stays for the follow-ups until a run brings another.

| Workflow | Agent | Produces |
| --- | --- | --- |
| [`skill-corpus`](skill-corpus/WORKFLOW.md) | `general-planner` | Evaluation notes, datasets and evaluators under `/knowledge/skill-evals/`, written from the researchers' summaries and kept out of the read-only libraries agents under test read. |

To add a workflow, make a directory with a `WORKFLOW.md` and give the agent that runs it the `workflows` memory scope. `tests/test_workflows.py` checks every workflow here.
