# Where the harness's code is

## agent-harness (`src/agent_harness/`)

- `agents/`: records (`records.py`), capabilities (`capabilities.py`, every agent's middleware in `standard()` order), the builder (`builder.py`), routes (`routing.py`), what agent-protocol serves (`serving.py`), the platform profiles (`profiles.py`, `agent_profiles/`).
- `middleware/`: recovery (tool errors, retries, fallback), approvals (Cedar policy and `interrupt_on`), Switchyard routing, members waiting on a person, record options.
- `context/`: the fleet's model cards (`fleet.py`) and context sized to each model's window (`harness_context.py`).
- `backend/`: the composite backend, its mounts, the attempt fence, store namespaces, the sandbox, vectors, the work board.
- `worker/`: one attempt's backend, sandbox, tools and agent.
- `tools/`: MCP servers as tools, and tool records.
- `retrieval/`, `typed/`, `skill_authoring.py`, `tuning/` (this loop).
- Tests are in `tests/`; docs in `docs/` (`MIDDLEWARE.md`, `AGENTS.md`, `MODEL_ROUTING.md`).

## agent-protocol (`server/ap_server/`)

- `registry.py`: agents, threads and runs; how a run starts, streams, stops for a person and resumes.
- `identity.py` (callers, tenants, run tokens), `policy.py` (Cedar), `routers/` (the HTTP routes), `a2a_server.py`.
- `traces.py` (the traces this loop reads) and `schedules.py` (what starts it).
- Tests are in `server/tests/`.

## What a trace says

`status` and `error`; `messages` the run added (tool calls, tool results with `status: error`, the answering model in `response_metadata`, reasoning); `answers` (each tool call a person approved, edited or rejected); `asked` (what the run stopped for); `agent` and `agent_metadata` (version, model or route).
