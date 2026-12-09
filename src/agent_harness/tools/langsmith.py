"""`harness.langsmith`: LangSmith for the agent server's agents, with the server's own key.

The agent server traces to LangSmith (`LANGSMITH_API_KEY`, `LANGSMITH_PROJECT`, `LANGSMITH_ENDPOINT`). These tools use
the same key in the server's process, so an agent can read its project's runs, upload a dataset it wrote, and create a
code evaluator, as LangChain's `langsmith-dataset`, `langsmith-evaluator` and `langsmith-online-eval-engineering`
skills describe, without the key ever reaching the model or a sandbox: the skills' CLI calls become these tools.

| Tool | What |
|---|---|
| `langsmith_traces` | the project's recent root runs: name, status, inputs, outputs and error (truncated), and the tools each called, in order. Read before writing an evaluator: its field paths come from real runs |
| `langsmith_upload_dataset` | a JSON array of examples (`inputs`, and `outputs` and `metadata` if any) from the agent's files, as a LangSmith dataset; a dataset by that name gets these examples in place of its own |
| `langsmith_code_evaluator` | a Python file from the agent's files that defines `perform_eval`, as a code evaluator in the workspace (updated in place when one by that name exists). Attaching it to a dataset or project is a person's step in LangSmith |
| `langsmith_run_experiment` | a dataset's examples run through the agents on this server, as a LangSmith experiment: each a run of `inputs.agent` with `inputs.messages`, as the calling run's person, scored by the agent's code evaluators in its sandbox |

An experiment is `<dataset> @ <the harness revision>` (`LANGSMITH_REVISION_ID`), so each version of the harness has
its own, and a call runs the examples it hasn't run yet: a run that stops loses only the examples in flight. The
examples' runs are real runs on this server, traced to the server's project like any other, and they use their agents'
tools and memory as any run does. The evaluators are model-written code, so they run in the team's sandbox, never
in the server.
"""

import ast
import asyncio
import json
import os
import re
import uuid
from datetime import UTC, datetime

from langchain.tools import tool
from langchain_core.runnables import RunnableConfig

TRUNCATE = 1500
API_KEY_LINE = re.compile(r"API Key: \S+")
RUN_SECONDS = 900          # an example's run, before it is cancelled
POLL_SECONDS = 5
CONCURRENCY = 4            # examples running at once
MOST_EXAMPLES = 50         # a call's most
EVALUATOR_SECONDS = 120    # one evaluator over a call's examples, in the sandbox
STOPPED = ("success", "error", "interrupted", "timeout")
EVAL_MARK = "skill_eval"   # in an example run's configurable: its own tools start no experiment
REFUSED = (403, 404, 422)  # the server won't run this example here (another tenant's agent, the policy): not again

# Runs one evaluator file over examples/*.json in the sandbox, into scores/<name>.json. LangSmith hands uploaded
# evaluators dicts and local ones objects, so a run and an example read either way.
RUNNER = '''\
import importlib.util, json, pathlib, sys


class Record(dict):
    def __getattr__(self, name):
        try:
            return self[name]
        except KeyError:
            raise AttributeError(name) from None


def record(value):
    if isinstance(value, dict):
        return Record({key: record(item) for key, item in value.items()})
    if isinstance(value, list):
        return [record(item) for item in value]
    return value


path = pathlib.Path(sys.argv[1])
out = pathlib.Path("scores") / (path.stem + ".json")
out.parent.mkdir(exist_ok=True)
try:
    spec = importlib.util.spec_from_file_location("evaluator_" + path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    perform_eval = module.perform_eval
except BaseException as error:
    out.write_text(json.dumps({"error": f"{type(error).__name__}: {error}"}))
    raise SystemExit(0)
scores = {}
for item in sorted(pathlib.Path("examples").glob("*.json")):
    pair = json.loads(item.read_text())
    try:
        scores[item.stem] = {"result": perform_eval(record(pair["run"]), record(pair["example"]))}
    except BaseException as error:
        scores[item.stem] = {"error": f"{type(error).__name__}: {error}"}
out.write_text(json.dumps({"scores": scores}, default=str))
'''


def _scrub(text, key):
    """`text` without the key, whole or in the client's error messages."""
    text = API_KEY_LINE.sub("API Key: [hidden]", str(text))
    return text.replace(key, "[hidden]") if key else text


