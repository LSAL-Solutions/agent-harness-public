"""HarnessContext: what an agent's context holds, and how it is kept inside its model's window.

Deep Agents manages context with its own pieces (docs.langchain.com/oss/python/deepagents/context-engineering),
and this class sizes and hands them out:

| Piece | What it does | Sized by |
|---|---|---|
| `RunContext` (`context_schema`) | who a run is for, passed as `context=` and seen by every tool, middleware and subagent | the run |
| offloading (`FilesystemMiddleware`) | a tool result or a message too large for the context is saved to the backend and replaced by its path and a preview | 15% of the budget, 40% for a person's message, never more than Deep Agents' own 20,000 and 50,000 |
| summarization (`SummarizationMiddleware`) | at the trigger, older messages are summarized; the first task brief and last 10% remain in context; full history is kept at `/conversation_history/` | trigger at 85% of the budget, keep the last 10% |
| `compact_conversation` (`compaction=True`) | the agent compacts on its own, between tasks | the same engine and state |

The **budget** is the agent's own model's `max_input_tokens` (the served window less the reply's reserve): each
agent is managed for its own model. Super's agents get Super's window, and Omni's agents get Omni's. A subagent on
another model gets its own sizing (`subagent(spec, model, card)`). A turn moves to another model (Switchyard) only
when the context fits there (`ModelCard.fits`).

Deep Agents' own defaults assume a model profile; without one it summarizes at 170,000 tokens, past every window
but Super's, and offloads at 20,000, most of Omni's. Offloading is capped at the stock thresholds because a
large window is no reason to keep a 150,000-token tool result inline.

The summarizer is the agent's own model: the summary prompt holds the messages it summarizes, so a model with a
smaller window can't summarize a larger one's context.

The middleware share the stock ones' names (`FilesystemMiddleware`, `SummarizationMiddleware`), so passing them to
`create_deep_agent(middleware=...)` or a subagent's `middleware` replaces the stock ones in place.
"""

from dataclasses import dataclass

OFFLOAD, OFFLOAD_MAX = 0.15, 20_000          # Deep Agents' tool_token_limit_before_evict
HUMAN_OFFLOAD, HUMAN_OFFLOAD_MAX = 0.40, 50_000  # and human_message_token_limit_before_evict
TRIGGER = 0.85
KEEP = 0.10


@dataclass(frozen=True)
class RunContext:
    """Who and what a run is for. Deep Agents' runtime context (`context_schema`): passed as `context=` on
    `invoke`, read by tools as `runtime.context`, and given to every subagent. Never shown to the model unless a
    tool or middleware puts it there."""

    tenant_id: str
    team_id: str
    platform_id: str | None = None     # a platform's run
    visitor_id: str | None = None      # its visitor
    acting_for: str | None = None      # the person (email) or platform the run acts for


