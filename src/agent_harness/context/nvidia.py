"""The fleet's chat model: `ChatNVIDIA`, streaming with bounded first-byte and total timeouts and keeping vLLM's
token details.

`langchain-nvidia-ai-endpoints` reads a response's `usage` into `usage_metadata` as input, output and total tokens
only. vLLM's `usage` (0.31's `UsageInfo`) says more:
- `prompt_tokens_details.cached_tokens`: the prompt tokens its prefix cache served, on a server run with
  `--enable-prompt-tokens-details`;
- `completion_tokens_details.reasoning_tokens`: how much of the reply was reasoning, on every server with a
  reasoning parser.

`FleetChat` keeps them as LangChain's standard details, `input_token_details.cache_read` and
`output_token_details.reasoning`, on invoked and streamed replies alike. ChatNVIDIA asks vLLM for a stream's usage
(`stream_options.include_usage`). LangChain's `get_usage_metadata_callback`, and agent-protocol's count of each
run's tokens, then show what the prefix cache saved and what reasoning cost, by model.
"""

import asyncio
import json
import time

from langchain_core.language_models.chat_models import (
    agenerate_from_stream,
    generate_from_stream,
)
from langchain_core.messages import AIMessage
from langchain_nvidia_ai_endpoints import ChatNVIDIA
from pydantic import Field, PrivateAttr


class StalledStream(ConnectionError):
    """A reply began and then went silent for longer than the card's `idle_timeout_seconds` (before any tool call: a call's
    arguments arrive whole, so silence there is the model writing them): the connection died, or
    the server dropped the request without ending the stream. The call was not too slow, so this is not a timeout:
    it is tried again (`middleware.recovery.model_retryable`), where waiting out the whole-call timeout is not."""


class _FirstByteSession:
    def __init__(self, session, total_timeout, first_byte_timeout, idle_timeout):
        self.session = session
        self.total_timeout = total_timeout
        self.first_byte_timeout = first_byte_timeout
        self.idle_timeout = idle_timeout

    def post(self, *args, **kwargs):
        deadline = time.monotonic() + self.total_timeout
        if kwargs.get("stream"):
            kwargs["timeout"] = (self.total_timeout, min(self.total_timeout, self.first_byte_timeout))
        response = self.session.post(*args, **kwargs)
        if kwargs.get("stream"):
            iter_lines = response.iter_lines

            def bounded_lines(*line_args, **line_kwargs):
                lines = iter(iter_lines(*line_args, **line_kwargs))
                first, calling = True, False   # calling: a tool call has begun, so its arguments arrive whole
                while True:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise TimeoutError("model generation exceeded its total timeout")
                    raw = response.raw
                    connection = getattr(raw, "_connection", None)
                    socket = getattr(connection, "sock", None)
                    if socket is None:
                        socket = getattr(getattr(getattr(getattr(raw, "_fp", None), "fp", None), "raw", None),
                                         "_sock", None)
                    if socket is not None:
                        wait = self.first_byte_timeout if first else remaining if calling else self.idle_timeout
                        socket.settimeout(min(remaining, wait))
                    silent = False
                    try:
                        line = next(lines)
                    except StopIteration:
                        return
                    except Exception as error:
                        from agent_harness.middleware.recovery import model_timeout
                        if first or calling or not model_timeout(error) or deadline - time.monotonic() <= 0:
                            raise
                        silent = True
                    if silent:  # raised outside the except: the timeout that found it would make this one a timeout
                        raise StalledStream(f"the model's reply went silent for {self.idle_timeout:g}s")
                    first = False
                    calling = calling or b'"tool_calls"' in line
                    yield line

            response.iter_lines = bounded_lines
        return response

    def __getattr__(self, name):
        return getattr(self.session, name)


def with_tool_calls(messages):
    """The messages with each assistant turn's tool calls where `ChatNVIDIA` sends them back.

    `langchain-nvidia-ai-endpoints` forwards an assistant message's calls only from `additional_kwargs["tool_calls"]`,
    which it fills for a reply that isn't streamed. A streamed reply (every call the harness makes) carries its calls
    in `AIMessage.tool_calls` alone, so each earlier turn went back to the server as text with no call, and the tool's
    result after it answered nothing. A model reads that as the way a turn goes: it announces the step ("Let me read
    the remainder from page 7.") and stops, expecting the result, and the run ends (the lab report writer, 2026-10-16:
    7 of 29 turns; replayed through this client, 8 of 24, against none of 80 when the calls were sent back)."""
    sent = []
    for message in messages:
        if isinstance(message, AIMessage) and message.tool_calls and "tool_calls" not in message.additional_kwargs:
            calls = [{"id": call["id"], "type": "function",
                      "function": {"name": call["name"], "arguments": json.dumps(call["args"])}}
                     for call in message.tool_calls]
            message = message.model_copy(update={"additional_kwargs": {**message.additional_kwargs, "tool_calls": calls}})
        sent.append(message)
    return sent


