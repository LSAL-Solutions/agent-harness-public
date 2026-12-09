"""Recovery: what every agent does when a tool or a model call fails, with LangChain's built-in middleware.

- **A tool that fails tells the model** (`ToolErrorMiddleware`, the outermost tool wrapper). The call becomes an
  error `ToolMessage` naming the tool and the exception's type, and the model decides what to do next. Without it,
  any exception but bad arguments ends the run: an MCP server that times out fails the whole task. The exception's
  own message stays out of the conversation, since it may carry internal detail.
- **Read-only tools retry** (`ReadToolRetry`, LangChain's `ToolRetryMiddleware`): a tool whose record says `read`,
  and Deep Agents' `ls`, `read_file`, `glob` and `grep`, retries a transient failure twice with backoff. A tool
  that changes or sends something never retries on its own, since its first try may have landed.
- **Model calls retry** (`ModelRetryMiddleware`, inside routing): transient non-timeout failures retry on the same
  model; a timeout goes straight to routing's failover or the fallback. A per-model breaker skips endpoints after
  three consecutive timeout or connection failures for five minutes.
- **An agent pinned to one model falls back** (`ModelFallbackMiddleware`): to the fleet's other models that take
  everything its model takes and reply at least as long, so an agent pinned to a model that is down keeps working.
  Those that hold its window come first, smallest window first; for a model whose window no other holds (Lightning's
  native 1M), the rest follow, also smallest first: a call too long for one goes on to the next, or fails as it would
  have anyway.
  A model with a shorter reply never stands in for one with a longer: Lightning is never Super's fallback.
- **A reply's text is as the model meant it** (`ReplyText`, routing's outermost): an empty content list a model writes
  out as text (`[{'type': 'text', 'text': ''}]`: Omni's empty reply) is the text it holds. Nothing asks the model again
  (owner, 2026-10-16: remove the guards; the stops they caught came from the harness sending each assistant turn back
  without its tool calls, fixed in `context.nvidia.with_tool_calls`): a blank reply, or one whose last sentence
  announces a step it didn't take, is logged (`blank or announce-only reply`) so how often it happens can be seen, and
  the run goes on from what the model said.

`transient(exc)` is the one test of what may retry: a connection or timeout error, a provider's retryable
`ModelError`, or an HTTP status that says to try again (408, 425, 429, 5xx; ChatNVIDIA reports it as `[status]`).
Model calls exclude timeouts from that set; read-only tools retain their existing timeout retries.
"""

import ast
import logging
import re
import threading
import time

from langchain.agents.middleware import (
    AgentMiddleware,
    ModelFallbackMiddleware,
    ModelRetryMiddleware,
    ToolErrorMiddleware,
    ToolRetryMiddleware,
)
from langchain.agents.middleware.types import ModelResponse
from langchain_core.messages import AIMessage

from agent_harness.tools.records import policy_attrs

logger = logging.getLogger(__name__)
READ_TOOLS = frozenset({"ls", "read_file", "glob", "grep"})  # Deep Agents' own, which only read the backend
RETRY_STATUS = frozenset({408, 425, 429, 500, 502, 503, 504, 529})  # 529: Anthropic's "overloaded" (the frontier model)
STATUS = re.compile(r"\[(\d{3})\]")
MCP_SECRET = re.compile(
    r"(?i)\b(bearer)\s+[^\s,;]+|\b(token|access[_-]?token|api[ _-]?key|secret|password|authorization)"
    r"\s*([:=])\s*(?:bearer\s+)?(?:\"[^\"]*\"|'[^']*'|[^\s,;]+)"
)
MCP_TOKEN = re.compile(
    r"\b(?:gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9_-]{20,})\b"
)
# An empty content list written out as a reply's text, as some models write it in place of an empty reply.
PLACEHOLDER = re.compile(r"""^\s*\[\s*\{\s*['"]type['"]\s*:\s*['"]text['"]\s*,\s*['"]text['"]\s*:\s*(''|"")\s*\}\s*\]\s*$""")
# A sentence that announces the next step instead of taking it ("Let me read the rest.", "Now I'll check conf.py.");
# "let me know" ends an answer, not a step. Matched against a reply's last sentence, wherever the reply starts.
NEXT_STEP = re.compile(r"(?:(?:(?:now|next|then|so|first|ok(?:ay)?|alright),?\s+)?"
                       r"(?:let\s+me(?!\s+know\b)|let's|i'll|i\s+will|i'm\s+going\s+to|i\s+am\s+going\s+to)\b|"
                       r"(?:now|next|then|first),?\s+(?:read|open|check|inspect|review|examine|search|find|look|run|"
                       r"write|create|update|fetch|retrieve|analyze|compare|verify|list|execute|call|use|try|"
                       r"extract|query|explore|download|grep|stage)\b(?=\s|[.!?,]))",
                       re.IGNORECASE)
