"""MCP servers as agent tools: LangChain's `MCPAdapter` (FastMCP) over streamable HTTP, with keys kept server-side.

A server is a record (`McpServer`): its name, its URL, the headers each request carries, which of its tools agents
get, and how the policy classes them. A header value can name environment variables (`Bearer ${CF_API_TOKEN}`),
filled in when the harness connects, so a key stays in the harness's environment (projected from OpenBao) and never
reaches a model, a tool's arguments or a log.

    found = await load_mcp_tools(McpServer.from_env())
    agent = create_deep_agent(model, tools=found.tools, ...)

`HARNESS_MCP` is a JSON list of server records (quantlay-infra deploys the servers beside the harness, in the
`agent-harness` namespace):

```json
[{"name": "playwright", "url": "http://playwright-mcp.agent-harness.svc.cluster.local:8931/mcp", "egress": ["*"]},
 {"name": "cloudflare", "url": "https://mcp.cloudflare.com/mcp",
  "headers": {"Authorization": "Bearer ${CLOUDFLARE_API_TOKEN}"},
  "effects": {"search": "read", "docs": "read", "execute": "mutate"}, "egress": ["api.cloudflare.com"]}]
```

| Field | Rule |
|---|---|
| `name` | lowercase letters, digits and dashes, up to 32; the tools' prefix (`cloudflare_execute`) |
| `url` | `http://` or `https://`: in-cluster services and hosted servers alike |
| `headers` | sent on every request; `${NAME}` is read from the environment when the harness connects |
| `include` | the server's tools agents get, by the server's name for them; all when absent |
| `effects` | the operator's class for a tool, which wins over the server's annotations (`tools/records.py`) |
| `egress` | the hosts the server's tools reach, for the policy |
| `timeout_seconds` | a request's timeout, default 30 |

Each tool keeps the server's description and input schema. A server that can't be reached, or whose header names a
variable that isn't set, gives no tools, and `McpTools.errors` says why; the others load. A tool's call opens the
server's client again (FastMCP clients are reentrant), so tools stay callable after loading. A server that asks for
input mid-call (elicitation) is answered through a LangGraph interrupt, as `MCPAdapter` arranges.

A tool whose schema marks an argument `x-mcp-header` (MCP 2026-07-28; GitHub's `owner` and `repo`) has it mirrored
into an `Mcp-Param-*` header, which the server checks against the body. The MCP client mirrors it only for a tool
listed in the same session, and `MCPAdapter` opens a session per call without listing, so the header was missing
and the server refused every call ("Request header mcp-param-owner does not match the request body"). Such a tool's
call lists the server's tools first, in its session (`_listed_first`).
"""

import json
import logging
import os
import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from agent_harness.tools.records import EFFECTS, ToolRecord, effect_of

log = logging.getLogger(__name__)

SERVER_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,31}")
TOOL_NAME = re.compile(r"[A-Za-z0-9_-]{1,64}")
VARIABLE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")
ENV = "HARNESS_MCP"


@dataclass(frozen=True)
class McpServer:
    name: str
    url: str
    headers: dict = field(default_factory=dict)
    include: tuple | None = None
    effects: dict = field(default_factory=dict)
    egress: tuple = ()
    timeout_seconds: float = 30.0

    def __post_init__(self):
        if not isinstance(self.name, str) or not SERVER_NAME.fullmatch(self.name):
            raise ValueError(f"MCP server name {self.name!r}: lowercase letters, digits and dashes, up to 32")
        parts = urlsplit(self.url) if isinstance(self.url, str) else None
        if parts is None or parts.scheme not in ("http", "https") or not parts.hostname:
            raise ValueError(f"MCP server {self.name}: url is an http(s) URL")
        if not all(isinstance(k, str) and isinstance(v, str) for k, v in self.headers.items()):
            raise ValueError(f"MCP server {self.name}: headers are strings")
        if self.include is not None:
            object.__setattr__(self, "include", tuple(self.include))
        for tool, effect in self.effects.items():
            if effect not in EFFECTS:
                raise ValueError(f"MCP server {self.name}: {tool} is one of {', '.join(EFFECTS)}, not {effect!r}")
        object.__setattr__(self, "egress", tuple(self.egress))
        if not 0 < self.timeout_seconds <= 600:
            raise ValueError(f"MCP server {self.name}: timeout_seconds is above 0 and at most 600")

    @classmethod
    def from_env(cls, env=None):
        """The servers `HARNESS_MCP` lists; none when it isn't set."""
        return cls.many((os.environ if env is None else env).get(ENV, ""))

    @classmethod
    def many(cls, text):
        """Servers from a JSON list of records; names are unique."""
        records = json.loads(text) if text else []
        if not isinstance(records, list):
            raise ValueError(f"{ENV} is a JSON list of servers")
        servers = []
        for record in records:
            if not isinstance(record, dict):
                raise ValueError("each MCP server is a JSON object")
            try:
                servers.append(cls(**record))
            except TypeError as error:
                raise ValueError(f"MCP server {record.get('name')!r}: {error}") from None
        names = [s.name for s in servers]
        if len(set(names)) != len(names):
            raise ValueError("MCP server names are unique")
        return servers

    @property
    def prefix(self):
        return self.name.replace("-", "_")

    def resolved_headers(self, env=None):
        """The headers with `${NAME}` filled in from `env`. Raises naming the missing variable, never a value."""
        env = os.environ if env is None else env

        def value(match):
            name = match.group(1)
            if not env.get(name):
                raise LookupError(f"MCP server {self.name} needs {name}, which is not set")
            return env[name]

        return {key: VARIABLE.sub(value, text) for key, text in self.headers.items()}

    def client(self, env=None):
        from fastmcp import Client
        from fastmcp.client.transports import StreamableHttpTransport
        transport = StreamableHttpTransport(self.url, headers=self.resolved_headers(env))
        return Client(transport, name=f"harness-{self.name}", timeout=self.timeout_seconds,
                      init_timeout=self.timeout_seconds)


