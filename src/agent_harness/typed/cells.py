"""Cells: what one typed readout says, and how sure the head is of it.

For each slot the head gives each declared choice's logit and the whole vocabulary's log partition (`logprobs.py`
reads them from the server's logprobs). A cell is the top choice with:
- `margin`: the top logit less the next one.
- `declared_mass`: how much of the whole head's probability the declared choices hold. `residual_mass` is the
  rest, what the model would rather have said than any of them.
- `distribution`: the choices' probabilities among themselves.

A cell is COMMITTED when its margin and declared mass both reach the contract's floors, and UNSTABLE otherwise.
A high conditional probability can't hide a head that puts its mass elsewhere. Templates (`render`) fill
`{"$cell": name}` from committed cells and `{"$binding": name}` from trusted values.
"""

import math

from agent_harness.errors import IntegrityError, InvalidRequest
from agent_harness.typed.contract import HeadRow, TypedReadout, TypedResponseContract, identifier


def read_cells(contract, readout):
    """The contract's cells from one readout: {slot: {state, value, margin, declared_mass, residual_mass,
    distribution}}. A readout must be non-AR over every declared slot and choice, in at most one forward per slot
    (the typed head reads them all in one; the logprob head, one each)."""
    if (not isinstance(readout, TypedReadout) or readout.non_autoregressive is not True
            or type(readout.forward_count) is not int or not 1 <= readout.forward_count <= len(contract.slots)
            or not isinstance(readout.receipt_ref, str) or not readout.receipt_ref
            or set(readout.rows) != {s.name for s in contract.slots}):
        raise InvalidRequest("typed provider must return non-AR rows for every declared slot, a forward at most each")
    identifier(readout.receipt_ref, "typed provider receipt")
    cells = {}
    for slot in contract.slots:
        row = readout.rows[slot.name]
        if (not isinstance(row, HeadRow) or type(row.logits) is not dict
                or set(row.logits) != {k for k, _ in slot.choices}
                or type(row.log_partition) not in {int, float} or not math.isfinite(row.log_partition)
                or any(type(v) not in {int, float} or not math.isfinite(v) for v in row.logits.values())):
            raise InvalidRequest("typed row must include every finite candidate logit and full-head normalization")
        ranked = sorted(row.logits.items(), key=lambda kv: (-kv[1], kv[0]))
        peak = ranked[0][1]
        weights = [(k, math.exp(v - peak)) for k, v in ranked]
        z = sum(v for _, v in weights)
        log_declared = peak + math.log(z)
        if log_declared > row.log_partition + max(1e-6, abs(row.log_partition) * 1e-7):
            raise InvalidRequest("declared head mass exceeds full-vocabulary mass")
        mass = math.exp(min(0.0, log_declared - row.log_partition))
        margin = peak - ranked[1][1]
        stable = margin >= contract.margin_floor and mass >= contract.mass_floor
        cells[slot.name] = {"state": "COMMITTED" if stable else "UNSTABLE", "value": ranked[0][0],
            "margin": margin, "declared_mass": mass, "residual_mass": 1 - mass,
            "distribution": [{"key": k, "probability": v / z} for k, v in weights]}
    return cells


def committed(cells):
    """Whether every cell is COMMITTED."""
    return all(cell["state"] == "COMMITTED" for cell in cells.values())


def render(value, cells, bindings):
    """A trusted template with `{"$cell": name}` and `{"$binding": name}` filled in."""
    if type(value) is dict:
        if set(value) == {"$cell"}:
            name = value["$cell"]
            if name not in cells or cells[name]["state"] != "COMMITTED":
                raise IntegrityError("response template requires a stable typed cell")
            return cells[name]["value"]
        if set(value) == {"$binding"}:
            if value["$binding"] not in bindings:
                raise InvalidRequest("response template exact binding is absent")
            return bindings[value["$binding"]]
        return {k: render(v, cells, bindings) for k, v in value.items()}
    if type(value) is list:
        return [render(v, cells, bindings) for v in value]
    return value


def replay_readout(parameters):
    """Rerun the cell and mass diagnostics from recorded logits, without the model."""
    contract = TypedResponseContract.from_dict(parameters["contract"])
    readout = TypedReadout({k: HeadRow(**v) for k, v in parameters["rows"].items()},
        parameters["provider_receipt"], parameters["non_autoregressive"], parameters["forward_count"])
    return read_cells(contract, readout)