SENTENCE_END = re.compile(r"(?<=[.!?])\s+|\n+")
ANNOUNCEMENT_CHARS = 600  # a step announced is a line or two; an answer that ends on "I'll ..." is longer
TRUNCATED = frozenset({"length", "max_tokens"})  # a reply cut off is another problem, not an announcement
INCOMPLETE_RESEARCH = "incomplete_research"
# Transport failures by class name, so no client library has to be imported to recognize its errors: requests,
# httpx (the MCP client's), aiohttp, and the OpenAI and Anthropic SDKs (the frontier model's).
TRANSIENT = frozenset({"ConnectionError", "ConnectError", "Timeout", "ConnectTimeout", "ReadTimeout",
                       "TransportError", "RemoteProtocolError", "APIConnectionError", "APITimeoutError",
                       "RateLimitError", "InternalServerError", "ClientConnectionError", "ClientConnectorError",
                       "ClientOSError", "ServerDisconnectedError", "ServerTimeoutError"})
TIMEOUTS = frozenset({"Timeout", "TimeoutError", "ConnectTimeout", "ConnectTimeoutError", "ReadTimeout",
                      "ReadTimeoutError", "SocketTimeoutError", "APITimeoutError"})
ENDPOINT_FAILURES = frozenset({"ConnectionError", "ConnectError", "ConnectionResetError", "RemoteProtocolError",
                               "TransportError", "APIConnectionError", "ClientConnectorError"})
BREAKER_FAILURES = 3
BREAKER_COOLDOWN = 300.0
_ENDPOINT_CIRCUITS = {}
_ENDPOINT_CIRCUITS_LOCK = threading.Lock()


def transient(exc):
    """Whether a failure may pass on its own, so trying again is worth it."""
    from langchain_core.exceptions import ModelError
    if isinstance(exc, ConnectionError | TimeoutError):
        return True
    if any(isinstance(getattr(exc, attr, None), ConnectionError) for attr in ("__cause__", "os_error")):
        return True
    if isinstance(exc, ModelError):
        return exc.is_retryable
    if TRANSIENT & {cls.__name__ for cls in type(exc).__mro__}:
        return True
    status = getattr(exc, "status_code", None) or getattr(getattr(exc, "response", None), "status_code", None)
    if status is None:
        found = STATUS.match(str(exc))
        status = int(found.group(1)) if found else None
    return status in RETRY_STATUS


def model_timeout(exc):
    """Whether an exception, including a wrapped transport error, means the model timed out."""
    seen = set()
    pending = [exc]
    while pending:
        found = pending.pop()
        if id(found) in seen:
            continue
        seen.add(id(found))
        if TIMEOUTS & {cls.__name__ for cls in type(found).__mro__}:
            return True
        status = (getattr(found, "status_code", None)
                  or getattr(getattr(found, "response", None), "status_code", None))
        if status is None:
            match = STATUS.match(str(found))
            status = int(match.group(1)) if match else None
        if status == 408:
            return True
        pending.extend(value for value in (found.__cause__, found.__context__, *found.args)
                       if isinstance(value, BaseException))
    return False


def model_retryable(exc):
    return not model_timeout(exc) and transient(exc)


def endpoint_failure(exc):
    names = {cls.__name__ for cls in type(exc).__mro__}
    return model_timeout(exc) or bool(ENDPOINT_FAILURES & names)


def endpoint_key(model):
    while getattr(model, "bound", None) is not None:
        model = model.bound
    name = next((getattr(model, attr, None) for attr in ("model", "model_name", "name")
                 if isinstance(getattr(model, attr, None), str) and getattr(model, attr)), type(model).__name__)
    endpoint = getattr(model, "base_url", None) or getattr(model, "url", None) or ""
    return str(endpoint), str(name)


class EndpointCircuitOpen(RuntimeError):
    pass


