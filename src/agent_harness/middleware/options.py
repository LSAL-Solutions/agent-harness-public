"""Middleware an agent's record turns on (`AgentVersion.middleware`), where LangChain's own needs a harness edge.

- `FrontierToolSearch`: LangChain's `ProviderToolSearchMiddleware` on the calls whose model has server-side tool
  search (Anthropic's, OpenAI's): there the named tools are deferred and found by search. A routed agent's other
  calls go to the vLLM fleet, which has no tool search, so they keep every tool as it is rather than fail.
- `RecordRubric`: the record's rubric as the run's `rubric`, which Deep Agents' `RubricMiddleware` grades the
  answer against, when the run doesn't bring its own.
"""

from deepagents.middleware.rubric import RubricState
from langchain.agents.middleware import AgentMiddleware, ProviderToolSearchMiddleware
from langchain.agents.middleware.provider_tool_search import _SERVER_TOOL_SEARCH_TOOLS, _get_model_provider
from langchain_core.tools import BaseTool


class FrontierToolSearch(ProviderToolSearchMiddleware):
    """Provider tool search on the calls that can use it, and every tool as it is on the others. Of the tools it
    defers, the ones a call doesn't carry (a tool selector may have left them out) are skipped, not an error."""

    def _prepare_request(self, request):
        if _get_model_provider(request.model, request.runtime) not in _SERVER_TOOL_SEARCH_TOOLS:
            return request
        bound = {tool.name for tool in request.tools if isinstance(tool, BaseTool)}
        here = ProviderToolSearchMiddleware(searchable_tools=sorted(self.searchable_tool_names & bound))
        return here._prepare_request(request)


class RecordRubric(AgentMiddleware):
    """The agent's own rubric for a run that names none."""

    state_schema = RubricState

    def __init__(self, rubric):
        super().__init__()
        self.rubric = rubric

    def before_agent(self, state, runtime):
        return None if state.get("rubric") else {"rubric": self.rubric}

    async def abefore_agent(self, state, runtime):
        return self.before_agent(state, runtime)