@dataclass
class McpTools:
    """What loading found: the LangChain tools, their records, and each server that gave none, with why."""

    tools: list = field(default_factory=list)
    records: list = field(default_factory=list)
    errors: dict = field(default_factory=dict)


async def load_mcp_tools(servers, env=None):
    """Connect to each server, list its tools and adapt the ones agents get. A server's failure is recorded in
    `errors` and leaves the others loading."""
    found = McpTools()
    for server in servers:
        try:
            tools, records = await _server_tools(server, env)
        except Exception as error:  # noqa: BLE001 - one server's failure must not stop the others
            reason = str(error) if isinstance(error, LookupError) else f"{type(error).__name__}: {error}"
            found.errors[server.name] = reason
            log.warning("MCP server %s gave no tools: %s", server.name, reason)
            continue
        found.tools += tools
        found.records += records
    names = [t.name for t in found.tools]
    if len(set(names)) != len(names):
        raise ValueError("two MCP tools share a name")
    return found


async def _server_tools(server, env):
    from langchain.mcp import MCPAdapter
    adapter = MCPAdapter(server.client(env))  # it clones the client to answer elicitation; its tools call the clone
    adapted = await adapter.list_tools()
    if server.include is not None:
        missing = set(server.include) - {t.name for t in adapted}
        if missing:
            log.warning("MCP server %s has no tools named %s", server.name, ", ".join(sorted(missing)))
        adapted = [t for t in adapted if t.name in server.include]
    tools, records = [], []
    for tool in adapted:
        name = f"{server.prefix}_{tool.name}"
        if not TOOL_NAME.fullmatch(name):
            log.warning("MCP server %s: tool %s left out, its name %s doesn't fit 64 letters, digits, _ and -",
                        server.name, tool.name, name)
            continue
        metadata = dict(tool.metadata or {})
        annotations = ((metadata.get("mcp") or {}).get("tool") or {}).get("annotations") or {}
        by = "operator" if tool.name in server.effects else "server"
        effect = server.effects.get(tool.name) or effect_of(annotations)
        record = ToolRecord(name=name, description=tool.description, input_schema=dict(tool.args_schema or {}),
                            source="mcp", effect=effect, server=server.name, annotations=annotations,
                            annotations_by=by, egress=server.egress)
        metadata["harness"] = {"effect": effect, "egress": list(server.egress), "server": server.name,
                               "annotations_by": by}
        update = {"name": name, "metadata": metadata}
        if _mirrors_headers(tool.args_schema):
            update["coroutine"] = _listed_first(adapter.client, tool.coroutine)
        tools.append(tool.model_copy(update=update))
        records.append(record)
    return tools, records


def _mirrors_headers(schema):
    """Whether a tool's input schema marks an argument to go in an `Mcp-Param-*` header (`x-mcp-header`)."""
    properties = (schema or {}).get("properties") if isinstance(schema, dict) else None
    return isinstance(properties, dict) and any(isinstance(p, dict) and "x-mcp-header" in p
                                                for p in properties.values())


def _listed_first(client, call):
    """`call` (a tool's, which opens `client` itself) in a session that has listed the server's tools, so the MCP
    client mirrors the tool's `x-mcp-header` arguments into their headers (module notes)."""
    async def listed_then_called(**arguments):
        async with client:  # the call's own `async with client` joins this session
            await client.list_tools(cache_mode="bypass")  # from the server, so the session reads the annotations
            return await call(**arguments)
    return listed_then_called
