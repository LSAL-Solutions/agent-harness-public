# The Work board

The estate console's Work board, the projects, epics and issues people and agents work, is kept in the
harness's Postgres: tables and rules in a `work` schema (`src/agent_harness/backend/board.sql`). Two ways in,
one set of rules:

- **Agents** see it as files under `/board/` (`BoardBackend`) and change it by editing them. The harness talks
  to the database directly.
- **The console** reaches the same functions through [NpgsqlRest](https://github.com/NpgsqlRest/NpgsqlRest),
  which serves annotated Postgres functions as HTTP endpoints. One of them waits for a change, so the console
  shows an agent's change as soon as it lands.

A card assigned to an agent wakes that agent over A2A, and its answer comes back to the card
(`board-dispatch`, below).

```text
 agents (Deep Agents)                       estate console (Flutter)
   │ read_file / edit_file / write_file        │ GET /api/work · POST /api/work/intents · GET /api/work/changes
   ▼                                           ▼
 BoardBackend ── Board (psycopg) ──►  Postgres: work schema  ◄── NpgsqlRest
                                      work.apply_all · work.board · work.changes
```

The board is the console's `QuantlayWorkV1` contract (estate-dashboard `lib/console/model/work.dart`), and its
rules are the ops service's (quantlay-agent `ops/work.py`): the same thirteen intents, fields, replies and
refusal codes, and two of the harness's own (`run_issue` and `set_agents`, below). The ops service is being replaced by the harness's Agent Protocol server. Its board moves here
once, with `load` (below).

## The database

| Table | Holds |
|---|---|
| `work.meta` | one row: the teams, people, agents, the next issue number, the version |
| `work.projects` | one row per project (`key`, its position, the project as JSON) |
| `work.epics` | one row per epic |
| `work.issues` | one row per issue: description, links, thread, assignee, reviewer, run, ask |
| `work.log` | one row per change: the version, who, when, the intents and the replies |

| Function | What |
|---|---|
| `work.apply_all(intents jsonb, actor text)` | applies intents in order, all or none: `{replies, changed, version}` |
| `work.board()` | the board as the console reads it: issues with their ages, and the version |
| `work.intents(intent jsonb, headers json)` | the console's change, by the person in `X-Work-Actor`: `{board, reply, changed}` |
| `work.changes(since bigint, wait int)` | waits up to `wait` seconds (at most 55) for a version past `since`; then `{version, changed: true, board, changes}` |
| `work.load(board jsonb, actor text)` | replaces the stored board with a `QuantlayWorkV1` board |

Two intents are the harness's own: `work.apply_all` takes them, and `work.intents()` refuses them
(`WORK_UNKNOWN_INTENT`), so no one sets them from the console.

| Intent | What |
|---|---|
| `run_issue` | `{id, run?, ask?, note?, who?}`: the run an agent works the issue in (`run`, an object; anything else clears it), the question it waits on (`ask`, which clears the last `answer`; anything else clears it), and `note` in the thread as `who` (else `board`) |
| `set_agents` | `{agents}`: the board's agents, a list of names |

A change locks the `work.meta` row, so changes are applied one at a time whoever makes them, agents and the
console alike. A change that alters anything bumps the version and is logged. A refusal raises SQLSTATE
`WK400`, `WK403`, `WK404` or `WK409` (the HTTP status in its digits). The words go in the message and the
code (`WORK_NOT_FOUND`, ...) in the hint. `Board` turns that into `BoardRefusal(code, detail, status)`.

The rules differ from the ops service's in four places:

- **A move names where to.** `move_issue` without `to` is refused. The ops service set the issue's status to
  null.
- **Null takes the default.** A null `kind`, `team` or `status` takes the default. The ops service stored null,
  or failed.
- **New work can name its key.** `add_issue` may name its `id`, and `add_epic` its `key`. Each is refused unless
  it is the one the board would give. A file's name then always matches the issue or epic it makes.
- **A project can bring its key.** `add_project` may bring its own `key`, two or three capitals.

Every other reply and refusal matched the ops service's word for word over 150 random sequences of 60 intents.

```sh
python -m agent_harness.backend.board setup                       # create the schema, or update its functions
python -m agent_harness.backend.board setup --api-role work_api   # also NpgsqlRest's login (WORK_API_PASSWORD)
python -m agent_harness.backend.board setup --import-from http://quantlay-ops.quantlay-ops.svc.cluster.local:8710/work
                                                                  # the ops service's board, once: only into a board never written
python -m agent_harness.backend.board load board.json             # move a board in from a file
```

They read `HARNESS_BOARD_DATABASE`, else agent-protocol's `APS_DATABASE` (the `work` schema sits beside the server's
own tables), and connect as the schema's owner.