def _short(value):
    text = value if isinstance(value, str) else json.dumps(value, default=str)
    return text if len(text) <= TRUNCATE else text[:TRUNCATE] + f"… ({len(text)} characters)"


def _read(backend, path):
    found = backend.download_files([path])[0]
    if found.error or found.content is None:
        raise ValueError(f"{path} can't be read: {found.error or 'no such file'}")
    return found.content.decode()


EXAMPLE_SHAPE = '[{"inputs": {...}, "outputs": {...}, "metadata": {...}}, ...]'
EVALUATOR_CONTRACT = ('define one top-level `def perform_eval(run, example):` (or `perform_eval(run)` for traces) on '
                      'the standard library, reading run and example as dicts or objects, returning {"score": <0 to '
                      '1>, "comment": "<why>"}; start from /workflows/skill-corpus/evaluators/skill_used.py')


def _json_fix(text, error):
    """Where `text` stops being JSON, and what to change there."""
    lines = text.splitlines()
    at = getattr(error, "lineno", 0)
    if not 0 < at <= len(lines):
        return ""
    line = lines[at - 1].strip()
    after = next((later.strip() for later in lines[at:] if later.strip()), "")
    hint = ""
    if line.startswith("]") and after.startswith('"'):
        hint = " An object is closed with ] where } belongs: the line before a key closes an object, with } or },."
    elif line.startswith("}") and after.startswith("{"):
        hint = " A comma is missing between two objects: }, not }."
    return f" Line {at} reads `{line[:160]}`.{hint}"


def _examples(text, path):
    try:
        data = json.loads(text)
    except ValueError as error:
        raise ValueError(f"{path} isn't JSON: {error}.{_json_fix(text, error)} A skill corpus's dataset is written "
                         "with skill_eval_examples, never by hand: write each skill's examples with it, then upload "
                         "again") from None
    if not isinstance(data, list) or not data:
        raise ValueError(f"{path} isn't a JSON array of examples: it should read {EXAMPLE_SHAPE}")
    examples = []
    for n, item in enumerate(data):
        if not isinstance(item, dict) or not isinstance(item.get("inputs"), dict):
            raise ValueError(f"{path}: example {n} has no inputs object: each example reads "
                             '{"inputs": {...}, "outputs": {...}, "metadata": {...}}')
        examples.append({key: item[key] for key in ("inputs", "outputs", "metadata") if isinstance(item.get(key), dict)})
    return examples


def _text(content):
    """A message's text: its content, or the text of its content blocks."""
    if isinstance(content, str):
        return content
    return "".join(b.get("text", "") for b in content or () if isinstance(b, dict) and b.get("type") == "text")


def run_outputs(messages):
    """What a run of an example returns, for the evaluators (the skill-corpus workflow's contract), from its thread's
    messages: the last AI message's text, each tool call's name in order, each `SKILL.md` it read with `read_file`,
    and each tool message with status error."""
    answer, calls, read, errors = "", [], [], []
    for message in messages:
        if not isinstance(message, dict):
            continue
        if message.get("type") == "ai":
            answer = _text(message.get("content"))
            for call in message.get("tool_calls") or ():
                calls.append(call.get("name"))
                path = (call.get("args") or {}).get("file_path") or ""
                if call.get("name") == "read_file" and path.endswith("SKILL.md"):
                    read.append(path)
        elif message.get("type") == "tool" and message.get("status") == "error":
            errors.append(f"{message.get('name')}: {_text(message.get('content'))[:300]}")
    return {"answer": answer, "tool_calls": calls, "skills_read": read, "errors": errors}


async def run_example(agents, inputs, *, dataset, seconds=None, poll=None):
    """Run an example on this server, as the calling run's person, and wait for it: `(outputs, error, ids)`. Raises
    when the run can't start (an agent this tenant doesn't have, a refusal): no run, nothing to record."""
    seconds, poll = seconds or RUN_SECONDS, poll or POLL_SECONDS
    thread_id = (await agents.threads.create(metadata={EVAL_MARK: dataset}))["thread_id"]
    run = await agents.runs.create(thread_id, inputs["agent"], input={"messages": inputs["messages"]},
                                   metadata={EVAL_MARK: dataset}, config={"configurable": {EVAL_MARK: dataset}})
    loop = asyncio.get_running_loop()
    deadline, status, error = loop.time() + seconds, run.get("status"), None
    while status not in STOPPED:
        if loop.time() > deadline:
            await agents.runs.cancel(thread_id, run["run_id"])
            status, error = "timeout", f"no answer in {seconds / 60:g} minutes, so it was cancelled"
            break
        await asyncio.sleep(poll)
        found = await agents.runs.get(thread_id, run["run_id"])
        status, error = found["status"], found.get("error")
    values = (await agents.threads.get(thread_id)).get("values")
    outputs = run_outputs((values.get("messages") if isinstance(values, dict) else None) or [])
    if status == "interrupted" and error is None:
        error = "paused for a person (an approval or a question), and nobody answered"
    elif status == "error":
        error = f"the run failed: {error or 'no error given'}"
    return outputs, error, {"thread_id": thread_id, "run_id": run["run_id"], "status": status}


