# Note 5. Storage by path

HarnessBackend extends Deep Agents' CompositeBackend. It checks each operation once, for path, the mount's rights and
size, then routes it by path: to Deep Agents' own backends, or to the harness's board, vector, tensor and Axis backends.
Underneath is one contract: nine operations, each with an async twin. A sandbox adds a tenth, execute.

## Paths, backends and access

- / (the default): the team's sandbox pod, or the thread's LangGraph state. Read and write; the only place files are
  deleted.
- /memories/user/, /memories/agent/, /memories/team/: PostgresStore. Read and write, across threads.
- /policies/, /skills/org/, /memories/project/, /traces/, /issues/: PostgresStore, kept by operators. Read-only to agents.
- /skills/learned/: PostgresStore. Read and write: playbooks an agent learns are kept.
- /knowledge/ and /library/: pgvector, embedded by Nemotron and searched by meaning. Knowledge is read and write;
  libraries are read-only.
- /tensors/: TensorStore, zarr v3. Read-only, with read and scan caps.
- /board/: the Postgres work schema. Edits become board intents, read live by the Estate console.
- /axis/: Axis Learning's API. Read-only, and only for a run acting for that household.
