"""The harness's one backend: LangChain's CompositeBackend with the harness's checks in front.

`HarnessBackend` routes every file operation to a stock Deep Agents backend (`AgentSandbox` or `StateBackend`
by default, `StoreBackend` for durable mounts, `VectorBackend` where files are also searched by meaning,
`BoardBackend` for the estate console's Work board, kept in Postgres by `Board`) after checking, once, that the
path is well formed, that the mount allows the operation, and that the write fits its budget. A refusal comes back
as the operation's own result with `error` set, so the model can act on it; failures of the stores themselves are
left to LangGraph's retries and error handlers.
"""

from agent_harness.backend.board import Board, BoardRefusal
from agent_harness.backend.board_files import BoardBackend
from agent_harness.backend.harness import HarnessBackend
from agent_harness.backend.mounts import Mount, MountTable
from agent_harness.backend.namespaces import (
    agent_memory, caller, label, learned_skills, library, namespace, org_policies, org_skills, user_memory, user_skills,
)
from agent_harness.backend.sandbox import AgentSandbox, ToolCallScope
from agent_harness.backend.vectors import QWEN3_QUERY, VectorBackend, prefixes

__all__ = ["QWEN3_QUERY", "AgentSandbox", "Board", "BoardBackend", "BoardRefusal", "HarnessBackend", "Mount",
           "MountTable", "ToolCallScope", "VectorBackend", "agent_memory", "caller", "label", "learned_skills",
           "library", "namespace", "org_policies", "org_skills", "prefixes", "user_memory", "user_skills"]