def feedback_of(result):
    """An evaluator's result as LangSmith feedback: `score` (a number), `value`, `comment`."""
    if isinstance(result, bool | int | float):
        return {"score": float(result)}
    if not isinstance(result, dict):
        return {"value": str(result)[:500]}
    found = {k: result[k] for k in ("score", "value", "comment") if result.get(k) is not None}
    if "score" in found and not isinstance(found["score"], bool | int | float):
        found["value"] = str(found.pop("score"))
    elif "score" in found:
        found["score"] = float(found["score"])
    if "comment" in found:
        found["comment"] = str(found["comment"])[:2000]
    return found or {"value": json.dumps(result, default=str)[:500]}


def _skill(example):
    return (example.metadata or {}).get("skill"), (example.outputs or {}).get("skill")


def wrong_agents(examples, registry):
    """The skill-corpus examples (`metadata.library`) whose `inputs.agent` doesn't load their library, by the agent
    records in `registry` (`tools.skill_evals.loads`): `[(n, agent, library, [the agents that do])]`."""
    from agent_harness.tools.skill_evals import loads
    records = registry.agents()
    wrong = []
    for n, example in enumerate(examples):
        library = (example.get("metadata") or {}).get("library")
        agent = example["inputs"].get("agent")
        if not library or not agent:
            continue
        mine = next((a for a in records if a.agent_id == agent), None)
        if mine is None or not loads(mine, library):
            wrong.append((n, agent, library, sorted(a.agent_id for a in records if loads(a, library))))
    return wrong


