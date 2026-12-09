"""`LogprobHead`: typed slots read from any vLLM server's logprobs.

A server says, for the first token of a reply, how likely each token is: the OpenAI-compatible `logprobs`. vLLM reports them as the raw model output's log-softmax
(`--logprobs-mode raw_logprobs`, its default), so each value is a token's log-probability over the whole vocabulary,
and the log partition is 0. That is the row a cell is read from (`cells.read_cells`):

- **One request per slot.** Its messages end with the slot's cue as a user turn. The reply is one token
  (`max_tokens=1`) with thinking off, and asks for the top `top_logprobs`. The slots share the conversation, so
  vLLM's prefix cache computes it once; they run side by side.
- **A choice is its word.** The tokens that spell a choice's text, whatever the case or leading space (`yes`, ` Yes`),
  are one answer. Their probabilities add up.
- **A choice the server didn't list** is less likely than its least likely listed token. It's given that
  log-probability, so the margin over it is a lower bound and a cell is never called sure on a guess.

The reply follows the cue as a user turn, so a cell is calibrated against that turn. vLLM 0.26 and later can also return the logprobs of named token ids
(`logprob_token_ids`); that isn't used here while the speculative-decoding path drops it.
"""

import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
import math
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from agent_harness.errors import BackendError, CapacityExceeded, InvalidRequest
from agent_harness.typed.contract import HeadRow, TypedReadout

TOP_LOGPROBS = 20  # vLLM's --max-logprobs default, and OpenAI's top_logprobs limit


class LogprobHead:
    typed_non_ar = True

    def __init__(self, url, model, *, api_key=None, timeout_seconds=60.0, template=None,
                 top_logprobs=TOP_LOGPROBS, max_response_bytes=1024 * 1024):
        """`url`: the server's OpenAI-compatible base URL, ending /v1. `template`: the model's
        `chat_template_kwargs` (thinking is turned off for the read)."""
        self.base_url, self.model_id = url.rstrip("/"), model
        self.api_key, self.timeout_seconds, self.max_response_bytes = api_key, timeout_seconds, max_response_bytes
        self.template, self.top_logprobs = dict(template or {}), top_logprobs
        self.last_usage, self.last_diagnostics = {}, {}

    @classmethod
    def of(cls, card, *, api_key=None, timeout_seconds=60.0):
        """The logprob head of a model card's server (`context.ModelCard`)."""
        return cls(card.url, card.name, api_key=api_key, timeout_seconds=timeout_seconds, template=card.template)

    def read_slots(self, messages, slots, *, frame=None):
        """Each slot's row after `messages` (OpenAI chat messages): one request per slot, side by side."""
        with ThreadPoolExecutor(max_workers=max(1, min(16, len(slots)))) as pool:
            replies = list(pool.map(lambda slot: self._read(messages, slot), slots))
        rows = {slot.name: row for slot, (row, _, _) in zip(slots, replies, strict=True)}
        ids = [reply_id for _, reply_id, _ in replies]
        prompt = sum(usage.get("prompt_tokens", 0) for _, _, usage in replies)
        self.last_usage = {"prompt_tokens": prompt, "completion_tokens": len(slots), "total_tokens": prompt + len(slots)}
        self.last_diagnostics = {"source": "logprobs", "requests": ids}
        return TypedReadout(rows, f"logprobs:{ids[0]}+{len(ids) - 1}" if ids else "logprobs:none", True, len(slots))

    async def aread_slots(self, messages, slots, *, frame=None):
        """`read_slots`, off the event loop."""
        return await asyncio.to_thread(self.read_slots, messages, slots)

    def _read(self, messages, slot):
        body = {"model": self.model_id, "messages": [*messages, {"role": "user", "content": slot.cue.strip()}],
                "max_tokens": 1, "temperature": 0, "logprobs": True, "top_logprobs": self.top_logprobs,
                "chat_template_kwargs": {**self.template, "enable_thinking": False}}
        value = self._post(body)
        try:
            listed = value["choices"][0]["logprobs"]["content"][0]["top_logprobs"]
            found = [(str(entry["token"]), float(entry["logprob"])) for entry in listed]
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise InvalidRequest("the server's reply has no logprobs for its first token") from exc
        if not found:
            raise InvalidRequest("the server listed no logprobs for its first token")
        return row(slot, found), str(value.get("id") or "reply"), value.get("usage") or {}

    def _post(self, body):
        headers = {"Content-Type": "application/json", **({"Authorization": "Bearer " + self.api_key}
                                                         if self.api_key else {})}
        request = Request(self.base_url + "/chat/completions", data=json.dumps(body).encode(), headers=headers)
        try:
            with urlopen(request, timeout=self.timeout_seconds) as response:
                raw = response.read(self.max_response_bytes + 1)
        except HTTPError as exc:
            raise BackendError(f"logprob read refused (HTTP {exc.code})") from exc
        except (URLError, TimeoutError, OSError) as exc:
            raise BackendError("logprob read failed") from exc
        if len(raw) > self.max_response_bytes:
            raise CapacityExceeded("logprob reply exceeds its byte budget")
        try:
            return json.loads(raw)
        except ValueError as exc:
            raise InvalidRequest("malformed logprob reply") from exc


def row(slot, found):
    """A slot's head row from a server's listed (token, logprob) pairs: each choice is the sum of the tokens that
    spell it, and an unlisted choice takes the least listed log-probability."""
    floor = min(logprob for _, logprob in found)
    logits = {}
    for key, text in slot.choices:
        word = text.strip().casefold()
        matched = [logprob for token, logprob in found if token.strip().casefold() == word]
        logits[key] = logsumexp(matched) if matched else floor
    return HeadRow(logits, max(0.0, logsumexp(list(logits.values()))))


def logsumexp(values):
    peak = max(values)
    return peak + math.log(sum(math.exp(v - peak) for v in values))
