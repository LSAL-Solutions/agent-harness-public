"""What a rubric's grader is shown of the run (`agents.capabilities.rubric_grader`): the agent's final answer, whole.

Deep Agents' `RubricMiddleware` shows its grader the run's transcript with each message cut to 4,000 characters
(`_MAX_TRANSCRIPT_CHARS_PER_MESSAGE`), which keeps a tool's long output from swelling the grader's prompt. The cut also
takes the final answer. A Quantlay game report runs 9,000-12,000 characters, so the grader saw its first third, asked
for "the complete JSON" every round, and every report ended `max_iterations_reached`, unpublished (92 runs by
2026-10-15). `WholeFinalAnswer`, the grader's `prepare_messages_for_grader`, hands it the final answer as consecutive
parts, each within the cut and labelled in order; every other message stays as the SDK cuts it.
"""

from langchain_core.messages import AIMessage

try:  # the SDK's own cut, so the parts follow it if it changes
    from deepagents.middleware.rubric import _MAX_TRANSCRIPT_CHARS_PER_MESSAGE as CUT
except ImportError:  # pragma: no cover - an SDK that renamed it
    CUT = 4_000

LABEL_ROOM = 64  # the line each part starts with: "(final answer, part 2 of 3)"


class WholeFinalAnswer:
    """`prepare_messages_for_grader`: the run's final answer (its last reply that calls no tool), when longer than the
    SDK's cut, as parts of at most `size` characters that read back to it exactly, in order."""

    def __init__(self, size=CUT - LABEL_ROOM):
        if size < 1:
            raise ValueError("a part holds at least one character")
        self.size = size

    def __call__(self, messages):
        messages = list(messages)
        found = self.final(messages)
        if found is None:
            return messages
        at, answer = found
        text = self.text(answer)
        if len(text) <= CUT:
            return messages
        pieces = [text[start:start + self.size] for start in range(0, len(text), self.size)]
        parts = [AIMessage(content=f"(final answer, part {n} of {len(pieces)})\n{piece}", name=answer.name)
                 for n, piece in enumerate(pieces, 1)]
        return [*messages[:at], *parts, *messages[at + 1:]]

    @staticmethod
    def final(messages):
        """The run's final answer and where it is: its last reply that calls no tool; None before it has one."""
        for at in range(len(messages) - 1, -1, -1):
            message = messages[at]
            if isinstance(message, AIMessage) and not message.tool_calls:
                return at, message
        return None

    @staticmethod
    def text(message):
        """The reply's text, as the SDK reads it: its text blocks, in order."""
        return "".join(block.get("text", "") for block in message.content_blocks if block.get("type") == "text")