class HarnessContext:
    """An agent's context settings, sized to its model's window."""

    context_schema = RunContext

    def __init__(self, card, *, backend, compaction=False):
        """`card`: the agent's model (`ModelCard`, with its served window). `backend`: the agent's backend, where
        offloaded results and the conversation history go."""
        self.card, self.backend, self.compaction = card, backend, compaction
        self.budget = card.max_input_tokens()
        self.offload_tokens = min(int(self.budget * OFFLOAD), OFFLOAD_MAX)
        self.human_tokens = min(int(self.budget * HUMAN_OFFLOAD), HUMAN_OFFLOAD_MAX)
        self.trigger_tokens = int(self.budget * TRIGGER)
        self.keep_tokens = int(self.budget * KEEP)

    def filesystem(self, tool_descriptions=None):
        """Offloading: the stock `FilesystemMiddleware` with thresholds sized to the budget."""
        from deepagents.middleware import FilesystemMiddleware
        return FilesystemMiddleware(backend=self.backend, tool_token_limit_before_evict=self.offload_tokens,
                                    human_message_token_limit_before_evict=self.human_tokens,
                                    custom_tool_descriptions=dict(tool_descriptions or {}))

    def summarization(self, model):
        """Summarization on `model`, keeping the first task brief and last 10% at an 85% trigger."""
        import logging
        from deepagents.middleware.summarization import SummarizationMiddleware
        from langchain.agents.middleware.internal_call_transformer import internal_call_metadata
        from langchain_core.messages import HumanMessage
        from langchain_core.messages.utils import get_buffer_string, trim_messages

        trigger, keep = ("tokens", self.trigger_tokens), ("tokens", self.keep_tokens)
        trim_tokens = max(self.budget - self.keep_tokens - 4096, min(4000, self.budget // 2))
        logger = logging.getLogger(__name__)
        placeholder = "Previous conversation was too long to summarize."

        class HarnessSummarizationMiddleware(SummarizationMiddleware):
            @property
            def name(self):
                return "SummarizationMiddleware"

            def _partition_messages(self, conversation_messages, cutoff_index):
                summarized, preserved = super()._partition_messages(conversation_messages, cutoff_index)
                task_brief = next((message for message in conversation_messages
                                   if isinstance(message, HumanMessage) and not self._is_summary_message(message)), None)
                if task_brief is not None and not any(message is task_brief for message in preserved):
                    summarized = [message for message in summarized if message is not task_brief]
                    preserved = [task_brief, *preserved]
                return summarized, preserved

            def _fallback_summary_messages(self, messages):
                helper = self._lc_helper
                recent = trim_messages(messages, max_tokens=trim_tokens, token_counter=helper.token_counter,
                                       strategy="last", allow_partial=True, include_system=True)
                return recent or messages[-15:]

            def _fallback_summary(self, messages):
                recent = self._fallback_summary_messages(messages)
                if not recent:
                    return "Recent conversation history was unavailable for summarization."
                formatted = get_buffer_string(recent, format="xml")
                response = self._lc_helper._summary_model.invoke(
                    self._lc_helper.summary_prompt.format(messages=formatted).rstrip(),
                    config={"metadata": {"lc_source": "summarization", **internal_call_metadata()}},
                )
                summary = response.text.strip()
                return summary if summary and summary != placeholder else formatted

            async def _afallback_summary(self, messages):
                recent = self._fallback_summary_messages(messages)
                if not recent:
                    return "Recent conversation history was unavailable for summarization."
                formatted = get_buffer_string(recent, format="xml")
                response = await self._lc_helper._summary_model.ainvoke(
                    self._lc_helper.summary_prompt.format(messages=formatted).rstrip(),
                    config={"metadata": {"lc_source": "summarization", **internal_call_metadata()}},
                )
                summary = response.text.strip()
                return summary if summary and summary != placeholder else formatted

            def _create_summary(self, messages_to_summarize):
                summary = super()._create_summary(messages_to_summarize)
                if summary and summary != placeholder:
                    return summary
                logger.warning("Summarization produced no usable summary; retrying recent history without start_on")
                return self._fallback_summary(messages_to_summarize)

            async def _acreate_summary(self, messages_to_summarize):
                summary = await super()._acreate_summary(messages_to_summarize)
                if summary and summary != placeholder:
                    return summary
                logger.warning("Summarization produced no usable summary; retrying recent history without start_on")
                return await self._afallback_summary(messages_to_summarize)

        return HarnessSummarizationMiddleware(
            model, backend=self.backend, trigger=trigger, keep=keep,
            trim_tokens_to_summarize=trim_tokens,
            truncate_args_settings={"trigger": trigger, "keep": keep},
        )

    def middleware(self, model, *, tool_descriptions=None):
        """The context middleware for an agent on `model`: offloading, summarization, and the compaction tool when
        asked for. They replace the stock ones by name."""
        summarization = self.summarization(model)
        pieces = [self.filesystem(tool_descriptions), summarization]
        if self.compaction:
            from deepagents.middleware.summarization import SummarizationToolMiddleware
            pieces.append(SummarizationToolMiddleware(summarization))
        return pieces

    def sized(self, card):
        """The same settings for another model's agent."""
        return HarnessContext(card, backend=self.backend, compaction=self.compaction)

    def subagent(self, spec, model, card=None):
        """A subagent spec with context management sized to its model (`card`, by default this agent's): Deep
        Agents' subagents don't inherit middleware."""
        context = self if card is None else self.sized(card)
        return {**spec, "middleware": [*context.middleware(model), *spec.get("middleware", ())]}
