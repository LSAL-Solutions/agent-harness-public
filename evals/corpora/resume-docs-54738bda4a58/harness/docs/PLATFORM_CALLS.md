# Platform calls

A platform calls the agent server with its own key (agent-protocol's `APS_PLATFORM_KEYS`). The key says which
platform is calling, and one word in the run's input says which kind of call it is. From those two, every agent adds
the platform's text to its system message and, when the call has one, grades the answer against the call's rubric.
The platform sends neither the overlay nor the rubric.

```
POST /threads/{thread_id}/runs
Authorization: Bearer <the platform's key>
{"assistant_id": "general-omni",
 "input": {"messages": [{"role": "user", "content": "..."}], "call": "guide"}}
```

## What a platform ships

`src/agent_harness/platforms/<platform_id>/`, one directory per platform, named by the `platform_id` its key maps to:

| File | Added |
|---|---|
| `AGENTS.md` | to every call the platform makes, at the end of the system message |
| `<call>.md` | to a run whose input says `"call": "<call>"` |
| `<call>.rubric.md` | that call's rubric: it becomes the run's `rubric`, and the answer is graded against it |
| `<call>.typed.json` | that call's typed contract (a `TypedResponseContract`, [TYPED.md](TYPED.md)): each model call of the run is read from the model's typed head first |
| `<call>.model.json` | that call's model settings: `{"thinking": false}` runs each model call of the run with the model's thinking off (below) |

A call is any `<call>.md`, `<call>.rubric.md`, `<call>.typed.json` or `<call>.model.json`; a call the platform doesn't ship is refused, naming the ones it does.
A platform with no directory adds nothing.

| Platform | Calls |
|---|---|
| `axis-learning` | `guide`: a study guide written from photos of schoolwork, from the instructions Axis's request carries, then checked with the `al-guide-create` skill's `check_guide` tool (Axis's own guide checks; the skill's guide format, maps, schema and examples are lookups, not reading first); graded against the guide rubric, which holds only what a grader can judge; `check`: one written answer read as three typed slots (completeness, understanding, own words), with Axis's own cues; `copy`: photos of schoolwork copied out as text, with the model's thinking off |
| `github` | `triage`: a backlog pull request triaged before it is reviewed (merge, update or close, with the evidence), which the `agent-triage` label's runs make. Its overlay goes on every run GitHub's webhook events start (the subscriptions act for `platform:github`): read through the GitHub tools, resolve in the sandbox, and where the flux and `gh-fix-ci` skills are |

## How it reaches the agent

- **Which platform.** The one the run acts for: `server_info.user.acting_for` is `platform:<id>`, or `<id>/<visitor>`
  for a visitor. A team's members act for the same, so a member's run carries its leader's overlay. A caller can't
  name another platform, and a person's run (an email) names none.
- **The rubric.** Before the agent starts, the call's rubric becomes the run's `rubric`, unless the run brought its
  own. `call` stays on the thread: a follow-up keeps its overlay and rubric until a run names another call.
- **The prompt.** Each model call's system message ends with `<platform>`: the platform's text, the call's, and the
  rubric. None of it changes during a run, so vLLM's prefix cache holds.

## A call's model settings

Every agent runs its model as the model's card says, thinking included (Omni: thinking on, a reasoning budget of
16,384 and 1,024 of grace). A call can say its work has nothing to reason about: `<call>.model.json` is
`{"thinking": false}`, and each model call of the run is sent with the chat template's thinking switched off
(`chat_template_kwargs` replaced by `{"enable_thinking": false}`, so the card's reasoning budget goes with it, and no
`thinking_token_budget`). Nothing else of the card changes: its sampling is still the card's. `"thinking": true` is the
model's own mode, and any other key or value is refused when the call loads. The platform can't switch thinking per
run: the call decides, and a run that names no call keeps the card's mode. It is `middleware.platforms.PlatformCalls`,
as the model call's per-request settings, which win over the card's `model_kwargs`.

Axis's `copy` call: copying six real photos out with thinking on took 378 s (the first word of the copy came at 333 s,
after about 38,000 characters of thought), and a second run had no answer at 400 s; with it off the same copy took 28 s
(Omni, 2026-10-13). Axis waits for the copy while a photo uploads, so the copy does not think; the `guide` call does.

## A call's skill

A call's text can point the agent at a skill that only that call uses. Every agent can read a skill under `/skills/`;
one that loads the skill's library lists it too. A skill can bring a tool (`metadata.include_tools` in its `SKILL.md`):
an agent that loads the library is shown the tool once it reads the skill, and not before
([`tools/skill_tools.py`](../src/agent_harness/tools/skill_tools.py)). The tool runs in the agent server's own process,
as a plain function: no shell, no files and no sandbox.

