"""Tool records: a tool as the registry and the policy see it.

Every tool an agent can be given has one record, the one place its effect is declared. Policies speak in effects
("outward needs a person for platform runs") more often than in tool names:

| Effect | The call |
|---|---|
| `read` | reads, and changes nothing |
| `edit` | changes something that can be put back (a draft, a file in the workspace) |
| `test` | runs checks |
| `mutate` | changes or deletes something that can't be put back |
| `outward` | reaches past the estate: posts, sends, creates elsewhere |

An MCP server's annotations are hints that the spec says not to trust from an untrusted server. A record keeps them
and derives an effect from them with the spec's defaults (a tool that says nothing may destroy and reaches the open
world), unless the operator classed the tool, which wins (`annotations_by="operator"`).

The record also rides on the LangChain tool, as `tool.metadata["harness"]` (`effect`, `egress`, `server`), so the
approval middleware asks the policy about the tool the model called with the attributes the record gives it.
"""

from dataclasses import dataclass, field

EFFECTS = ("read", "edit", "test", "mutate", "outward")


def effect_of(annotations):
    """The effect MCP tool annotations describe, by the spec's defaults: `readOnlyHint` false,
    `destructiveHint` true and `openWorldHint` true unless the server says otherwise."""
    annotations = annotations or {}
    if annotations.get("read_only_hint", annotations.get("readOnlyHint", False)):
        return "read"
    if annotations.get("destructive_hint", annotations.get("destructiveHint", True)):
        return "mutate"
    if annotations.get("open_world_hint", annotations.get("openWorldHint", True)):
        return "outward"
    return "edit"


@dataclass(frozen=True)
class ToolRecord:
    """One tool: what the model is shown, where it comes from, and how the policy classes it."""

    name: str
    description: str
    input_schema: dict
    source: str                          # builtin | mcp | agent | board
    effect: str
    server: str | None = None            # the MCP server's name, for an MCP tool
    annotations: dict = field(default_factory=dict)
    annotations_by: str = "server"       # operator | server: whose word the effect is
    egress: tuple = ()                   # hosts the call reaches

    def __post_init__(self):
        if self.effect not in EFFECTS:
            raise ValueError(f"tool {self.name}: effect is one of {', '.join(EFFECTS)}, not {self.effect!r}")
        if self.annotations_by not in ("operator", "server"):
            raise ValueError("annotations_by is operator or server")

    @property
    def policy_attrs(self):
        """What the policy reads about the tool (`RunPolicy.tool(name, args, **attrs)`)."""
        return {"effect": self.effect, "egress": list(self.egress)}


def policy_attrs(tool):
    """The policy's attributes for a LangChain tool: from its record when it has one, else none (the policy's own
    defaults apply)."""
    harness = (getattr(tool, "metadata", None) or {}).get("harness") or {}
    return {key: harness[key] for key in ("effect", "egress") if key in harness}