def endpoint_ready(key):
    now = time.monotonic()
    with _ENDPOINT_CIRCUITS_LOCK:
        failures, open_until = _ENDPOINT_CIRCUITS.get(key, (0, 0.0))
        if open_until > now:
            raise EndpointCircuitOpen(f"model endpoint {key[1]} is cooling down")
        if open_until:
            _ENDPOINT_CIRCUITS[key] = (0, 0.0)


def endpoint_failed(key):
    with _ENDPOINT_CIRCUITS_LOCK:
        failures, open_until = _ENDPOINT_CIRCUITS.get(key, (0, 0.0))
        failures += 1
        _ENDPOINT_CIRCUITS[key] = (failures, time.monotonic() + BREAKER_COOLDOWN
                                    if failures >= BREAKER_FAILURES else open_until)


def endpoint_succeeded(key):
    with _ENDPOINT_CIRCUITS_LOCK:
        _ENDPOINT_CIRCUITS.pop(key, None)


def tool_failed(exc, request):
    """Give MCP failures safe server details and hide other exception messages."""
    name = request.tool_call.get("name") or "the tool"
    logger.warning("tool %s raised %s; the model was told", name, type(exc).__name__)
    logger.debug("tool %s raised", name, exc_info=exc)
    if {cls.__name__ for cls in type(exc).__mro__} & {"MCPError", "McpError"}:
        error = getattr(exc, "error", None)
        code = getattr(exc, "code", None)
        if not isinstance(code, int) or isinstance(code, bool):
            code = getattr(error, "code", None)
        if not isinstance(code, int) or isinstance(code, bool):
            code = "unknown"
        message = getattr(exc, "message", None)
        if message is None:
            message = getattr(error, "message", "")
        first_line = str(message).splitlines()[0] if message else ""
        first_line = MCP_SECRET.sub(lambda match: "Bearer [REDACTED]" if match.group(1) else
                                    f"{match.group(2)}{match.group(3)}[REDACTED]", first_line)
        first_line = MCP_TOKEN.sub("[REDACTED]", first_line)[:200]
        detail = f" (code {code}): {first_line}" if first_line else f" (code {code})"
        return (f"{name} failed with {type(exc).__name__}{detail}. Repeating an identical call is expected to fail "
                "the same way; try a different approach or report the error. Check before repeating a call that "
                "changes or sends something.")
    return (f"{name} failed with {type(exc).__name__}, and may not have finished. Check before repeating a call "
            "that changes or sends something; try again, try another way, or say what you need.")


class ReadToolRetry(ToolRetryMiddleware):
    """LangChain's tool retry for the read-only tools, under its own name, so another `ToolRetryMiddleware` an agent
    is given doesn't clash with it: an agent's middleware names are unique."""


def tool_errors():
    return ToolErrorMiddleware(on_error=tool_failed)


def read_tool_retries(tools):
    """Retries for the read-only tools among `tools` (by their records), and Deep Agents' own."""
    names = READ_TOOLS | {t.name for t in tools if policy_attrs(t).get("effect") == "read"}
    return ReadToolRetry(tools=sorted(names), max_retries=2, retry_on=transient, on_failure="error",
                         initial_delay=1.0, max_delay=20.0)


def model_retries():
    return ModelRetryMiddleware(max_retries=2, retry_on=model_retryable, on_failure="error", initial_delay=1.0,
                                max_delay=30.0)


class EndpointCircuitBreaker(AgentMiddleware):
    """Skip endpoints after three consecutive timeouts or connection failures."""

    def wrap_model_call(self, request, handler):
        key = endpoint_key(request.model)
        endpoint_ready(key)
        try:
            response = handler(request)
        except Exception as exc:
            if endpoint_failure(exc):
                endpoint_failed(key)
            raise
        endpoint_succeeded(key)
        return response

    async def awrap_model_call(self, request, handler):
        key = endpoint_key(request.model)
        endpoint_ready(key)
        try:
            response = await handler(request)
        except Exception as exc:
            if endpoint_failure(exc):
                endpoint_failed(key)
            raise
        endpoint_succeeded(key)
        return response