A new board's agents (`work.meta.agents`: whom the console offers beside people) are `estate-ops`, until the
dispatcher's first pass sets them to the agents online. On a board seeded earlier, `setup` hands the names that
no longer answer (builder, reviewer, releaser, triage, steward) and their open issues to `estate-ops`, once, each
with a note in its thread.

`work.board()`, `work.intents()` and `work.changes()` run as their owner (`security definer`, with a fixed
`search_path`). Nothing in the schema is open to `PUBLIC`. The login `--api-role` makes may run those three
and nothing else: it can't read the tables, call `work.apply_all` or `work.load`, or reach the helpers.
Agents connect as the owner.

## Agents: `/board/`

An agent with the `board` memory scope (`estate-ops`) has the board at `/board/` (`Memory`, `BoardBackend` over
`Board()`, which reads the database address at each call). Changes are made as the agent, by its id. Each read
renders the board fresh, and each change is written at once. `/board/README.md` ends with the open issues assigned
to the agent, highest priority first.

| Path | What | |
|---|---|---|
| `/board/README.md` | how to work the board, the next issue number, what is on it now, what waits on an answer, and the open issues assigned to the agent | read-only |
| `/board/<P>/project.md` | a project: its epics with their counts, its inbox, its next epic key | read-only |
| `/board/<P>/<E>/epic.md` | an epic and its issues | read-only |
| `/board/<P>/<E>/<N>.md` | issue #N | edit to change |
| `/board/<P>/inbox/<N>.md` | issue #N, not yet filed under an epic | edit to change |

An issue file:

```markdown
---
id: 41
title: Retry on 429
status: todo
kind: fix
priority: P1
assignee: estate-ops
reviewer:
branch:
epic: QL-E1
project: QL
created: 2026-10-07T09:00:00.000Z by leo@example.com
---

Back off and retry, twice at most.

## Links

- https://github.com/o/r/pull/3

## Thread

- board · 2026-10-07T09:00:00.000Z: Filed under QL-E1.
```

One `edit_file` becomes one change, whatever it touches:

| The edit | The intent |
|---|---|
| `title`, `kind`, `priority`, `epic`, `reviewer`, `branch`, the description | `edit_issue` (a new `epic` files an inbox issue, and the file moves with it) |
| `status` (`in progress` is read as `doing`) | `move_issue` |
| `assignee` | `assign_issue` |
| a `- <address>` line added or removed under `## Links` | `link_issue`, `unlink_issue` |
| a `- ` line added at the end of `## Thread` | `comment_issue` |

`id`, `project`, `created`, `run`, `ask`, `answer` and `suggest` are the board's, and the thread's earlier
turns can't be changed. Writing a new file adds work:
- an issue at `/board/<P>/<E>/<N>.md` or `/board/<P>/inbox/<N>.md`, where N is the board's next number;
- an epic at `/board/<P>/<KEY>/epic.md`;
- a project at `/board/<KEY>/project.md`.

Nothing is deleted. A refusal comes back as the tool's error, in the board's words.

## Cards handed to agents: `board-dispatch`

Assigning a card to an agent hands it the work (`backend/board_dispatch.py`). agent-protocol serves the dispatcher
as a graph, the agent `board-dispatch`, and runs it when something changes, from the server's events (JetStream),
never on a clock (a pass a minute was a run, a thread and a trace a minute with nothing to do):

- **The board changed.** The board announces each committed change on the Postgres channel `work_board`
  (`work._announce`: the version, who made it and its intents), and the server publishes it as `board.changed`
  (agent-protocol `APS_DATABASE_EVENTS`). The dispatcher's own changes (as `board`) aren't announced. The server
  also publishes `board.listening` each time it (re)connects; the dispatcher doesn't subscribe to it (owner
  2026-10-12): a restart isn't a board change, so a change made while the server was down waits for the next one.
- **A run it started ended or waits.** Each message the dispatcher sends carries `run_metadata`
  `{"board": "dispatch", "card": n}`, so the run's end (`runs.<status>`, in whatever tenant it ran) says so.

```sh
APS_AGENTS='[{"agent_id": "board-dispatch", "graph": "agent_harness.backend.board_dispatch:graph",
              "description": "Wakes the agent a Work board card is assigned to, over A2A, and brings its answer back."}]'
APS_DATABASE_EVENTS='{"work_board": {"tenant": "estate-internal", "source": "board"}}'
APS_SUBSCRIPTIONS='[{"tenant_id": "estate-internal", "agent_id": "board-dispatch", "pattern": "board.>",
                     "acting_for": "platform:board-dispatch", "concurrency": 1, "coalesce": true},
                    {"tenant_id": "estate-internal", "agent_id": "board-dispatch", "pattern": "runs.>",
                     "match": {"metadata.board": "dispatch"}, "any_tenant": true,
                     "acting_for": "platform:board-dispatch", "concurrency": 1, "coalesce": true}]'
```

One pass at a time (`concurrency`), and a burst of changes leaves at most one more waiting (`coalesce`): it reads
the board when it starts, so it sees them all.

