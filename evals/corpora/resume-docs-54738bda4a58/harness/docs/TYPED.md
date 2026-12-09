# Typed responses

`agent_harness.typed` reads an answer from the model's head, with no decoding, and reports how sure the head is.
It reads the head from the server's logprobs (`LogprobHead`, `context.typed_head(card)`):

| | |
|---|---|
| Where | any vLLM server's `/v1/chat/completions`: every arm |
| Requests | one per slot, side by side, sharing the prefix cache |
| A row | the first reply token's top 20 log-probabilities (vLLM's raw log-softmax), with the cue as a user turn and thinking off |
| A choice | every listed token that spells it, in any case or spacing, added up. An unlisted choice is bounded by the least listed one |

This is the JEV approach: Jevify also uses `max_tokens=1` with logprobs.

## How sure the head is

A contract declares slots. Each slot has a cue and two to twelve choices, each choice one token. For each slot, the
head returns every choice's logit and the whole vocabulary's log partition. `read_cells` turns those into a cell:

| | |
|---|---|
| `value` | the top choice |
| `margin` | its logit less the next one's |
| `declared_mass` | the share of the head's whole probability that the choices hold: exp(logsumexp(choices) − log partition) |
| `residual_mass` | the rest: what the model would rather have said than any choice |
| `distribution` | the choices' probabilities among themselves |

A cell is **COMMITTED** when its margin reaches the contract's `margin_floor` (2.5 logits) and its declared mass
reaches `mass_floor` (0.013). Otherwise it's **UNSTABLE**. A choice can't look sure just because the other choices
are worse: a head that puts its mass outside the choices has a small declared mass, however lopsided their
distribution.

## Where it sits

| Layer | Piece |
|---|---|
| Records | `AgentVersion.typed`: the agent's contract, kept with its version |
| Model cards | `context.typed_head(card)`: a `LogprobHead` on the card's server |
| Capabilities | `Typed`, in `standard()` before `Approvals`: an agent with a contract gets `TypedResponseMiddleware` |
| Middleware | `TypedResponseMiddleware`: at each model call, it reads the contract over the call's messages |
| Checks | `typed.checks.check`: yes or no per criterion, sixteen criteria per contract |

## A typed agent

```python
registry.save(AgentVersion(
    agent_id="researcher", kind="deep-agent", description="Reads and reports.", model="nemotron-3-nano-omni",
    typed={"contract_id": "researcher.next",
           "slots": [{"name": "response", "cue": "\nNext step:", "choices": [["search", " search"], ["done", " done"]]}],
           "replies": {"search": {"tool": {"name": "search", "arguments": {"query": {"$binding": "question"}}}},
                       "done": {"text": "Done."}}}))
```

At each model call, when every cell is COMMITTED, the reply slot's choice picks a template, and the template is
the reply. Nothing is decoded:
- **A tool template** becomes a tool call, which runs like any other, approvals included.
- **A text template** becomes the text, with `$slot` filled from the cells.
- **A body template** becomes JSON.

`{"$binding": name}` takes a trusted value from `Typed(bindings=...)`. `{"$cell": name}` takes a committed cell's
choice.

**When the model decodes instead:** the head isn't sure, can't be read (the server refuses or fails the request),
or picks a tool the agent doesn't have. The model then decodes as usual.

**What gets recorded:** either way, the reply's `response_metadata["typed_readout"]` keeps the contract, the
server's receipt and every cell.

## A typed call

A platform can ship a contract for one kind of its calls (`platforms/<platform_id>/<call>.typed.json`), and any agent
reads a run that names that call (`"call": "<call>"`) through it, in place of the record's
([PLATFORM_CALLS.md](PLATFORM_CALLS.md)). Axis Learning's answer check is one: `axis-learning`'s `check`. A call's
contract is only read: when the head isn't sure of every cell, or can't be read, the reply has no text and the
readout is the answer, with nothing decoded, so the call costs the read alone.

## Typed checks

```python
from agent_harness.typed.checks import check

found = check(typed_head(card), messages, ["Names the 2025 sack leader", "Cites a source"],
              question="Does the answer meet it?")
found["verdict"]   # "pass": every criterion met; "fail": one failed for sure; "unsure": decode instead
```

Axis Learning's answer checks have the same shape. Each criterion is a `c<n>` slot with choices `pass`/`fail`
(token texts `yes`/`no`). Each consumer keeps its own cue wording, because the floors were calibrated on it.

## Where each runs

Every arm runs stock vLLM v0.31.0, so every arm is read through its logprobs. Super's MTP speculative decoding
doesn't change them: they come from the target model.

## Logprobs and LangChain

LangChain's chat models can return logprobs (`ChatOpenAI(logprobs=True)`, then
`response_metadata["logprobs"]`). The harness's models are `ChatNVIDIA`, which sends `logprobs` and
`top_logprobs` but leaves the server's logprobs out of `response_metadata`. `LogprobHead` therefore reads them
from vLLM directly.

vLLM 0.26 and later can also return the logprobs of named token ids (`logprob_token_ids`). That would give every
choice exactly, not just the top 20. It isn't used yet, because the speculative-decoding sampler drops it.

Axis Learning's study app reads its answer checks from Omni's logprobs the same way, in its own port of
`LogprobHead` (lcoleman0422/axis-study#18).