def langsmith_tools(backend, env=None, *, client=None, server=None, agents=None, root=None, registry=None):
    """The four tools, over the agent's `backend` (where the files they read are, and its sandbox). `env`: where the
    key and project are (the process's environment by default); `client`: a `langsmith.Client`, or a stand-in, for
    tests. `server`: this agent server, as a team reaches its members (`{"url", "headers"}`, the headers read in the
    calling run: its token); `agents`: a LangGraph SDK client, or a stand-in, in its place. `root`: the sandbox's
    directory (the sandbox's own `root`, else `/workspace`). `registry`: the agent records; with them, an upload
    refuses a skill-corpus example whose agent doesn't load its library."""
    env = os.environ if env is None else env
    key = env.get("LANGSMITH_API_KEY", "")
    project = env.get("LANGSMITH_PROJECT") or "default"
    revision = env.get("LANGSMITH_REVISION_ID") or ""
    root = (root or getattr(getattr(backend, "default", None), "root", None) or "/workspace").rstrip("/")
    made = {}
    recorded, refused = {}, {}   # each experiment's examples run here (before LangSmith lists them), and refused here

    def connected():
        if client is not None:
            return client
        if not key:
            raise LookupError("LangSmith isn't configured on this server (no LANGSMITH_API_KEY)")
        if "client" not in made:
            from langsmith import Client
            made["client"] = Client(api_key=key, api_url=env.get("LANGSMITH_ENDPOINT") or None,
                                    workspace_id=env.get("LANGSMITH_WORKSPACE_ID") or None)
        return made["client"]

    def traces(limit, filter):
        ls = connected()
        out = []
        for run in ls.list_runs(project_name=project, is_root=True, limit=limit, filter=filter or None):
            called = sorted(ls.list_runs(project_name=project, trace_id=run.trace_id, run_type="tool"),
                            key=lambda r: str(r.start_time))
            out.append({"id": str(run.id), "name": run.name, "status": run.status, "start_time": str(run.start_time),
                        "inputs": _short(run.inputs), "outputs": _short(run.outputs),
                        "error": _short(run.error) if run.error else None, "tools": [r.name for r in called]})
        return out

    @tool
    async def langsmith_traces(limit: int = 5, filter: str = "") -> str:
        """Recent root runs in this server's LangSmith tracing project: each run's name, status, inputs, outputs and
        error (truncated), and the tools it called, in order. Read them before you write an evaluator, so its field
        paths come from real runs.

        Args:
            limit: how many runs, 1 to 10.
            filter: a LangSmith filter, such as 'eq(name, "marketing-team")' or 'eq(status, "error")'.
        """
        try:
            found = await asyncio.to_thread(traces, max(1, min(int(limit), 10)), filter)
        except Exception as error:   # the API, the key or the filter: say what, never the key
            return f"LangSmith traces weren't read: {_scrub(error, key)}"
        return json.dumps({"project": project, "runs": found}, indent=1)

    def upload(path, name, description):
        examples = _examples(_read(backend, path), path)
        wrong = wrong_agents(examples, registry) if registry is not None else []
        if wrong:
            raise ValueError("examples run on agents that don't load their library: "
                             + "; ".join(f"example {n}: {agent} doesn't load {library}"
                                         + (f" ({', '.join(do)} do)" if do else " (no agent does: agent null)")
                                         for n, agent, library, do in wrong[:10])
                             + ". Write those skills' examples again with skill_eval_examples, leaving agent out or "
                               "naming one that loads the library, then upload again")
        ls = connected()
        if ls.has_dataset(dataset_name=name):
            dataset = ls.read_dataset(dataset_name=name)
            old = [example.id for example in ls.list_examples(dataset_id=dataset.id)]
            if old:
                ls.delete_examples(old)
        else:
            dataset = ls.create_dataset(name, description=description or None)
        ls.create_examples(dataset_id=dataset.id, examples=examples)
        return dataset, len(examples)

    @tool
    async def langsmith_upload_dataset(file_path: str, name: str, description: str = "") -> str:
        """Upload a dataset file you wrote to LangSmith: a JSON array of examples, each with `inputs`, and `outputs`
        and `metadata` when it has them. A dataset by that name gets these examples in place of its own.

        Args:
            file_path: the file, such as /knowledge/skill-evals/marketing/dataset.json.
            name: the dataset's name in LangSmith, such as "Skills: marketing".
            description: what the dataset tests.
        """
        try:
            dataset, count = await asyncio.to_thread(upload, file_path, name, description)
        except Exception as error:
            return f"Not uploaded: {_scrub(error, key)}"
        where = getattr(dataset, "url", None)
        return f"Uploaded {count} examples to the LangSmith dataset {name!r}" + (f": {where}" if where else ".")

    @tool
    async def langsmith_code_evaluator(name: str, file_path: str) -> str:
        """Create a code evaluator in the LangSmith workspace from a Python file you wrote, or update the one by that
        name. The file defines perform_eval(run, example) for a dataset, or perform_eval(run) for traces, and returns
        one feedback value, such as {"score": 1, "comment": "..."}. It runs in LangSmith with no network, on the
        standard library. Attaching it to a dataset or project is done in LangSmith by a person.

        Args:
            name: the evaluator's name, which becomes its feedback column, such as "skill_used".
            file_path: the file, such as /knowledge/skill-evals/marketing/evaluators/skill_used.py.
        """
        try:
            code = await asyncio.to_thread(_read, backend, file_path)
            tree = ast.parse(code)
            found = next((n for n in tree.body if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef)
                          and n.name == "perform_eval"), None)
            if found is None:
                named = [n.name for n in tree.body if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef)]
                return (f"Not created: {file_path} defines no top-level perform_eval"
                        + (f" (it defines {', '.join(named)}: rename the one that scores to perform_eval)" if named
                           else "") + f". Fix: {EVALUATOR_CONTRACT}.")
            arity = len(found.args.posonlyargs) + len(found.args.args)
            if arity not in (1, 2):
                return (f"Not created: {file_path}'s perform_eval takes {arity} arguments; it takes (run, example) "
                        f"for a dataset, or (run) for traces. Fix: {EVALUATOR_CONTRACT}.")
            ls = connected()
            body = {"code": code, "language": "python"}
            same = [e async for e in ls.evaluators.list(name_contains=name, type="code") if e.name == name]
            if same:
                await ls.evaluators.update(same[0].id, code_evaluator=body)
                return f"Updated the code evaluator {name!r} ({same[0].id}). Attach it to a dataset in LangSmith."
            created = await ls.evaluators.create(name=name, type="code", code_evaluator=body)
            return (f"Created the code evaluator {name!r} ({created.evaluator.id}). Attach it to a dataset in "
                    "LangSmith.")
        except SyntaxError as error:
            return (f"Not created: {file_path} isn't valid Python: {error.msg} at line {error.lineno} "
                    f"(`{(error.text or '').strip()[:160]}`). Fix that line and call again.")
        except Exception as error:
            return f"Not created: {_scrub(error, key)}"

    def experiment_for(name):
        """The dataset's examples, this revision's experiment on it (made when there is none), and the experiment's
        runs."""
        ls = connected()
        dataset = ls.read_dataset(dataset_name=name)
        examples = list(ls.list_examples(dataset_id=dataset.id))
        called = f"{name} @ {revision[:12] or 'unversioned'}"
        if ls.has_project(called):
            experiment = ls.read_project(project_name=called)
            return examples, experiment, list(ls.list_runs(project_id=experiment.id, is_root=True))
        experiment = ls.create_project(called, reference_dataset_id=dataset.id,
                                       description=f"{name}, run through this harness's agents",
                                       metadata={"revision_id": revision or None, "runner": "harness.langsmith"})
        return examples, experiment, []

    def record(experiment, example, outputs, error, ids, started, ended):
        """The example's run, as a run of the experiment: what it returned, its error, and where it ran."""
        run_id = uuid.uuid4()
        connected().create_run((example.inputs or {}).get("agent") or "example", example.inputs, "chain",
                               project_name=experiment.name, revision_id=revision or None, id=run_id,
                               reference_example_id=example.id, outputs=outputs, error=error, start_time=started,
                               end_time=ended, extra={"metadata": {"agent_thread_id": ids["thread_id"],
                                                                   "agent_run_id": ids["run_id"],
                                                                   "status": ids["status"]}})
        return run_id

    async def score(directory, pairs):
        """Each code evaluator in `directory` over `pairs` (`{name: {"run", "example"}}`), in the sandbox:
        `({name: {evaluator: feedback, or {"error"}}}, problems)`."""
        found = await backend.aglob("*.py", path=directory)
        if found.error:
            return {}, [f"{directory}: {found.error}"]
        evaluators, problems = {}, []
        for reply in await backend.adownload_files(sorted(m["path"] for m in found.matches or ())):
            if reply.error or reply.content is None:
                problems.append(f"{reply.path}: {reply.error or 'no content'}")
                continue
            code = reply.content.decode(errors="replace")
            try:
                defined = any(isinstance(n, ast.FunctionDef) and n.name == "perform_eval" for n in ast.parse(code).body)
            except SyntaxError as error:
                problems.append(f"{reply.path} isn't valid Python: {error.msg} at line {error.lineno}; fix that line "
                                "and call again with rescore=True")
                continue
            if defined:
                evaluators[reply.path.rsplit("/", 1)[-1].removesuffix(".py")] = code
        if not evaluators:
            return {}, [*problems, (f"{directory} has no code evaluator (a .py file defining perform_eval): "
                                    f"skill_eval_examples writes the stock ones there; {EVALUATOR_CONTRACT}")]
        where = f"{root}/.skill-evals/{uuid.uuid4().hex[:12]}"
        files = [(f"{where}/runner.py", RUNNER.encode()),
                 *((f"{where}/evaluators/{name}.py", code.encode()) for name, code in evaluators.items()),
                 *((f"{where}/examples/{n}.json", json.dumps(pair, default=str).encode()) for n, pair in pairs.items())]
        refused = [reply for reply in await backend.aupload_files(files) if reply.error]
        if refused:
            return {}, [*problems, f"the sandbox didn't take {refused[0].path}: {refused[0].error}"]
        await backend.aexecute(f'cd {where} && for e in evaluators/*.py; do timeout {EVALUATOR_SECONDS} python3 '
                               f'runner.py "$e" >/dev/null 2>&1; done',
                               timeout=EVALUATOR_SECONDS * len(evaluators) + 60)
        scores = {}
        replies = await backend.adownload_files([f"{where}/scores/{name}.json" for name in evaluators])
        for name, reply in zip(evaluators, replies, strict=True):
            if reply.error or reply.content is None:
                problems.append(f"{name}: no scores (it ran over {EVALUATOR_SECONDS} s, or didn't run)")
                continue
            found = json.loads(reply.content)
            if "error" in found:
                problems.append(f"{name} didn't load: {found['error']}. Fix: {EVALUATOR_CONTRACT}; then call again "
                                "with rescore=True")
                continue
            for n, result in found["scores"].items():
                scores.setdefault(n, {})[name] = (feedback_of(result["result"]) if "result" in result
                                                  else {"error": result["error"]})
        return scores, problems

    async def run_all(dataset, experiment, chosen):
        """Run `chosen` on this server, a few at once, and record each in the experiment: `(ran, failed)`, `ran` the
        `(example, (run id, outputs, error, ids))` recorded, `failed` the `(example, why)` that didn't run and may
        another time. One the server refuses is kept in `refused` instead."""
        if agents is not None:
            client = agents
        else:
            from langgraph_sdk import get_client
            client = get_client(url=server["url"], headers=dict(server["headers"]), api_key=None)
        gate = asyncio.Semaphore(CONCURRENCY)

        async def one(example):
            async with gate:
                started = datetime.now(UTC)
                try:
                    outputs, error, ids = await run_example(client, example.inputs, dataset=dataset)
                except Exception as failed:   # it didn't start, or was lost
                    why = _scrub(failed, key)
                    if getattr(getattr(failed, "response", None), "status_code", None) in REFUSED:
                        refused.setdefault(experiment.name, {})[str(example.id)] = why
                        return example, None, None
                    return example, None, why   # the next call runs it again
                ended = datetime.now(UTC)
            try:
                run_id = await asyncio.to_thread(record, experiment, example, outputs, error, ids, started, ended)
            except Exception as failed:
                return example, None, f"it ran, and LangSmith didn't take its run: {_scrub(failed, key)}"
            recorded.setdefault(experiment.name, set()).add(str(example.id))
            return example, (run_id, outputs, error, ids), None

        try:
            finished = await asyncio.gather(*(one(e) for e in chosen))
        finally:
            if agents is None:
                await client.aclose()
        return ([(example, done_run) for example, done_run, _ in finished if done_run],
                [(example, why) for example, done_run, why in finished if why])

    def give_feedback(run_id, name, feedback):
        if "error" in feedback:
            connected().create_feedback(run_id, name, comment=f"the evaluator failed: {feedback['error']}"[:2000])
        else:
            connected().create_feedback(run_id, name, **feedback)

    @tool
    async def langsmith_run_experiment(dataset: str, evaluators: str = "", skills: str = "", limit: int = 20,
                                       rescore: bool = False, config: RunnableConfig = None) -> str:
        """Run a dataset you uploaded through the agents on this server, as a LangSmith experiment, and score it with
        your code evaluators. Each example runs as a real run of inputs.agent on inputs.messages, acting for this
        run's person, traced like any run; its outputs are {answer, tool_calls, skills_read, errors}. The experiment
        is "<dataset> @ <the harness revision>", and a call runs the examples it hasn't run yet, up to `limit`: call
        it again until `left` is 0. Examples whose agent is null wait for one, and those the server refuses (another
        tenant's agent) come back as cannot_run: neither counts as left. not_run ones were lost on the way, and the
        next call tries them again. Each code evaluator in
        `evaluators` (a .py file defining perform_eval(run, example)) scores the examples in the team sandbox, as
        feedback named after its file. It waits for the runs, some minutes for 20 examples, so start the
        researchers' tasks before you call it.

        Args:
            dataset: the dataset's name, such as "Skills: marketing".
            evaluators: the directory of code evaluators, such as /knowledge/skill-evals/marketing/evaluators/.
            skills: only these skills' examples, comma-separated (metadata.skill, or outputs.skill as library/skill).
            limit: the most examples this call runs, 1 to 50.
            rescore: run nothing, and score the experiment's runs again with `evaluators` (after you fixed one).
        """
        if ((config or {}).get("configurable") or {}).get(EVAL_MARK):
            return "Not run: this run is an example's run, and an example's run starts no experiment."
        if agents is None and not server and not rescore:
            return "Not run: this agent has no agent server to run examples on."
        try:
            examples, experiment, kept = await asyncio.to_thread(experiment_for, dataset)
        except Exception as error:
            return f"Not run: {_scrub(error, key)}"
        wanted = {s.strip() for s in skills.split(",") if s.strip()}
        chosen_skill = [e for e in examples if not wanted or wanted & set(_skill(e))]
        done = {str(run.reference_example_id) for run in kept} | recorded.get(experiment.name, set())

        def runnable():
            skip = done | set(refused.get(experiment.name, {}))
            return [e for e in chosen_skill if str(e.id) not in skip
                    and (e.inputs or {}).get("agent") and (e.inputs or {}).get("messages")]

        before = len(done)
        if rescore:
            by_id = {str(e.id): e for e in chosen_skill}
            ran = [(by_id[str(r.reference_example_id)],
                    (r.id, {"answer": "", "tool_calls": [], "skills_read": [], "errors": [], **(r.outputs or {})},
                     r.error, {"status": ((r.extra or {}).get("metadata") or {}).get("status")}))
                   for r in kept if str(r.reference_example_id) in by_id]
            failed = []
        else:
            ran, failed = await run_all(dataset, experiment, runnable()[:max(1, min(int(limit), MOST_EXAMPLES))])
            done |= {str(e.id) for e, _ in ran}
        pairs = {f"{n:03d}": {"run": {"inputs": e.inputs, "error": error,
                                      "outputs": {**outputs, "answer": str(outputs["answer"])[:50000],
                                                  "errors": list(outputs["errors"])[:50]}},
                              "example": {"inputs": e.inputs, "outputs": e.outputs, "metadata": e.metadata}}
                 for n, (e, (_, outputs, error, _)) in enumerate(ran)}
        scores, problems = {}, []
        if evaluators and pairs:
            try:
                scores, problems = await score(evaluators, pairs)
            except Exception as error:
                problems = [f"the evaluators didn't run: {_scrub(error, key)}"]
        for n, (_, (run_id, *_)) in enumerate(ran):
            for name, feedback in scores.get(f"{n:03d}", {}).items():
                try:
                    await asyncio.to_thread(give_feedback, run_id, name, feedback)
                except Exception as error:
                    problems.append(f"{name}'s feedback wasn't kept: {_scrub(error, key)}")
                    break
        means = {}
        for found in scores.values():
            for name, feedback in found.items():
                if isinstance(feedback.get("score"), float):
                    means.setdefault(name, []).append(feedback["score"])
        results = []
        for n, (e, (_, outputs, error, ids)) in enumerate(ran):
            mine = scores.get(f"{n:03d}", {})
            results.append({"skill": (e.outputs or {}).get("skill"), "kind": (e.metadata or {}).get("kind"),
                            "agent": (e.inputs or {}).get("agent"), "status": ids["status"], "error": error,
                            "answer": str(outputs["answer"])[:400], "tool_calls": list(outputs["tool_calls"])[:40],
                            "skills_read": list(outputs["skills_read"]), "errors": list(outputs["errors"])[:5],
                            "scores": {k: v.get("score", v.get("value", v.get("error"))) for k, v in mine.items()}})
        def named(e, why):
            return {"skill": (e.outputs or {}).get("skill"), "agent": (e.inputs or {}).get("agent"), "why": why}

        here = refused.get(experiment.name, {})
        return json.dumps({
            "experiment": experiment.name, "url": getattr(experiment, "url", None), "examples": len(examples),
            "ran_before": before, "ran_now": 0 if rescore else len(ran), "left": len(runnable()),
            "waiting_for_an_agent": sum(1 for e in chosen_skill if str(e.id) not in done
                                        and not ((e.inputs or {}).get("agent") and (e.inputs or {}).get("messages"))),
            "scores": {name: {"mean": round(sum(found) / len(found), 3), "of": len(found)}
                       for name, found in means.items()},
            "results": results,
            "not_run": [named(e, why) for e, why in failed],   # the next call runs these again
            "cannot_run": [named(e, here[str(e.id)]) for e in chosen_skill if str(e.id) in here],
            "evaluator_problems": problems}, indent=1, default=str)

    for made_tool, effect in ((langsmith_traces, "read"), (langsmith_upload_dataset, "edit"),
                              (langsmith_code_evaluator, "edit"), (langsmith_run_experiment, "edit")):
        made_tool.metadata = {"harness": {"effect": effect, "egress": ["api.smith.langchain.com"]}}
    return langsmith_traces, langsmith_upload_dataset, langsmith_code_evaluator, langsmith_run_experiment