It has no model. Each run is one pass over the board:

1. **The board's agents are the agents online.** The pass reads the agent server's A2A card (`tools/agents.py`,
   [AGENT_TOOLS.md](AGENT_TOOLS.md#agents-over-a2a-harnessagents)) and sets the board's agents to the agents it lists,
   less the dispatcher, so the console offers whoever is there now. When the card can't be read, the pass changes
   nothing.
2. **A card assigned to an agent wakes it.** An open card (todo or doing) assigned to an online agent, with no run
   of that agent on it, sends the agent a message: the card, its file under `/board/`, and what to answer with.
   The message runs on the card's own A2A conversation (its `contextId`, the same for the card and the agent each
   time), so a later wake picks up where the last one stopped. The card moves to doing and shows the run:
   `run` is `{tool: "A2A", file, agent, task, context, at}`, and the console shows `file`.
3. **Each run is followed** until it ends:

| The run | The card |
|---|---|
| working | left alone |
| done | its answer goes in the thread, as the agent, and the card moves to review |
| waiting on an approval (an interrupt with `review_configs`) | its question is the card's `ask`, with approve and reject; the console's answer resumes the run with that decision for each tool call it waits on |
| waiting on a question | its question is the card's `ask`, with Continue; a person's comment after it is the answer |
| failed or refused | a note says why, the run is cleared, and the card goes back to the board's first person |
| paused in the console (`pause_run`) | the run is cancelled; resumed, the agent is woken again on the same conversation |
| lost by the server (it restarted) or cancelled elsewhere | the agent is woken again on the same conversation |
| the card handed to another agent | the first agent's run is cancelled and the new agent is woken |

A card moved off doing, or assigned to a person, drops its run (the board's rules), and the dispatcher leaves it.
A card assigned to an agent that isn't online waits until it is. One card's trouble (the server refusing, a
timeout) is reported in the run's answer and doesn't stop the pass.

The dispatcher writes as `board`, with `run_issue` and `set_agents`. Its A2A calls carry its run's token, acting for
`platform:board-dispatch`, so the runs it starts are its own. An agent that serves only other tenants is reached by
naming its tenant (`X-Tenant`), which agent-protocol honours only for runs acting for someone `APS_ANY_TENANT` lists,
so the deployment lists `platform:board-dispatch` there.

A woken agent's approvals come back to the card: an agent with change management (`harness.changes`) asks for its
change there, and the console's approve or reject answers it ([AGENT_TOOLS.md](AGENT_TOOLS.md#change-management-harnesschanges)).

## The console: NpgsqlRest

NpgsqlRest 3.21.0 reads the functions' comments at start and serves:

| Endpoint | Function |
|---|---|
| `GET /api/work` | `work.board()` |
| `POST /api/work/intents` (the body is the intent, as the console sends it today) | `work.intents()` |
| `GET /api/work/changes?since=<version>&wait=25` | `work.changes()` |

The console keeps one `changes` request open with the version it has. The answer comes as soon as anyone
changes the board, with the board and who changed what, and the console asks again. Each open request holds
one connection, polling the version every half second for up to 55 seconds.

The configuration it needs (`appsettings.json`):

```json
{
  "ConnectionStrings": {"Default": "Host=postgres.agent-harness.svc.cluster.local;Database=agent_harness;Username=work_api;Password={!WORK_API_PASSWORD}"},
  "NpgsqlRest": {"IncludeSchemas": ["work"]},
  "ErrorHandlingOptions": {"ErrorCodePolicies": [{"Name": "Default", "ErrorCodes": {
    "WK400": {"StatusCode": 400}, "WK403": {"StatusCode": 403}, "WK404": {"StatusCode": 404}, "WK409": {"StatusCode": 409}}}]}
}
```

The endpoints take no sign-in of their own (`@allow_anonymous`). A change is made by the person in the
`X-Work-Actor` header, and is refused without one. Owner's decision (2026-10-07): NpgsqlRest is reachable
only from the console's proxy, which fills that header from the Cloudflare Access sign-in and overwrites any
the client sent.

Checked against the 3.21.0 binary and Postgres 16, connected as the `work_api` login:
- the three endpoints build, and no other routine gets a route;
- a refusal answers with its status and the board's words;
- a change made directly by an agent wakes a waiting `changes` request.

quantlay-infra deploys it (`platform/agent-harness/30-work-api.yaml`): NpgsqlRest with the config above, the
schema and the `work_api` login applied by an init container from the harness image (`setup`, with
`HARNESS_BOARD_DATABASE`), and the console's proxy setting `X-Work-Actor`.

## Not here yet

- **The console.** Its work routes move from the ops service to these endpoints, and it waits on `changes`
  instead of reading the board again.
- **Retiring the ops service's board.** NpgsqlRest's init container imports it once (`--import-from`); its
  `/work` routes go when the ops service does.
