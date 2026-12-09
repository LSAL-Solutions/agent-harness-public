"""Typed checks: yes or no for each criterion, read from the head, sixteen to a contract.

This is the one shape behind every typed check: an answer reviewed against its criteria (the gateway's answer
review), a goal's results against its criteria (the done-or-more check), and a learner's answer against a
question's (Axis Learning's answer checks). A criterion is met when its cell is COMMITTED `pass`, failed when
COMMITTED `fail`, and unsure otherwise, so the caller decodes rather than trust it.

    found = check(head, messages, ["Names the 2025 sack leader", "Cites a source"],
                  question="Does the answer meet it?")
    found["verdict"]      # "pass" (all met), "fail" (one failed for sure), or "unsure"
"""

from contextlib import nullcontext

from agent_harness.errors import InvalidRequest
from agent_harness.typed.cells import read_cells
from agent_harness.typed.contract import TypedResponseContract, TypedSlot

YES_NO = (("pass", "yes"), ("fail", "no"))
MAX_SLOTS = 16  # a contract's limit: more criteria take more contracts
MAX_CRITERION_CHARS = 1900


def contracts(contract_id, criteria, *, question, margin_floor=2.5, mass_floor=0.013):
    """One yes/no slot per criterion (`c1`, `c2`, ...), in contracts of up to sixteen slots."""
    if not criteria:
        raise InvalidRequest("a typed check reads at least one criterion")
    slots = [TypedSlot(f"c{n}", f"Criterion {n}: {text[:MAX_CRITERION_CHARS]}\n{question} Answer yes or no:", YES_NO)
             for n, text in enumerate(criteria, 1)]
    return [TypedResponseContract(contract_id, tuple(chunk), {"pass": {"text": "pass"}, "fail": {"text": "fail"}},
                                  reply_slot=chunk[0].name, margin_floor=margin_floor, mass_floor=mass_floor)
            for chunk in (slots[i:i + MAX_SLOTS] for i in range(0, len(slots), MAX_SLOTS))]


def check(head, messages, criteria, *, question, contract_id="typed-check", margin_floor=2.5, mass_floor=0.013,
          gate=None):
    """`{verdict, criteria: [{criterion, value, state, margin, mass}], failing, receipts}` for `criteria` after
    `messages`. `gate`: a context manager factory held around each contract's read (a fleet slot)."""
    cells, receipts = {}, []
    for contract in contracts(contract_id, criteria, question=question, margin_floor=margin_floor,
                              mass_floor=mass_floor):
        with (gate() if gate is not None else nullcontext()):
            readout = head.read_slots(messages, contract.slots, frame=None)
        cells.update(read_cells(contract, readout))
        receipts.append(readout.receipt_ref[:128])
    rows = [{"criterion": text, "value": cells[f"c{n}"]["value"], "state": cells[f"c{n}"]["state"],
             "margin": round(cells[f"c{n}"]["margin"], 4), "mass": round(cells[f"c{n}"]["declared_mass"], 6)}
            for n, text in enumerate(criteria, 1)]
    failing = [row["criterion"] for row in rows if row["state"] == "COMMITTED" and row["value"] == "fail"]
    unsure = any(row["state"] != "COMMITTED" for row in rows)
    verdict = "fail" if failing else ("unsure" if unsure else "pass")
    return {"verdict": verdict, "criteria": rows, "failing": failing, "receipts": receipts}
