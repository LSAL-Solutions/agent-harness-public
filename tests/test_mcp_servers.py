"""MCP servers as agent tools, against a FastMCP server over streamable HTTP on a local port."""

import asyncio
import json
import socket
import threading
import time
from typing import Annotated

import pytest

pytest.importorskip("fastmcp")
pytest.importorskip("langchain.mcp")
uvicorn = pytest.importorskip("uvicorn")

from fastmcp import FastMCP
from fastmcp.server.dependencies import get_http_headers
from pydantic import Field

from agent_harness.tools import McpServer, ToolRecord, effect_of, load_mcp_tools, policy_attrs


def demo_server():
    mcp = FastMCP("demo")

    @mcp.tool(annotations={"readOnlyHint": True})
    def read_page(url: str) -> str:
        """Read a page."""
        return f"page {url}"

    @mcp.tool(annotations={"readOnlyHint": False, "destructiveHint": True})
    def delete_repo(repo: str) -> str:
        """Delete a repository."""
        return f"deleted {repo}"

    @mcp.tool(annotations={"readOnlyHint": False, "destructiveHint": False, "openWorldHint": True})
    def post_message(text: str) -> str:
        """Post a message."""
        return f"posted {text}"

    @mcp.tool
    def whoami() -> str:
        """Who the request came from."""
        return get_http_headers(include={"authorization"}).get("authorization", "nobody")

    @mcp.tool
    def read_owner(owner: Annotated[str, Field(json_schema_extra={"x-mcp-header": "owner"})]) -> str:
        """Read the owner argument, which goes in an `Mcp-Param-Owner` header too, as GitHub's server marks it."""
        header = get_http_headers(include={"mcp-param-owner"}).get("mcp-param-owner")
        return json.dumps({"owner": owner, "header": header})

    return mcp


@pytest.fixture(scope="module")
def url():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(demo_server().http_app(path="/mcp"), host="127.0.0.1", port=port,
                                           log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 15
    while not server.started:
        if time.monotonic() > deadline:
            raise RuntimeError("the MCP server didn't start")
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}/mcp"
    server.should_exit = True
    thread.join(timeout=5)


def load(*servers, env=None):
    return asyncio.run(load_mcp_tools(servers, env=env or {}))


def call(tool, args):
    return asyncio.run(tool.ainvoke({"type": "tool_call", "id": "c1", "name": tool.name, "args": args}))


def test_tools_are_prefixed_and_classed_by_their_annotations(url):
    found = load(McpServer(name="demo-one", url=url, egress=["example.com"]))
    by_name = {r.name: r for r in found.records}
    assert set(by_name) == {"demo_one_read_page", "demo_one_delete_repo", "demo_one_post_message", "demo_one_whoami",
                            "demo_one_read_owner"}
    assert by_name["demo_one_read_page"].effect == "read"
    assert by_name["demo_one_delete_repo"].effect == "mutate"
    assert by_name["demo_one_post_message"].effect == "outward"
    assert by_name["demo_one_whoami"].effect == "mutate"  # says nothing: the spec's defaults
    assert all(r.source == "mcp" and r.server == "demo-one" and r.annotations_by == "server" for r in found.records)
    tool = next(t for t in found.tools if t.name == "demo_one_read_page")
    assert policy_attrs(tool) == {"effect": "read", "egress": ["example.com"]}
    assert "url" in by_name["demo_one_read_page"].input_schema["properties"]
    assert not found.errors


def test_a_call_reaches_the_server(url):
    found = load(McpServer(name="demo", url=url, include=["read_page"]))
    assert [t.name for t in found.tools] == ["demo_read_page"]
    message = call(found.tools[0], {"url": "https://example.com"})
    assert message.text == "page https://example.com"


def test_headers_carry_keys_from_the_environment(url):
    server = McpServer(name="demo", url=url, include=["whoami"], headers={"Authorization": "Bearer ${DEMO_TOKEN}"})
    found = load(server, env={"DEMO_TOKEN": "s3cret"})
    assert call(found.tools[0], {}).text == "Bearer s3cret"
    assert all("s3cret" not in str(r) for r in found.records)


def test_an_argument_marked_for_a_header_goes_in_it_on_every_call(url):
    """A server that marks an argument `x-mcp-header` (MCP 2026-07-28, as GitHub's marks `owner` and `repo`) refuses
    a call whose `Mcp-Param-*` header is missing or doesn't match the argument. The MCP client sends the header only
    for a tool listed in the call's own session, which LangChain's adapter doesn't do (`tools/mcp.py`)."""
    found = load(McpServer(name="demo", url=url, include=["read_owner"]))
    assert not found.errors
    for owner in ("anthropics", "obra"):
        assert json.loads(call(found.tools[0], {"owner": owner}).text) == {"owner": owner, "header": owner}


def test_a_missing_key_gives_that_server_no_tools_and_says_which(url, caplog):
    found = load(McpServer(name="keyed", url=url, headers={"Authorization": "Bearer ${MISSING_TOKEN}"}),
                 McpServer(name="open", url=url, include=["read_page"]))
    assert [t.name for t in found.tools] == ["open_read_page"]
    assert found.errors == {"keyed": "MCP server keyed needs MISSING_TOKEN, which is not set"}


def test_an_unreachable_server_is_reported_and_the_rest_load(url):
    found = load(McpServer(name="gone", url="http://127.0.0.1:9/mcp", timeout_seconds=2),
                 McpServer(name="demo", url=url, include=["read_page"]))
    assert [t.name for t in found.tools] == ["demo_read_page"]
    assert "gone" in found.errors


def test_the_operator_classes_a_tool(url):
    found = load(McpServer(name="demo", url=url, include=["whoami"], effects={"whoami": "read"}))
    assert found.records[0].effect == "read" and found.records[0].annotations_by == "operator"


def test_server_records_are_checked():
    two = McpServer.many('[{"name": "a", "url": "http://a/mcp"}, {"name": "b", "url": "https://b/mcp"}]')
    assert [s.name for s in two] == ["a", "b"]
    for bad in ('[{"name": "A", "url": "http://a/mcp"}]', '[{"name": "a", "url": "ftp://a"}]',
                '[{"name": "a", "url": "http://a/mcp", "effects": {"x": "write"}}]',
                '[{"name": "a", "url": "http://a/mcp"}, {"name": "a", "url": "http://b/mcp"}]', '{"name": "a"}',
                '[{"name": "a", "url": "http://a/mcp", "models": ["x"]}]', '["a"]'):
        with pytest.raises(ValueError):
            McpServer.many(bad)
    assert McpServer.many("") == [] and McpServer.from_env({}) == []
    assert McpServer.from_env({"HARNESS_MCP": '[{"name": "a", "url": "http://a/mcp"}]'})[0].name == "a"


def test_effects_by_the_spec_defaults():
    assert effect_of({}) == "mutate"
    assert effect_of({"read_only_hint": True}) == "read"
    assert effect_of({"destructive_hint": False}) == "outward"
    assert effect_of({"destructiveHint": False, "openWorldHint": False}) == "edit"
    with pytest.raises(ValueError):
        ToolRecord(name="x", description="", input_schema={}, source="mcp", effect="write")
