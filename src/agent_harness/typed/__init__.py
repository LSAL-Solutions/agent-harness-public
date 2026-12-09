"""Typed responses: an answer read from the model's head, with how sure the head is of it.

A contract declares slots, each a cue and two to twelve single-token choices. `LogprobHead` (`logprobs.py`) reads
each slot from the model server's logprobs: one unsampled token after the prompt and the slot's cue. It returns
each choice's log-probability and the vocabulary's log partition. From those (`cells.py`), each slot gets its top
choice, the margin over the next, and the declared mass: how much of the head's probability the choices hold. A
slot is COMMITTED only when both clear the contract's floors.

| Module | What |
|---|---|
| `contract.py` | `TypedSlot`, `TypedResponseContract` (slots, reply templates, floors), `HeadRow`, `TypedReadout` |
| `cells.py` | `read_cells` (the mass and margin math), `render` (templates), `replay_readout` |
| `logprobs.py` | `LogprobHead`: the rows from any vLLM server's logprobs, one request per slot |
| `checks.py` | `check`: yes or no per criterion (answer review, goal checks, Axis Learning's answer checks) |
| `middleware.py` | `TypedResponseMiddleware`: an agent replies from its head when the head is sure, and decodes otherwise |

An agent gets it from its record (`AgentVersion.typed`, a contract) through the `Typed` capability
(`agents/capabilities.py`), on any model card: `context.typed_head(card)` reads the card's server's logprobs.
"""

from agent_harness.typed.cells import committed, read_cells, render, replay_readout
from agent_harness.typed.contract import HeadRow, TypedReadout, TypedResponseContract, TypedSlot

__all__ = ["HeadRow", "TypedReadout", "TypedResponseContract", "TypedSlot", "committed", "read_cells", "render",
           "replay_readout"]