Axis's `guide` call writes the guide from the instructions its request carries (the layout, the part table and the
recipe for each kind of page; the call's own text is short and tells the agent not to read documents first), then reads
`/skills/axis-learning/al-guide-create/SKILL.md`, which brings `check_guide`: Axis's own guide checks. The agent calls it
on the guide it has written, fixes what it lists, and answers with the guide. Axis runs the same checks on the guide it
gets back, so this only lets the agent fix it first. The skill's guide format, maps, schema and examples are for looking
something up. Its rubric holds only what a grader can judge (the pages are the only source, no answer is visible, photos
only where needed, the writing fits the grade): the shape is Axis's checks', and a rubric the grader never finds
satisfied costs a full rewrite and grade per round (measured in lab 2026-10-14: three rounds, 22-38 minutes). `axis-omni` loads the library;
`axis-lightning` doesn't, since it reads typed answers and writes no guide. The answer is the guide: Axis saves it
through its own guide contract once the rubric passes (the run ends only then).

## A typed call

A call with a contract is read from the model's typed head (`typed.TypedResponseMiddleware`), in place of the agent's
own contract: one logprob request per slot, side by side. A typed call is a reading, and nothing is ever decoded. When
every cell is COMMITTED, the contract's template is the reply (Axis's `check`: `{"completeness": …, "understanding": …,
"own_words": …}` as JSON). Otherwise the reply has no text: the caller weighs the cells, the unsure ones included. A
head that can't be read (a busy server) says why in the readout's `error`, also with nothing decoded, and the caller
decides what to do next (Axis asks in plain chat). Either way the reply's `response_metadata["typed_readout"]` holds the
contract, the server's receipt and every cell: `state` (COMMITTED or UNSTABLE), `value`, `margin`, `declared_mass`,
`residual_mass` and `distribution`. The caller reads it from the run's last AI message.

## A platform's own team and data: Axis Learning

Axis calls its own agents, the `axis-learning` profile group: `axis-omni` (Omni: copying photos, writing guides, the
study helper) and `axis-lightning` (Lightning: the `check` call). The group is deployed only to Axis's tenant, and the
installer keeps it there: like the family's and the résumé's, Axis's households never share a tenant with business
groups.

Axis names the household on every call (`X-Visitor-Id: <household>`), so each run acts for
`axis-learning/<household>`, and the `axis` memory scope mounts that household's guides at `/axis/`
(`/axis/README.md`, one line each, and `/axis/guides/<id>.json`, a guide as the app has it, a draft included), read
through Axis's own server. Axis seals a household's data with its own keys, and the harness never holds them: the
mount (`backend.axis.AxisBackend`) asks Axis's internal read API (`HARNESS_AXIS_URL`, with the harness's key,
`HARNESS_AXIS_KEY`) for the run's household, and Axis unseals it. Read-only; a run that acts for anyone else (a person,
another platform, Axis without a household) reads nothing and is told why. Without a URL and a key, nothing is mounted.

A photo of a page is never read back: Axis sends it in the run's own message, the moment it is uploaded, as Deep
Agents' standard image block (`{"type": "image", "base64", "mime_type"}`, docs.langchain.com/oss/python/deepagents/
multimodal). vLLM takes neither that block (HTTP 400, "Unsupported chat content part type") nor any image in a tool
turn, so `middleware.images.ChatImages`, innermost for every agent, turns a run's images into what the chat template
takes (`image_url` in user turns; a tool's images moved into a user turn after it), as many as the model takes a
prompt (Omni's card: 2), the latest first. Measured on Omni 2026-10-12: without it, a run with a photo fails; with it,
Omni reads the page.

## The grader

Every agent has a grader (`agents.capabilities.Platforms`), so any run that brings a rubric is graded: a platform
call's, one the run sends itself (`"rubric": "..."` in its input), or a workflow's. A run without a rubric isn't
graded. The grader is Deep Agents' `RubricMiddleware`: when a criterion fails, its feedback goes back to the agent,
which works again, up to its `max_iterations`.

Its model is the record's (`middleware.rubric.model`), else the deployment's `HARNESS_GRADER` (a fleet card: Super),
else the agent's own. Where the record names a rubric (`Options`) or the agent runs workflows (`Workflows`), that
capability's grader is the agent's one grader, on the same model.

Middleware: `middleware/platforms.py` (`PlatformCalls`). Tests: `tests/test_platform_calls.py`.
