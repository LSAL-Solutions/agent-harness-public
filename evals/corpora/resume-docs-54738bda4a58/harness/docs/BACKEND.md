# The backend

Every file a Deep Agents agent touches goes through one class, `HarnessBackend`
(`src/agent_harness/backend/`): the agents agent-protocol serves, whose memory scopes are its mounts (the
`Memory` capability, `agents/capabilities.py`). It is LangChain's
`CompositeBackend` with the harness's checks in front of the routing. The backends it routes to are stock Deep
Agents classes. This is the first layer of the rewrite; the design is the
[backend canvas](https://claude.ai/artifact/Pw6kcT5U1wWVc1TQbbNStu).

```python
from agent_harness.backend import HarnessBackend, Mount, MountTable, VectorBackend, namespace
from deepagents.backends import StateBackend, StoreBackend

backend = HarnessBackend(MountTable(StateBackend(), {
    "/policies/":  Mount(StoreBackend(store=store, namespace=namespace(tenant, "org", "policies")), writable=False),
    "/memories/":  StoreBackend(store=store, namespace=namespace(tenant, "agent", agent_id)),
    "/knowledge/": VectorBackend(store, namespace(tenant, "knowledge", base_id)),
}))
agent = create_deep_agent(model=model, backend=backend)
```

A served agent's mounts are made by `Memory` from its record, with namespaces that read whom each run is for
([Served agents](#served-agents)); `namespace(...)` is a fixed one.

## What each call goes through

1. **Path.** An absolute path of at most 512 characters, with no `.` or `..` segment, NUL or backslash.
2. **Mount.** The path is routed with the composite's own rule (`_route_for_path`), and that mount's policy
   applies:
   - a read-only mount refuses `write`, `edit`, `upload_files` and `delete`;
   - `delete` works only where a mount allows it, which by default is the default mount alone, so a
     durable mount never loses a file.
3. **Size.** A write, an upload or an edit's new text over `max_file_bytes` (128 KiB) is refused, except for
   Deep Agents' own offloads under `artifacts_root` (`large_tool_results/`, `conversation_history/`, `blobs/`):
   they exist because something was too big for context, and refusing them would keep it there.

A refusal is the operation's own result with `error` set (`WriteResult(error=…)`), so it reaches the model as the
tool's answer. Batch calls refuse file by file and keep their
order. An exception from a backend itself, such as a store that is down, is not caught: it reaches
LangGraph, whose retry policy and error handlers decide what happens.

## Mounts

| Prefix | Backend | Lives in |
| --- | --- | --- |
| `/` (default) | the team's sandbox (`harness.sandbox`), or `StateBackend` | the sandbox pod, or the thread's checkpoint |
| `/memories/…`, `/policies/`, `/skills/org/`, `/skills/learned/`, `/traces/`, `/issues/` | `StoreBackend` | the LangGraph store |
| `/knowledge/`, `/library/<name>/` | `VectorBackend`; a library is read-only, a corpus loaded outside runs | the LangGraph store, searchable by meaning |
| `/board/` | `BoardBackend`: the estate console's Work board as files; edits become the board's intents | Postgres, the `work` schema (`docs/BOARD.md`) |
| `/tensors/` | `TensorBackend`: a TensorStore (zarr v3 arrays) as files and as tensors; read-only unless the store takes changes | the tensor store's key-value store: the ML workspace's `tensorstore-<env>` over HTTP |
| `/workflows/`, `/skills/` | the shipped workflows and skills, read-only | the package |

`StoreBackend` is the only native backend whose files outlive a thread; `StateBackend` files go with it.
In production the store is LangGraph's `PostgresStore` (`agent_harness.backend.store.postgres_store`), in
the same database as the checkpointer. A fixed namespace (`namespace(...)`) ignores the runtime, so its scope is
set when the backend is built; a served agent's read whom the run is for. Their components are checked against
what `StoreBackend` accepts.

## Searching by meaning

`VectorBackend` (`backend/vectors.py`) is a custom backend on LangChain's contract: files an agent can also
find by meaning, not only by name (`glob`) or exact words (`grep`).

- **Files are stock `StoreBackend` items** under `(*namespace, "files")`, so read, ls, glob and grep work as
  on any mount.
- **Passages sit beside them** under `(*namespace, "passages")`. Each text file is cut into passages:
  paragraphs packed to about 1,200 characters, cut between lines when a paragraph is longer, and a single line
  longer than that is cut within itself, at a space (a minified file would otherwise be one passage of any length).
  Each passage records its file, its lines, and the small `meta` dict the file was loaded with (`library.py`).
- **Only passages are embedded.** The store indexes the `text` field, which only passages carry. In
  production that's `PostgresStore` with pgvector (`postgres_store(dsn, embeddings=…, dims=…)`) and an
  embedding model on the fleet (`fleet_embeddings`). A file is embedded passage by passage, never whole.
  The two namespaces are siblings because a store search covers everything under a prefix.
- **The fleet's model is Nemotron-3-Embed-1B**, served as `vllm-embed` in the llm namespace (quantlay-infra
  `platform/llm/34-vllm-embed.yaml`). It returns 2,048 dimensions; pgvector's index takes at most 2,000, so
  `fleet_embeddings(..., dimensions=1024)` asks for the first 1,024 on every request (Matryoshka, re-normalised
  by vLLM).
- **Each side gets the model's prompt.** Nemotron-3-Embed embeds `query: <text>` and `passage: <text>`
  (`prefixes(model)` gives a model's pair; Qwen3-Embedding's is an instruction and nothing). The stores embed
  queries and passages through the same call, so `VectorBackend` puts them on the text: `query_prefix` on the
  query in `search`, `passage_prefix` on each passage's stored `text`, taken off again in search results.
- **Passages are written before the file.** If the embedding model is down, the write fails with a
  message and the file isn't saved, so search never misses a file that exists. Edits re-cut the file;
  deletes drop its passages. Binary files are kept but not searchable.

`HarnessBackend.search(query, path=None)` searches every mount whose backend can, or the one `path`
routes to. It's checked like a read, and merges results best first, with paths as the model
sees them. The model reaches it through the `knowledge` skill: `retrieval.BackendRetriever` makes each
searchable mount a knowledge base for `search_knowledge` (`docs/AGENT_TOOLS.md`). Each result names its file and
lines, and the model reads the file with `read_file`.

## Tensors

`TensorBackend` (`backend/tensors.py`) is a custom backend on LangChain's contract over a store of zarr v3 arrays that
[TensorStore](https://google.github.io/tensorstore/) opens: a directory, S3, memory, or an HTTP server (read-only). In
the ML workspace that is quantmodel's tensor store (`src/tensors`, `tensorstore-<env>.ml:8080/zarr/`): each game's
published population (`population/<gameId>/`, its columns keyed by market and player), every run of its full
population and the live engine's inputs (`games/<gameId>/`, the current ones named), the engine's other tensors
(`families/`), and the profiles.

- **As files.** Groups and arrays are directories whose `zarr.json` says what they are; `catalog.json` and the
  profiles are JSON; a virtual `/README.md` explains the layout. Chunks are binary and stay out of listings. A store
  its key-value store can't list (HTTP) is listed from its `index.json`, every key but the chunks.
- **As tensors.** `HarnessBackend.tensor_*` routes to the mount whose backend has the operation, checked like
  a read (`tensor_create`, `tensor_write` and `tensor_set_attributes` like a write, so a read-only mount refuses them),
  with paths as the model sees them: `tensor_catalog`, `tensor_info`, `tensor_keys`, `tensor_read`, `tensor_stats`,
  `tensor_histogram`, `tensor_joint`, `tensor_query`, `tensor_thresholds`, `tensor_compare`, `tensor_check`.
  `HarnessBackend.tensor_mounts()` lists the tensor mounts.
- **Index transforms** are TensorStore's own syntax over `t` (the array) and `d` (`tensorstore.d`): `t[0:8, 3]`,
  `t[d['path'][0:100]]`, `t.oindex[[0, 2], :]`, `t[d['path'].stride[64]]`, `t.T`. They are parsed and checked node by
  node (those names; numbers, labels, slices, lists, `...`, `newaxis`; the index-transform operations), never
  evaluated. `select` picks rows of a keyed axis by name (`{"column": ["MONEYLINE:H"]}`).
- **Populations.** `tensor_query` reports the count matching `where` alone and, when `given` is set, the count and
  share matching both `given` and `where`; `tensor_thresholds` gives over, under and push at each line; `tensor_keys`
  finds a column by the measure's label and the player's name. A missing value (the array's `missing` attribute) is
  null and never counted.
- **Bounds.** A read returns at most `max_cells` values (4,096 by default), a statistic reads at most `max_scan_cells`
  (32 Mi); an index past them is refused with what to do instead.

The `tensors` memory scope mounts it at `/tensors/` from `metadata.tensorstore` or `HARNESS_TENSORSTORE_URL`
(`HARNESS_TENSORSTORE_WRITABLE` for one that takes changes), and the `Tensors` capability gives the agent the tools
(`tools.tensors`, `harness.tensors`) and the `tensors` skill. `tensorstore`, NumPy and `ml-dtypes` are the `tensors`
extra, in the platform image.

## Served agents

The agents agent-protocol serves work on the same class. Their graph is built once per version, so their mounts
resolve whom a run is for at each call: `StoreBackend` and `VectorBackend` take the store at call time (the
server's) and a namespace factory that reads the tenant and person from the runtime (`backend.namespaces.caller`).
The `Memory` capability (`agents/capabilities.py`) mounts what the record's `memory` scopes name:

| Prefix | Backend | Namespace | |
| --- | --- | --- | --- |
| default | `StateBackend` | the thread | deletable |
| `/memories/user/`, `/memories/agent/`, `/memories/team/` | `StoreBackend` | `(tenant, "user", person)`, … | writable, no delete |
| `/memories/project/`, `/policies/`, `/skills/org/`, `/traces/`, `/issues/` | `StoreBackend` | the project's, the organization's, agent-protocol's | read-only |
| `/skills/learned/` | `StoreBackend` | the agent's, or the person's in a domain | writable |
| `/knowledge/` | `VectorBackend` | `(tenant, "knowledge", metadata.knowledge_base)` | writable, searchable |
| `/library/<name>/` | `VectorBackend`, one per library | `(tenant, "library", name)`: each skill library the agent loads (`library`), or `metadata.libraries`; every shipped skill library (`libraries`) | read-only, searchable |
| `/tensors/` | `TensorBackend` | the store at `metadata.tensorstore` or `HARNESS_TENSORSTORE_URL` | read-only unless `HARNESS_TENSORSTORE_WRITABLE`; the tensor tools |
| `/board/` | `BoardBackend` | the Work board in Postgres (`HARNESS_BOARD_DATABASE`, else `APS_DATABASE`), as the agent | edits become the board's intents; nothing is deleted |
| `/workflows/` | the shipped workflows | | read-only |
| `/skills/` | the shipped skills | | read-only |

- **Search.** An agent with `/knowledge/` or a `/library/<name>/` gets the `knowledge` skill and `search_knowledge`
  over them (`Knowledge`: `knowledge`, and `library-<name>` for each library), whether or not its record names
  `harness.knowledge`.
- **Listing.** A directory with mounts beneath it lists them, as `/` lists every mount: `ls /library/` shows each
  library.
- **Attached documents** (`middleware/uploads.py`). When a run starts with a person's message, each attached
  document with text (a text file, a PDF's text through `pypdf`; `backend/documents.py`) is written to
  `/knowledge/uploads/`, in parts within the file limit, and indexed. Its block in the message becomes a note
  naming the files. A file with no text to read stays in the message as it came.
- **The library** is loaded outside runs: `python -m agent_harness.backend.library <tenant> <corpus> <files or
  directories>` writes agent-protocol's store (`APS_DATABASE`) with the same index.
  - **`--check`** loads nothing and needs no database or embedding model: it lists each file, the library it would go
    to, its passages and its title, and exits 1 for a file with nothing to search, a manifest that names a file that
    isn't there, or a corpus in a shallow clone (every file's `as_of` would be the checkout's last commit date). It is
    the corpus's CI check.
  - **`--prune`** removes, after loading, what the corpus no longer has (a deleted file, or one now marked
    `public: false`) from the library and its archive. Use it for a corpus loaded whole from one place.
  - **Facts the loader finds:** each text file's passages carry its `project` (the folder it sits in), `title` (its first
    heading) and `as_of` (its last commit, else its modification time), and search hands them back as `meta`.
  - **Exceptions in a `manifest.yaml`** (or `.json`) beside the files, keyed by the file's path in the library: `summary`
    (one line), `public: false` (not loaded), and `supersedes: [paths]`.
  - **Superseded files are archived, not deleted.** They go to the library `<corpus>-archive`, mounted at
    `/library/<corpus>-archive/` and reached through `search_knowledge` (base `library-<corpus>-archive`), so a question
    about what changed is still answerable and the live library holds only current text. A file that changes sides
    leaves the library it was in. A name in the manifest that isn't in the corpus is an error. The archive holds
    only what a manifest has superseded, so it is empty until one does: the deployed résumé corpus (2026-12-08) has
    no `supersedes` entries, its archive mount is empty, and what changed is told in the notes' own words.
  - **Several corpora.** A tenant holds as many corpora as it has been loaded with, each loaded and pruned from its own
    directory: `--prune` of one never touches another or its archive. The live résumé loads two into
    `resume-visitors`: `resume`, the curated notes (`corpus/`, with `resume-archive`), and `resume-docs`, the READMEs and
    docs of the repositories the site mentions (live-resume's `ci/sync_docs.py` writes them to a directory, each file
    dated from its source commit through its modification time, with the facts the loader finds: `project` is the
    repository's folder). A directory a tool generates may carry its own `manifest.yaml` marking its report files
    (`SOURCES.json`, `SYNC_REPORT.*`) `public: false`, so only the documents are loaded and pruned.
- **Retrieve first.** An agent whose record names `metadata.retrieve_first: ["/library/<corpus>/", ...]` has the
  visitor's question searched in each of those mounts before the run (`middleware/retrieve_first.py`, the `Retrieves`
  capability). Each mount's best passages that fit its own budget (8 passages, 4 documents, 6,000 tokens) follow the
  question on each model call under "Here is the information from the knowledge base for this question", a section per
  mount in the order named, and never enter the thread's saved history. A budget per mount means a big library never
  crowds a small curated one out. Only the named mounts are searched: the archive isn't. The block names an archive's
  knowledge base ("search the earlier versions: `search_knowledge`, base `library-<corpus>-archive`") only when that
  archive holds something for the tenant, which it learns by asking it for one passage: an empty archive is mounted all
  the same, and a pointer to it sent the model searching, listing and grepping for what was never there (2026-12-08). A
  mount whose search fails adds nothing and is logged; the others still answer, and it never fails the run. An agent that
  retrieves first has `search_knowledge` from its first model call (`Knowledge` binds it): the block and a prompt send the
  model there without the `knowledge` skill read first, and a skill tool is not shown before that (a call to it came back
  "search_knowledge is not a valid tool" on 2026-12-08); `ask_knowledge` stays a skill tool. A profile sets it with
  `corpora` (the libraries its `library` scope mounts) and `retrieve_first` (the ones to search first, which `corpora`
  must include). A
  mounted library that is not named is reached on demand through `search_knowledge` (base `library-<corpus>`):
  `resume-ask` mounts `resume`, `resume-archive` and `resume-docs` and retrieves first from `resume`, then `resume-docs`,
  so the curated notes lead and the project documentation comes with every question it matches (on 2026-12-07 Haiku
  never searched the docs on demand, even when asked to). Where the docs' generator withheld something it wrote `[internal]`,
  and the prompt tells the agent to say so and never guess it. **A ranker** orders each mount's 24 candidates before the budget meets
  them: `metadata.retrieve_first_ranker` is `cosine` (the search's own order, and what an agent with none gets), `rerank` (a
  cross-encoder over `HARNESS_RERANK_URL`) or `euler_frenet` (an evidence graph of the candidates, ranked by the Euler-Frenet
  kernel); a deployment sets it with `rankers` and an eval arm with `ranker` ([MIDDLEWARE.md](MIDDLEWARE.md),
  [EVALS.md](EVALS.md#rankers)). The block's format does not change, and a ranker that cannot run leaves the cosine order.
- **The index.** agent-protocol opens its store with `APS_STORE_INDEX=agent_harness.backend.store:server_index`:
  the fleet's embedding model from `HARNESS_EMBED_*`. Without it, a write to `/knowledge/` comes back "not saved:
  the store has no vector index", and nothing is kept unsearchable.

## The sandbox

`AgentSandbox` (`backend/sandbox.py`) is what a team that runs code works in: a Deep Agents `BaseSandbox` over a
sandbox claimed from kubernetes-sigs' agent-sandbox with `k8s-agent-sandbox` 1.x (the `sandbox` extra). The pod runs `sandboxd`; the harness reaches it by pod IP (`claims.sandbox_client`).
The pool, its template and the controller are in quantlay-infra (`platform/agent-sandbox`,
`platform/agent-harness/05-agent-sandbox.yaml`).

```python
from agent_harness.backend import HarnessBackend, MountTable, ToolCallScope
from agent_harness.backend.claims import TeamSandbox

sandbox = TeamSandbox("general")         # claimed from the warm pool at its first call, by the run's tenant
backend = HarnessBackend(MountTable(sandbox, routes), artifacts_root="/workspace")
agent = create_deep_agent(model=model, backend=backend, middleware=[ToolCallScope()])
```

- **Paths.** Reads, searches and edits run as shell commands with real absolute paths. Writes and
  transfers go through `sandboxd`'s file API, which reaches `/workspace` only, so the file tools write under
  `/workspace` and say so for any other path. `artifacts_root="/workspace"` puts Deep Agents' offloaded
  output there too.
- **`execute` is handled here, not in `HarnessBackend`.** Deep Agents' `execute` tool calls the default
  sandbox directly (`execute_with_offload`), past the composite. So the sandbox runs:
  - the output budget (`max_output_bytes`, 32 KiB);
  - the lost-reply check.
- **Capture offload is off** (`enable_capture_offload`), so output past the budget is cut. With it on, Deep
  Agents wraps each command in a script that saves the whole output to `large_tool_results/<call id>` in the
  workspace and returns a head and tail, so the model can read the rest.
- **Lost replies.** `ToolCallScope` makes the tool call's id visible to the sandbox. The result of a
  command is recorded under `/workspace/.harness/runs/<call id>.json` before the reply goes back. A file tool
  can run more than one command in a call (`delete` checks, then removes), so each different command after the
  first has its own record, `<call id>.<n>.json`.
  - Run again for the same call, as a retry or a resumed graph does, the commands are not run a second time:
    each gets its recorded result.
  - A command that started but recorded no result isn't run again either; the model is told to check its
    effects (exit code 125).
- **Commands over gRPC, without protobuf.** `sandboxd` runs commands only through its gRPC `ProcessService`, and
  `k8s-agent-sandbox`'s stubs for it need the protobuf 7 runtime, which the platform image can't have: NeMo Retriever's
  `nvidia-riva-client` pins protobuf 6. So `run_in` sends `Execute` itself over the client's own channel, with the
  three messages encoded in `backend/sandbox.py` (`execute_request`, `execute_response`); the `sandbox` extra is the
  client without its `grpc` extra, plus `grpcio`. A command past its timeout exits 124.

### A team's sandbox (served agents)

A served agent with `harness.sandbox` (`agents.capabilities.Sandbox`) works on a `TeamSandbox` (`backend/claims.py`):
the sandbox its team shares, as the default under its memory mounts, so its own files, Deep Agents' offloads
(`artifacts_root="/workspace"`) and `execute` are all in it, and it still gets the shipped skills at `/skills/`.

- **Claimed when first used**, by the tenant of the run calling (`namespaces.caller`) and the team
  (`metadata.memory_team`, else the agent): `claim_team_sandbox` names the claim after the tenant, the team and the
  window of `HARNESS_SANDBOX_TEAM_SECONDS` (six hours) the run started in, adopting it if it exists, and labels it
  `harness.quantlay/team`.
- **Pinned per run:** the first call of a thread pins it to its window's sandbox, so a run that crosses into the next
  window keeps its files. The claim's shutdown time is the end of the window after its own; a run that starts after
  that gets a new, empty sandbox.
- **Repositories:** `fetch_repository` (`tools/repositories.py`, [AGENT_TOOLS.md](AGENT_TOOLS.md#the-team-sandbox))
  fetches a repository's archive in the server and unpacks it at `/workspace/repos/<owner>/<repo>/`, so the whole
  team reads one copy.
- **Claims and cleanup.**
  - Each claim is named after its tenant, team and window (`hx-` and a hash), so a retried claim attaches to the
    same sandbox.
  - Its `shutdown_after_seconds` has the controller delete it at that time even if the harness is down.

### Taking files out of the store

`python -m agent_harness.backend.export <tenant> <kind> <name> [--prefix P] [--out DIR]` writes one namespace's files,
a knowledge base (`knowledge general`) or a library (`library marketing`), as a tar.gz on stdout, or into a directory.
It reads `APS_DATABASE` and only reads. The general team's skill evaluations come out this way:

```bash
kubectl -n agent-harness exec deploy/agent-server -- python -m agent_harness.backend.export \
    estate-internal knowledge general --prefix /skill-evals/ > skill-evals.tar.gz
```

## Not here yet

- the `/shared/` mount over NATS.