def fallbacks(card, cards):
    """The fleet's models that can take a call meant for `card`: each takes everything it takes and replies at least
    as long (its `output`). Those that hold its window first, then the rest, for the calls that fit them; each
    smallest window first."""
    window, takes = card.max_input_tokens(), set(card.modalities)
    able = [c for c in cards.values()
            if c.name != card.name and takes <= set(c.modalities) and c.output >= card.output]
    holding = sorted((c for c in able if c.max_input_tokens() >= window), key=lambda c: (c.max_input_tokens(), c.name))
    rest = sorted((c for c in able if c.max_input_tokens() < window), key=lambda c: (c.max_input_tokens(), c.name))
    return holding + rest


def model_fallback(models):
    """`ModelFallbackMiddleware` over `models` (chat models, in order), or None without any."""
    return ModelFallbackMiddleware(*models) if models else None


def _normalized_text(content):
    if not isinstance(content, str):
        return content
    try:
        blocks = ast.literal_eval(content)
    except (RecursionError, SyntaxError, ValueError):
        return content
    if isinstance(blocks, list) and blocks and all(
        isinstance(block, dict) and block.get("type") == "text" and isinstance(block.get("text"), str)
        for block in blocks
    ):
        return "".join(block["text"] for block in blocks)
    return content


def _message_text(message):
    if isinstance(message, AIMessage):
        return _normalized_text(message.text)
    content = message.get("content", "")
    if isinstance(content, str):
        return _normalized_text(content)
    if isinstance(content, list):
        return " ".join(block.get("text", "") for block in content if isinstance(block, dict))
    return str(content)


def unreadable(message):
    """Whether a reply's text is nothing a reader can use: blank, or an empty content list written out."""
    text = _message_text(message)
    return not text.strip() or bool(PLACEHOLDER.match(text))


def _intent_announcement(text):
    stripped = text.strip().replace("’", "'").replace("‘", "'")
    if not stripped:
        return None
    sentence = SENTENCE_END.split(stripped)[-1].lstrip("*_-> \t")
    if len(sentence) > ANNOUNCEMENT_CHARS:
        return None
    return sentence if NEXT_STEP.match(sentence) else None


def intent_only(message):
    """Whether a short, uncut reply without tool calls ends by announcing a step it didn't take."""
    if isinstance(message, AIMessage):
        text = _message_text(message)
        tool_calls = message.tool_calls
        metadata = message.response_metadata or {}
        additional = message.additional_kwargs or {}
    elif isinstance(message, dict):
        text = _message_text(message)
        additional = message.get("additional_kwargs") or {}
        tool_calls = message.get("tool_calls") or additional.get("tool_calls") or []
        metadata = message.get("response_metadata") or {}
    else:
        return False
    finish_reason = (metadata.get("finish_reason") or metadata.get("stop_reason")
                     or additional.get("finish_reason"))
    if tool_calls or finish_reason in TRUNCATED:
        return False
    if text.strip():
        return len(text.strip()) <= ANNOUNCEMENT_CHARS and bool(_intent_announcement(text))
    reasoning = additional.get("reasoning") or additional.get("reasoning_content")
    return isinstance(reasoning, str) and bool(_intent_announcement(reasoning))


class ReplyText(AgentMiddleware):
    """A reply's text as the model meant it, and nothing asked again (module docstring)."""

    @staticmethod
    def _answer(response):
        if isinstance(response, AIMessage):
            return response
        if getattr(response, "structured_response", None) is not None:
            return None
        return next((m for m in reversed(response.result) if isinstance(m, AIMessage)), None)

    def _cleared(self, response):
        """Normalize written-out text blocks and take an empty placeholder out of the answer's text."""
        message = self._answer(response)
        if message is None:
            return response
        text = _message_text(message)
        if text == message.text:
            return response
        blank = message.model_copy(update={"content": text})
        if isinstance(response, AIMessage):
            return blank
        return ModelResponse(result=[blank if m is message else m for m in response.result],
                             structured_response=response.structured_response)

    def _seen(self, response):
        """Log a reply that neither answered nor acted: not asked about again, but counted."""
        message = self._answer(response)
        if message is not None and not message.tool_calls and (unreadable(message) or intent_only(message)):
            logger.warning("blank or announce-only reply from %s: %s",
                           (message.response_metadata or {}).get("model_name", "the model"),
                           "no text" if unreadable(message) else _message_text(message)[-120:])

    def wrap_model_call(self, request, handler):
        response = handler(request)
        self._seen(response)
        return self._cleared(response)

    async def awrap_model_call(self, request, handler):
        response = await handler(request)
        self._seen(response)
        return self._cleared(response)


def reply_text():
    return ReplyText()
