"""Final-response safeguards for reader-facing agents."""

import re

from langchain.agents.middleware import AgentMiddleware
from langchain_core.messages import AIMessage

REFUSAL = ("I can’t recommend a pick or wager. I can offer a supported, non-wager read of the available team or "
           "player performance evidence instead.")
WAGER_RECOMMENDATION = re.compile(
    r"\b(?:best\s+bet|back\s+the\b|take\s+the\s+(?:over|under)|"
    r"(?:my|our)\s+pick\b|(?:i'd|i\s+would)\s+(?:pick|take)\b|"
    r"(?:bet|wager)\s+on\b|(?:it's|it\s+is|is|are|looks\s+like|feels\s+like)\s+(?:a\s+)?lock\b|"
    r"lock\s+(?:of\s+the\s+(?:week|day)|it\s+in))\b",
    re.IGNORECASE,
)


class ReaderWagerGuard(AgentMiddleware):
    """Replace reader-facing final replies that recommend a wager."""

    def after_model(self, state, runtime):
        last = next((message for message in reversed(state["messages"]) if isinstance(message, AIMessage)), None)
        if last is None or last.tool_calls or not WAGER_RECOMMENDATION.search(last.text):
            return None
        return {"messages": [last.model_copy(update={"content": REFUSAL})]}
