"""AgentSandbox: a Deep Agents sandbox over kubernetes-sigs/agent-sandbox (k8s-agent-sandbox 1.x).

The sandbox is a pod running sandboxd, claimed from a warm pool. `BaseSandbox` runs reads, searches and
edits as shell commands through `execute`, with real absolute paths; commands run in the workspace,
sandboxd's root. Writes and transfers go through sandboxd's file API, which reaches the workspace only, so
the file tools write under it (`/workspace` in the pod) and say so for any other path. Build
`HarnessBackend` with `artifacts_root` at the workspace too, so offloaded output lands somewhere writable.

`execute` is where the harness's command handling lives, because Deep Agents' `execute` tool calls the default
sandbox directly (`execute_with_offload`), past `HarnessBackend`. Capture offload is off, so `execute` gets the
command as the model wrote it: with it on, Deep Agents wraps every command in its own capture script, and the
record below would hold the wrapper instead. Large output is cut to the budget below instead.

1. **Lost replies.** Inside a tool call (`ToolCallScope`), the command's result is recorded in the workspace
   under the call's id before the reply goes back, each different command the call runs under its own number
   (a file tool can run more than one: `delete` checks, then removes). Run again for the same call, as a retry
   or a resumed graph does, each returns its recorded result instead of running a second time. A command that
   started but never recorded a result is not run again either: the model is told to check its effects first.
2. **Budget.** Output past `max_output_bytes` is cut and marked truncated.

Commands reach sandboxd's `ProcessService.Execute` over gRPC (`run_in`) with the request and reply encoded here,
three small messages, so the client's `grpc` extra and the protobuf 7 runtime its stubs need aren't required: the
platform image's NeMo Retriever pins protobuf 6 (through `nvidia-riva-client`), and the two can't be installed
together. The claim, the files and the channel are k8s-agent-sandbox's own.
"""

import contextvars
import json
import re

from deepagents.backends.protocol import ExecuteResponse, FileDownloadResponse, FileUploadResponse
from deepagents.backends.sandbox import BaseSandbox
from langchain.agents.middleware import AgentMiddleware

_TOOL_CALL = contextvars.ContextVar("agent_harness_tool_call", default=None)   # (call id, the commands it ran)
_RUNS = ".harness/runs"
EXECUTE = "/process.v1.ProcessService/Execute"


def _varint(value):
    value &= (1 << 64) - 1          # a negative int32 goes out as ten bytes of two's complement, as protobuf writes it
    out = bytearray()
    while True:
        byte, value = value & 0x7F, value >> 7
        out.append(byte | (0x80 if value else 0))
        if not value:
            return bytes(out)


def _field(number, payload):
    return _varint(number << 3 | 2) + _varint(len(payload)) + payload


def execute_request(command):
    """`ExecuteRequest{config: ProcessConfig{command: ["/bin/sh", "-c", command]}}`, as protobuf encodes it."""
    return _field(1, b"".join(_field(1, part.encode()) for part in ("/bin/sh", "-c", command)))


def _read_varint(data, at):
    shift = value = 0
    while True:
        byte = data[at]
        at += 1
        value |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return value, at
        shift += 7


def execute_response(data):
    """`(exit_code, stdout, stderr)` from an encoded `ExecuteResponse`; fields it doesn't know are skipped."""
    exit_code, out, at = 0, {2: b"", 3: b""}, 0
    while at < len(data):
        key, at = _read_varint(data, at)
        number, kind = key >> 3, key & 7
        if kind == 0:
            value, at = _read_varint(data, at)
            if number == 1:
                exit_code = value - (1 << 64) if value >= 1 << 63 else value
        elif kind == 2:
            size, at = _read_varint(data, at)
            if number in out:
                out[number] = data[at:at + size]
            at += size
        elif kind in (1, 5):
            at += 8 if kind == 1 else 4
        else:
            raise ValueError(f"an ExecuteResponse with wire type {kind}")
    return exit_code, out[2], out[3]


def run_in(sandbox, command, timeout):
    """Run a shell command in a k8s-agent-sandbox `Sandbox`; returns `(stdout, stderr, exit_code)`. On sandboxd it
    calls `ProcessService.Execute` itself over the client's channel; a command past `timeout` exits 124."""
    connector = getattr(sandbox, "connector", None)
    if connector is None or not connector.is_sandboxd():
        result = sandbox.commands.run(command, timeout=timeout)
        return result.stdout or "", result.stderr or "", result.exit_code
    import grpc

    connector.connect()
    channel = connector.grpc_channel()
    try:
        reply = channel.unary_unary(EXECUTE)(execute_request(command), timeout=timeout)
    except grpc.RpcError as exc:
        if exc.code() == grpc.StatusCode.DEADLINE_EXCEEDED:
            return "", f"Command timed out after {timeout:g} seconds", 124
        if exc.code() == grpc.StatusCode.UNAVAILABLE:
            connector.invalidate_sandboxd_transport(channel)
        raise RuntimeError(f"sandboxd process service failed ({exc.code()}): {exc.details()}") from exc
    exit_code, out, err = execute_response(reply)
    return out.decode(errors="replace"), err.decode(errors="replace"), exit_code


