from types import SimpleNamespace

import pytest

pytest.importorskip("mcp")

from mcp.shared.exceptions import MCPError

from agent_harness.middleware.recovery import tool_failed


def request():
    return SimpleNamespace(tool_call={"name": "github_get_file_contents"})


def test_mcp_tool_error_includes_safe_server_details():
    error = MCPError(-32020, "Request header mcp-param-owner does not match the request body; token=topsecret")

    message = tool_failed(error, request())

    assert "code -32020" in message
    assert "Request header mcp-param-owner does not match the request body" in message
    assert "token=[REDACTED]" in message
    assert "Repeating an identical call is expected to fail the same way" in message
    assert "topsecret" not in message


def test_mcp_tool_error_redacts_bearer_credentials():
    error = MCPError(-32020, "Bearer token-value is invalid")

    message = tool_failed(error, request())

    assert "Bearer [REDACTED]" in message
    assert "token-value" not in message


def test_mcp_tool_error_supports_alternate_exception_casing():
    class McpError(Exception):
        code = -32020
        message = "Request header mismatch"

    message = tool_failed(McpError(), request())

    assert "code -32020" in message
    assert "Request header mismatch" in message


def test_mcp_tool_error_message_is_truncated():
    error = MCPError(-32020, "x" * 250)

    message = tool_failed(error, request())

    assert "x" * 200 in message
    assert "x" * 201 not in message


def test_other_tool_errors_keep_existing_handling():
    message = tool_failed(ValueError("unsafe detail"), request())

    assert "failed with ValueError" in message
    assert "unsafe detail" not in message
    assert "Repeating an identical call" not in message