def details(usage):
    """LangChain's token details from vLLM's `usage`: prefix-cache hits and reasoning, where it reports them."""
    prompt = (usage or {}).get("prompt_tokens_details") or {}
    completion = (usage or {}).get("completion_tokens_details") or {}
    found = {}
    if isinstance(prompt.get("cached_tokens"), int):
        found["input_token_details"] = {"cache_read": prompt["cached_tokens"]}
    if isinstance(completion.get("reasoning_tokens"), int):
        found["output_token_details"] = {"reasoning": completion["reasoning_tokens"]}
    return found


class FleetChat(ChatNVIDIA):
    """`ChatNVIDIA`, with vLLM's token details in each reply's `usage_metadata`."""

    first_byte_timeout_seconds: float = Field(default=60.0, gt=0)
    idle_timeout_seconds: float = Field(default=120.0, gt=0)  # the longest silence in a reply that has begun, before a tool call
    images_per_prompt: int | None = None  # what the server takes a prompt (the card's); `middleware.images` keeps to it
    _generation_timeout_seconds: float = PrivateAttr(default=600.0)

    def __init__(self, **kwargs):
        generation_timeout = kwargs.get("timeout", 600.0)
        unasked = "max_completion_tokens" in kwargs and kwargs["max_completion_tokens"] is None
        super().__init__(**kwargs)
        if unasked:  # ask for no max_tokens (vLLM gives the window less the prompt), not ChatNVIDIA's 1024
            self.max_tokens = None
        self._generation_timeout_seconds = generation_timeout
        get_session = self._client.get_session_fn
        self._client.get_session_fn = lambda: _FirstByteSession(
            get_session(), generation_timeout, self.first_byte_timeout_seconds, self.idle_timeout_seconds)
        self._async_client.get_async_session_fn = self._async_session

    def _async_session(self):
        import aiohttp

        timeout = aiohttp.ClientTimeout(total=self._generation_timeout_seconds,
                                        connect=self._generation_timeout_seconds,
                                        sock_connect=self._generation_timeout_seconds,
                                        sock_read=self._generation_timeout_seconds)
        connector = aiohttp.TCPConnector(ssl=self._async_client._build_ssl_context())
        return aiohttp.ClientSession(connector=connector, timeout=timeout)

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        return generate_from_stream(self._stream(messages, stop=stop, run_manager=run_manager, **kwargs))

    def _stream(self, messages, stop=None, run_manager=None, **kwargs):
        deadline = time.monotonic() + self._generation_timeout_seconds
        for chunk in super()._stream(messages, stop=stop, run_manager=run_manager, **kwargs):
            if time.monotonic() >= deadline:
                raise TimeoutError("model generation exceeded its total timeout")
            yield chunk

    async def _agenerate(self, messages, stop=None, run_manager=None, **kwargs):
        return await agenerate_from_stream(self._astream(messages, stop=stop, run_manager=run_manager, **kwargs))

    async def _astream(self, messages, stop=None, run_manager=None, **kwargs):
        async with asyncio.timeout(self._generation_timeout_seconds):
            chunks = super()._astream(messages, stop=stop, run_manager=run_manager, **kwargs)
            try:
                async with asyncio.timeout(min(self.first_byte_timeout_seconds, self._generation_timeout_seconds)):
                    chunk = await anext(chunks)
            except StopAsyncIteration:
                return
            yield chunk
            calling = bool(getattr(chunk.message, "tool_call_chunks", None))
            while True:  # each further chunk within the idle timeout: a stream that went silent is not waited out
                silent = False
                try:
                    # Once a tool call has begun its arguments arrive whole: vLLM's streaming parser sends an object
                    # argument only when it is complete, so a report passed to a tool (thousands of tokens, minutes
                    # at 30 tokens/s) is silence by nature, and only the whole call's timeout applies.
                    async with asyncio.timeout(None if calling else self.idle_timeout_seconds):
                        chunk = await anext(chunks)
                except StopAsyncIteration:
                    return
                except TimeoutError:
                    silent = True
                if silent:  # raised outside the except: the timeout that found it would make this one a timeout
                    raise StalledStream(f"the model's reply went silent for {self.idle_timeout_seconds:g}s")
                calling = calling or bool(getattr(chunk.message, "tool_call_chunks", None))
                yield chunk

    def _prepare_inputs_and_payload(self, messages, *args, **kwargs):
        return super()._prepare_inputs_and_payload(with_tool_calls(messages), *args, **kwargs)

    def _custom_postprocess(self, msg, streaming=False, structured_output=False):
        out = super()._custom_postprocess(msg, streaming=streaming, structured_output=structured_output)
        if out.get("usage_metadata"):
            out["usage_metadata"].update(details(msg.get("token_usage")))
        return out
