"""Stand-ins shared by the tests."""

import copy
from types import SimpleNamespace

import pytest


class AnthropicWire:
    """Anthropic's API as a script, under `ChatAnthropic`: each request it would send is kept in `requests`, and the next
    scripted reply (or error) answers it. No network, and no key but a made-up one."""

    def __init__(self):
        self.requests, self.script = [], []

    def reply(self, *blocks, stop_reason="end_turn"):
        """The next reply: its content blocks, as Anthropic's API returns them (`{"type": "thinking", ...}`)."""
        from anthropic.types import Message, Usage
        self.script.append(Message(id=f"msg_{len(self.script)}", model="claude-haiku-5-5", role="assistant",
                                   type="message", content=list(blocks), stop_reason=stop_reason,
                                   usage=Usage(input_tokens=10, output_tokens=5)))

    def fail(self, error):
        """The next request fails with `error`."""
        self.script.append(error)

    def create(self, payload):
        self.requests.append(copy.deepcopy(payload))
        found = self.script.pop(0)
        if isinstance(found, BaseException):
            raise found
        return SimpleNamespace(parse=lambda: found)


@pytest.fixture
def anthropic_wire(monkeypatch):
    """`ChatAnthropic` talking to an `AnthropicWire` instead of the network."""
    pytest.importorskip("langchain_anthropic")
    from langchain_anthropic import ChatAnthropic
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-not-a-key")
    wire = AnthropicWire()
    monkeypatch.setattr(ChatAnthropic, "_create", lambda self, payload: wire.create(payload))
    return wire
