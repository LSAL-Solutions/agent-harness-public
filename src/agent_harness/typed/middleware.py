"""`TypedResponseMiddleware`: an agent's reply read from its model's typed head, when the head is sure of it.

At each model call, the agent's typed contract is read from the head over the call's own messages
(`typed.LogprobHead`). When every cell is COMMITTED, the reply slot's choice picks the contract's template, and
that template is the reply, with no decoding:
- `{"tool": {"name", "arguments"}}` is a tool call. It runs like any other, approvals included.
- `{"text": "..."}` is the text, with `$slot` filled from the cells.
- `{"body": {...}}` is the JSON body.

`{"$cell": name}` and `{"$binding": name}` in a template are filled from the cells and from `bindings(request)`,
which holds trusted values (a path from state, say). With the agent's own contract, the model decodes as usual when
the head isn't sure, or when the head can't be read: a busy server, a refusal, or a choice naming a tool the agent
doesn't have. Either way, the reply's `response_metadata["typed_readout"]` keeps what the head said: the contract,
the server's receipt, and each cell's choice, margin, and declared and residual mass.

A platform's typed call (`contract_for`, `middleware.platforms.call_contract`) is a reading, never a decode: its
caller reads the cells, as a typed read has always given them. When the head isn't sure of every cell, or can't be
read, the reply has no text and carries what the head said, so the call costs the read alone.
"""

import asyncio
import json
from string import Template
import uuid

from langchain.agents.middleware.types import AgentMiddleware, ModelResponse
from langchain_core.messages import AIMessage, convert_to_openai_messages

from agent_harness.errors import BackendError
from agent_harness.typed.cells import committed, read_cells, render


class TypedResponseMiddleware(AgentMiddleware):
    def __init__(self, head, contract=None, *, bindings=None, contract_for=None):
        """`head`: a typed readout provider (`typed.LogprobHead`). `contract`: the agent's `TypedResponseContract`.
        `contract_for(request)`: a contract for this call in its place (a platform call's,
        `middleware.platforms.call_contract`), or None. A call's contract is only read, never decoded; a call with
        neither contract decodes as usual. `bindings(request)`: trusted values for the templates' `$binding`s."""
        super().__init__()
        self.head, self.contract, self.bindings, self.contract_for = head, contract, bindings, contract_for

    def _contract(self, request):
        """The contract this model call is read through, and whether the model may decode when the head isn't sure:
        the agent's own may, and a call's (`contract_for`) never does, since its caller reads the cells."""
        called = self.contract_for(request) if self.contract_for is not None else None
        return (called, False) if called is not None else (self.contract, True)

    def wrap_model_call(self, request, handler):
        contract, decodes = self._contract(request)
        if contract is None:
            return handler(request)
        try:
            readout = self.head.read_slots(self._messages(request), contract.slots, frame=None)
        except BackendError as error:
            said = {"contract": contract.contract_id, "error": str(error)}
            return self._decoded(handler(request), said) if decodes else self._read(said)
        typed, said = self._typed(request, readout, contract)
        if typed is not None:
            return typed
        return self._decoded(handler(request), said) if decodes else self._read(said)

    async def awrap_model_call(self, request, handler):
        contract, decodes = self._contract(request)
        if contract is None:
            return await handler(request)
        try:
            readout = await asyncio.to_thread(self.head.read_slots, self._messages(request), contract.slots,
                                              frame=None)
        except BackendError as error:
            said = {"contract": contract.contract_id, "error": str(error)}
            return self._decoded(await handler(request), said) if decodes else self._read(said)
        typed, said = self._typed(request, readout, contract)
        if typed is not None:
            return typed
        return self._decoded(await handler(request), said) if decodes else self._read(said)

    @staticmethod
    def _messages(request):
        system = [request.system_message] if request.system_message is not None else []
        return convert_to_openai_messages([*system, *request.messages])

    def _typed(self, request, readout, contract):
        """The typed reply, or None to decode, and what the head said."""
        try:
            cells = read_cells(contract, readout)
        except BackendError as error:
            return None, {"contract": contract.contract_id, "error": str(error)}
        said = {"contract": contract.contract_id, "receipt_ref": readout.receipt_ref, "cells": cells}
        if not committed(cells):
            return None, said
        choice = cells[contract.reply_slot]["value"]
        try:
            reply = render(contract.replies[choice], cells,
                           self.bindings(request) if self.bindings is not None else {})
            if "tool" in reply:
                tool = reply["tool"]
                if tool["name"] not in {_name(t) for t in request.tools} or request.tool_choice == "none":
                    return None, {**said, "error": f"the agent has no tool {tool['name']} here"}
                message = AIMessage(content="", tool_calls=[{"id": "typed-" + uuid.uuid4().hex, "name": tool["name"],
                                                             "args": tool["arguments"]}])
            elif "text" in reply:
                message = AIMessage(content=Template(reply["text"]).substitute(
                    {name: cell["value"] for name, cell in cells.items()}))
            else:
                message = AIMessage(content=json.dumps(reply["body"], sort_keys=True))
        except (BackendError, KeyError, ValueError) as error:
            return None, {**said, "error": f"{type(error).__name__}: {error}"}
        message.response_metadata["typed_readout"] = said
        return ModelResponse(result=[message]), said

    @staticmethod
    def _read(said):
        """A typed call's reply when the head isn't sure of every cell, or can't be read: no text, only what the head
        said, which is what its caller reads."""
        message = AIMessage(content="")
        message.response_metadata["typed_readout"] = said
        return ModelResponse(result=[message])

    @staticmethod
    def _decoded(response, said):
        """The model's own reply, with what the head said beside it."""
        last = next((m for m in reversed(response.result) if isinstance(m, AIMessage)), None)
        if last is not None:
            last.response_metadata["typed_readout"] = {**said, "decoded": True}
        return response


def _name(tool):
    if isinstance(tool, dict):
        return tool.get("name") or (tool.get("function") or {}).get("name")
    return getattr(tool, "name", None)