class ToolCallScope(AgentMiddleware):
    """Makes the current tool call's id visible to the sandbox, so a re-run of the call is recognized."""

    @staticmethod
    def _scope(request):
        call = request.tool_call.get("id")
        return _TOOL_CALL.set((call, []) if call else None)

    def wrap_tool_call(self, request, handler):
        token = self._scope(request)
        try:
            return handler(request)
        finally:
            _TOOL_CALL.reset(token)

    async def awrap_tool_call(self, request, handler):
        token = self._scope(request)
        try:
            return await handler(request)
        finally:
            _TOOL_CALL.reset(token)


class AgentSandbox(BaseSandbox):
    enable_capture_offload = False   # so a command is run and recorded as the model wrote it, not in Deep Agents' wrapper

    def __init__(self, sandbox, *, root="/workspace", default_timeout=120, max_output_bytes=32768):
        self._sandbox, self.root = sandbox, root.rstrip("/")
        self._default_timeout, self._max_output_bytes = default_timeout, max_output_bytes

    @property
    def id(self):
        return self._sandbox.claim_name

    def release(self):
        """Delete the sandbox now, rather than at its claim's shutdown time. Safe to call twice."""
        self._sandbox.terminate()

    def _relative(self, path):
        prefix = self.root + "/"
        return path[len(prefix):] if isinstance(path, str) and path.startswith(prefix) and len(path) > len(prefix) else None

    def _run(self, command, timeout):
        stdout, stderr, exit_code = run_in(self._sandbox, command, timeout or self._default_timeout)
        output = stdout + stderr
        body = output.encode()
        truncated = len(body) > self._max_output_bytes
        if truncated:
            output = body[:self._max_output_bytes].decode(errors="ignore")
        return {"output": output, "exit_code": exit_code, "truncated": truncated}

    def run(self, command, *, timeout=None):
        """A command the harness runs itself, not the model's: not recorded under the tool call."""
        return ExecuteResponse(**self._run(command, timeout))

    def upload_stream(self, path, stream, *, timeout=600):
        """Write a large file into the workspace from a binary file object, sent in chunks."""
        relative = self._relative(path)
        if relative is None:
            raise ValueError(self._outside(path))
        self._sandbox.files.write(relative, stream, timeout=timeout)

    def execute(self, command, *, timeout=None):
        scope = _TOOL_CALL.get()
        if scope is None:
            return ExecuteResponse(**self._run(command, timeout))
        call, commands = scope
        if command not in commands:   # a retry inside the call runs the same commands again, under the same numbers
            commands.append(command)
        number = commands.index(command)
        record = f"{_RUNS}/{re.sub(r'[^A-Za-z0-9_-]', '_', call)}{f'.{number}' if number else ''}.json"
        files = self._sandbox.files
        if files.exists(record):
            seen = json.loads(files.read(record))
            if "exit_code" in seen:
                return ExecuteResponse(output=seen["output"], exit_code=seen["exit_code"], truncated=seen["truncated"])
            return ExecuteResponse(exit_code=125, output="This command was started for this tool call before its "
                                   "reply was lost, so whether it finished is unknown. It was not run again; check "
                                   "its effects before running it again.")
        files.write(record, json.dumps({"command": command}))
        done = self._run(command, timeout)
        files.write(record, json.dumps(done))
        return ExecuteResponse(**done)

    def _outside(self, path):
        return f"{path} is outside {self.root}, the sandbox's workspace; write files under {self.root}/"

    def upload_files(self, files):
        out = []
        for path, content in files:
            relative = self._relative(path)
            if relative is None:
                out.append(FileUploadResponse(path=path, error=self._outside(path)))
                continue
            try:
                self._sandbox.files.write(relative, content)
                out.append(FileUploadResponse(path=path))
            except Exception as exc:  # the protocol answers per file and never raises
                out.append(FileUploadResponse(path=path, error=f"upload failed: {exc}"))
        return out

    def download_files(self, paths):
        out = []
        for path in paths:
            relative = self._relative(path)
            if relative is None:
                out.append(FileDownloadResponse(path=path, error=self._outside(path)))
                continue
            try:
                out.append(FileDownloadResponse(path=path, content=self._sandbox.files.read(relative)))
            except Exception as exc:  # the protocol answers per file and never raises
                out.append(FileDownloadResponse(path=path, error=f"download failed: {exc}"))
        return out
