"""Declared response cells and trusted templates for optional non-AR agents."""

from collections.abc import Mapping
from dataclasses import asdict, dataclass
import json
import math
import re

from agent_harness.errors import InvalidRequest


def identifier(value, name="identifier"):
    """`value`, if it is nonempty text of at most 512 characters with no NUL."""
    if not isinstance(value, str) or not value or len(value) > 512 or "\x00" in value:
        raise InvalidRequest(f"{name} must be a nonempty string of at most 512 characters")
    return value


def _json_value(value):
    if value is None or type(value) in (str, int, bool, float):  # json.dumps rejects nonfinite floats below
        return
    if isinstance(value, (list, tuple)):
        for child in value:
            _json_value(child)
        return
    if isinstance(value, Mapping) and all(type(k) is str for k in value):
        for child in value.values():
            _json_value(child)
        return
    raise InvalidRequest("a contract holds JSON values and string keys")


def canonical_json(value):
    """`value` as JSON with sorted keys and no spaces, so equal contracts serialize alike."""
    _json_value(value)
    try:
        return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise InvalidRequest("invalid JSON in a contract") from exc


@dataclass(frozen=True)
class TypedSlot:
    name: str
    cue: str
    choices: tuple[tuple[str, str], ...]  # (stable key, model-native single-token text)

    def __post_init__(self):
        if not isinstance(self.name, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,79}", self.name):
            raise InvalidRequest("typed slot name must be a simple template field")
        if not isinstance(self.cue, str) or not 1 <= len(self.cue) <= 2048:
            raise InvalidRequest("typed slot cue must be bounded text")
        if (type(self.choices) is not tuple or not 2 <= len(self.choices) <= 12
                or any(type(c) is not tuple or len(c) != 2 for c in self.choices)):
            raise InvalidRequest("typed slot needs two to twelve declared choices")
        for key, token in self.choices:
            identifier(key, "typed choice key")
            if not isinstance(token, str) or not 1 <= len(token) <= 128:
                raise InvalidRequest("typed choice token text must be bounded")
        if len({k for k, _ in self.choices}) != len(self.choices) or len({t for _, t in self.choices}) != len(self.choices):
            raise InvalidRequest("typed choices and their token texts must be unique")


@dataclass(frozen=True)
class TypedResponseContract:
    contract_id: str
    slots: tuple[TypedSlot, ...]
    replies: dict  # reply-slot key -> {body: JSON}, {text: str}, or {tool: {name, arguments}}
    reply_slot: str = "response"
    margin_floor: float = 2.5
    mass_floor: float = 0.013

    def __post_init__(self):
        identifier(self.contract_id, "typed response contract")
        if (type(self.slots) is not tuple or not 1 <= len(self.slots) <= 16
                or any(not isinstance(s, TypedSlot) for s in self.slots)
                or len({s.name for s in self.slots}) != len(self.slots)):
            raise InvalidRequest("typed response needs one to sixteen distinct slots")
        slot = next((s for s in self.slots if s.name == self.reply_slot), None)
        if slot is None or type(self.replies) is not dict or set(self.replies) != {k for k, _ in slot.choices}:
            raise InvalidRequest("each reply choice needs exactly one trusted template")
        for reply in self.replies.values():
            if type(reply) is not dict or len(reply) != 1 or not set(reply) <= {"body", "text", "tool"}:
                raise InvalidRequest("reply template must declare a body, text or tool")
            if "text" in reply and (not isinstance(reply["text"], str) or not reply["text"].strip()):
                raise InvalidRequest("text reply template must be nonempty")
            if "tool" in reply:
                tool = reply["tool"]
                if type(tool) is not dict or set(tool) != {"name", "arguments"} or type(tool["arguments"]) is not dict:
                    raise InvalidRequest("tool template needs a name and typed argument object")
                identifier(tool["name"], "template tool")
        if (type(self.margin_floor) not in {int, float} or not math.isfinite(self.margin_floor) or self.margin_floor < 0
                or type(self.mass_floor) not in {int, float} or not math.isfinite(self.mass_floor) or not 0 < self.mass_floor <= 1):
            raise InvalidRequest("typed confidence gates must be finite and require declared mass")
        if len(canonical_json(asdict(self)).encode()) > 128 * 1024:
            raise InvalidRequest("typed response contract exceeds its byte budget")
        # Own a copy rather than accepting later mutation of a caller's templates.
        object.__setattr__(self, "replies", json.loads(canonical_json(self.replies)))

    def identity(self):
        return json.loads(canonical_json(asdict(self)))

    @classmethod
    def from_dict(cls, value):
        if type(value) is not dict or set(value) != {"contract_id", "slots", "replies", "reply_slot", "margin_floor", "mass_floor"}:
            raise InvalidRequest("typed response contract fields do not match")
        if type(value["slots"]) is not list:
            raise InvalidRequest("typed slots must be a list")
        slots = []
        for slot in value["slots"]:
            if type(slot) is not dict or set(slot) != {"name", "cue", "choices"} or type(slot["choices"]) is not list:
                raise InvalidRequest("typed slot fields do not match")
            if any(type(c) is not list or len(c) != 2 for c in slot["choices"]):
                raise InvalidRequest("typed choices must be key/token pairs")
            slots.append(TypedSlot(slot["name"], slot["cue"], tuple(tuple(c) for c in slot["choices"])))
        return cls(**{**value, "slots": tuple(slots)})


@dataclass(frozen=True)
class HeadRow:
    logits: dict[str, float]
    log_partition: float


@dataclass(frozen=True)
class TypedReadout:
    rows: dict[str, HeadRow]
    receipt_ref: str
    non_autoregressive: bool = True
    forward_count: int = 1
