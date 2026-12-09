"""A run that follows a shipped workflow (`backend.workflows`): its input names one, `{"workflow": "skill-corpus",
"messages": [...]}`, from a schedule or any caller.

Before the agent starts, the workflow's steps become the run's to-do list (`todos`, which LangChain's
`TodoListMiddleware` keeps) and its rubric the run's `rubric` (which Deep Agents' `RubricMiddleware` grades the
answer against), in place of the record's own rubric. A rubric the run brought itself stays. `workflow` asks for one
run: it is cleared once followed, so a follow-up on the thread keeps its to-do list where the agent left it, and its
rubric until a run brings another (a checkpointed thread keeps both).

Each model call's system prompt then names the workflow, where to read it, the steps the to-do list started with,
and the rubric the answer is graded against. None of that changes during the run, so the prompt's prefix stays
cached; the agent keeps the to-do list current itself, with `write_todos`.
"""

from typing import Annotated, NotRequired

from langchain.agents.middleware import AgentMiddleware
from langchain.agents.middleware.todo import Todo
from langchain.agents.middleware.types import AgentState, PrivateStateAttr
from langchain_core.messages import SystemMessage

from agent_harness.backend.workflows import load

PAGE = 100  # the lines the file reader returns at a time (read_file's default)


class WorkflowState(AgentState):
    workflow: NotRequired[str | None]
    """The shipped workflow this run follows (a run's input)."""
    rubric: NotRequired[str]
    todos: NotRequired[list[Todo]]
    _workflow: NotRequired[Annotated[str, PrivateStateAttr]]
    _workflow_rubric: NotRequired[Annotated[str, PrivateStateAttr]]


class FollowWorkflow(AgentMiddleware):
    """Starts a run that names a workflow with its to-do list and rubric, and tells the model which it follows."""

    state_schema = WorkflowState

    def __init__(self, record_rubric=None):
        """`record_rubric`: the record's own rubric, which a workflow's replaces for the run."""
        super().__init__()
        self.record_rubric = record_rubric

    def before_agent(self, state, runtime):
        name = state.get("workflow")
        if not name:
            return None
        flow = load(name)
        update = {"workflow": None, "_workflow": flow.name,
                  "todos": [{"content": step, "status": "pending"} for step in flow.todos]}
        if flow.rubric and state.get("rubric") in (None, "", self.record_rubric, state.get("_workflow_rubric")):
            update["rubric"] = update["_workflow_rubric"] = flow.rubric
        return update

    async def abefore_agent(self, state, runtime):
        return self.before_agent(state, runtime)

    def _pages(self, flow):
        """What to say about a file longer than one page of the reader: its later sections hold rules (a delivery
        contract, say) that the first page doesn't, and a run that read only that page wrote an answer the datastore
        refused (quantlay-game-report, 2026-10-15)."""
        if flow.lines <= PAGE:
            return ""
        offsets = ", ".join(str(at) for at in range(PAGE, flow.lines, PAGE))
        return (f" It is {flow.lines} lines and the file reader returns {PAGE} at a time: read every page to the end "
                f"(offset {offsets}); its later sections hold rules the first page doesn't.")

    def _told(self, request):
        name = request.state.get("_workflow")
        if not name:
            return request
        flow = load(name)
        steps = "\n".join(f"{i}. {step}" for i, step in enumerate(flow.todos, start=1))
        text = (f"<workflow>\nThis thread follows the {flow.name} workflow: {flow.description} Read {flow.path} "
                f"before you start, and follow it.{self._pages(flow)} Your to-do list started with its steps; keep it "
                f"current with write_todos as you work:\n{steps}")
        rubric = request.state.get("rubric")
        if rubric:
            text += f"\nYour answer is graded against this rubric:\n{rubric}"
        text += "\n</workflow>"
        if request.system_message is not None:
            content = [*request.system_message.content_blocks, {"type": "text", "text": f"\n\n{text}"}]
        else:
            content = [{"type": "text", "text": text}]
        return request.override(system_message=SystemMessage(content=content))

    def wrap_model_call(self, request, handler):
        return handler(self._told(request))

    async def awrap_model_call(self, request, handler):
        return await handler(self._told(request))
