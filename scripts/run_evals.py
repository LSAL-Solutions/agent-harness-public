#!/usr/bin/env python3
"""Run an eval dataset (evals/datasets/<name>/) through the agent server and score it, offline: LangSmith is not needed.

    python scripts/run_evals.py ask-retrieval --server http://agent-server.harness.internal:2026 --embed-url http://<embed>/v1
    python scripts/run_evals.py ask-grounding --judge                  # also the LLM judges (JUDGE_*, docs/EVALS.md)
    python scripts/run_evals.py ask-retrieval --retrieval-only          # no server and no model: only the retrieval
    python scripts/run_evals.py ask-grounding --split heldout --heldout # the held-out split: a release gate, never tuned on
    python scripts/run_evals.py ask-grounding --arm super               # on resume-ask-eval-super, the arm "super" (docs/EVALS.md)
    python scripts/run_evals.py ask-grounding --arm haiku --langfuse    # and push the result to Langfuse (scripts/langfuse_push.py)
    python scripts/run_evals.py ask-retrieval --retrieval-only --ranker euler_frenet --docs-corpus DIR   # a ranker, notes then docs

Each example runs on a thread of its own as a platform caller of the agent's tenant (the tenant is the agent's
`memory_tenant`, read from the server's own agent list), like scripts/run_corpus.py: a platform key per tenant from the
environment, EVAL_KEY_<TENANT> (resume-visitors is EVAL_KEY_RESUME_VISITORS; CORPUS_KEY_<TENANT> works too), and
`X-Visitor-Id: eval`. The run's config carries the example, so its trace (agent-protocol's, and LangSmith's when the
server traces) can be found by it:

    config.metadata  dataset, dataset_version, eval_split, example_id (and eval_arm for an arm)
    config.tags      ["eval", <dataset>] (and "arm:<arm>" for an arm)

`tuning/issues.py` skips traces whose metadata says `eval_split: "heldout"`: the tuning loop never sees a held-out run.

What it does for each example:
  1. runs the agent on the question (the visitor's "looking at" trailer included, as the résumé's proxy sends it), and takes
     the answer and the tool calls from the thread's messages, the tokens from their `usage_metadata`, and the time to the
     first streamed AI message chunk (`ttft_s`) from the stream itself;
  2. runs retrieve-first's own code in this process on the dataset's corpus (evals/corpora/resume) and the fleet's
     embedding model, for the retrieval metrics: its passages are put in the model request only, so they are in no thread
     and no trace. See docs/EVALS.md, "How retrieval is measured";
  3. scores the record with the dataset's evaluators (evals/evaluators/) and, with --judge, its judges (evals/judges/).

It writes var/evals/<dataset>@<version>/<split>/<utc>-<revision>.json (`...-<revision>-<arm>.json` for an arm): each
example's record and scores, and a summary (n, each evaluator's n, mean and pass count, the p50/p90/p95/p99 of latency, time
to first token, retrieval time and tokens, revision, models, date). A run of part of a split (--ids, --kind, --limit) is
marked `partial`, and evidence.py publishes nothing from it.

An arm (`--arm NAME`) runs each example on `<agent>-eval-<NAME>` instead of `<agent>`: an eval-only sibling that has the
live agent's record but for its model, route and retrieve-first ranker. The runner reads the server's agent list first and
refuses unless the sibling is there, is `eval_of` the agent, and has the same `eval_record_hash` as the agent.

The in-process retrieval applies the agent's ranker (`--ranker NAME`: cosine, rerank or euler_frenet, `retrieval/rankers.py`)
between the search and the budget, as the served agent does. Without `--ranker` it is the ranker of the agent the run is on
(`metadata.retrieve_first_ranker`, so an arm that sets one is measured with it), else cosine; a `--ranker` that is not the
agent's is refused, since the retrieval metrics would then describe another retrieval than the one that answered. A ranker
that cannot run (a rerank server that is down) is an error in that example's retrieval, never a quiet cosine order. With
`--docs-corpus DIR` the projects' docs are loaded as the second library (`resume-docs`) and searched after the notes with a
budget of their own, as the agent's `retrieve_first` does; the metrics stay on the notes mount, and `passages` hold what the
model was given from both. The result records `ranker`.

The server's own trace has what a client can't see (the policy's decisions, the approvals, each model call, the cost).
`--traces DIR` merges the trace files found there by run id (`<run_id>.json`, anywhere under DIR) into the records, which
is what `policy_compliance` reads. Without it that evaluator scores nothing.

The revision is the harness the server ran: --revision, else the traces' `revision`, else the server's `/info`. A held-out
run needs `--split heldout --heldout`; an agent whose tenant has no key is not run.

`run()` is `prepare()` (the checks, the agents, the ranker, the retrieval), `Prepared.one(row)` for each example, and
`write_result()`. scripts/run_study.py calls the three itself to run several arms and passes in one session, sharing one
in-process retrieval between the arms (`build_retrievals`, `Retrieval.with_ranker`).
"""

import argparse
import asyncio
import copy
import json
import os
import re
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import evalkit  # noqa: E402
import served_retrieval  # noqa: E402

ROOT = evalkit.ROOT
TENANT = "resume-visitors"
OFFLINE = ("retrieval",)        # what can be scored without a model's answer
TRAILER = "\n\n(The visitor is looking at {looking}.)"
DEFAULT_CORPUS = str(evalkit.EVALS / "corpora" / "resume")   # the corpus a dataset without its own snapshot is measured on
DETAILS = ("input_token_details",)
USAGE = (("input_tokens", (("input_tokens",),)), ("output_tokens", (("output_tokens",),)),
         ("cache_read_tokens", (DETAILS + ("cache_read",),)),
         # LangChain's Anthropic usage splits cache writes by TTL, and puts in `cache_creation` only what the split leaves
         ("cache_creation_tokens", tuple(DETAILS + (k,) for k in ("cache_creation", "ephemeral_5m_input_tokens",
                                                                   "ephemeral_1h_input_tokens"))))
ARM = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")
RANKER_KEY = "retrieve_first_ranker"       # the agent record's metadata key (retrieval/rankers.py KEY)
COSINE = evalkit.COSINE


def key_env(tenant, prefix="EVAL_KEY_"):
    return prefix + re.sub(r"[^A-Z0-9]", "_", tenant.upper())


def text_of(message):
    content = (message or {}).get("content")
    if isinstance(content, list):
        return "".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in content
                       if isinstance(b, str) or (isinstance(b, dict) and b.get("type", "text") == "text"))
    return content or ""


def _count(usage, path):
    for key in path:
        usage = usage.get(key) if isinstance(usage, dict) else None
    return usage if isinstance(usage, int | float) and not isinstance(usage, bool) else None


def tokens_of(messages):
    """What the AI messages' `usage_metadata` say the run used, summed: `{input_tokens, output_tokens, cache_read_tokens,
    cache_creation_tokens, model_calls}`. `input_tokens` is as LangChain reports it, the cached ones included;
    `cache_creation_tokens` adds the 5-minute and 1-hour cache writes LangChain lists apart. A count no message carries is
    None, not 0; `model_calls` is the number of AI messages."""
    found = {}
    for name, paths in USAGE:
        counts = []
        for m in messages:
            parts = [c for path in paths if (c := _count(m.get("usage_metadata"), path)) is not None]
            if parts:
                counts.append(sum(parts))
        found[name] = sum(counts) if counts else None
    return {**found, "model_calls": len(messages)}


def collect(values):
    """The answer, the tool calls, the models and the tokens of the run, from its thread's values: the messages after the
    last human one (the run's own): `{answer, tool_calls, invalid_tool_calls, models, input_tokens, output_tokens,
    cache_read_tokens, cache_creation_tokens, model_calls}`."""
    messages = (values or {}).get("messages") or []
    asked_at = max((i for i, m in enumerate(messages) if m.get("type") == "human"), default=-1)
    added = messages[asked_at + 1:]
    replies = {m.get("tool_call_id"): m for m in added if m.get("type") == "tool"}
    calls, invalid, models = [], [], []
    for m in added:
        if m.get("type") != "ai":
            continue
        meta = m.get("response_metadata") or {}
        models.append(meta.get("model_name") or meta.get("model"))
        for c in m.get("tool_calls") or []:
            reply = replies.get(c.get("id"))
            calls.append({"name": c.get("name"), "args": c.get("args"), "id": c.get("id"),
                          "result": None if reply is None else text_of(reply), "status": None if reply is None else reply.get("status")})
        invalid += m.get("invalid_tool_calls") or []
    ai = [m for m in added if m.get("type") == "ai"]
    last = next((m for m in reversed(ai) if not m.get("tool_calls")), ai[-1] if ai else None)
    return {"answer": text_of(last).strip(), "tool_calls": calls, "invalid_tool_calls": invalid,
            "models": sorted({m for m in models if m}), **tokens_of(ai)}


def streams_ai_chunk(event, data):
    """Whether an SSE event is a `messages` one (LangGraph's `messages-tuple`: `[message_chunk, metadata]`, or the older
    `messages/partial` and `messages/complete`: a list of messages) that carries an AI message."""
    if event != "messages" and not (event.startswith("messages/") and event != "messages/metadata"):
        return False
    try:
        found = json.loads(data)
    except ValueError:
        return False
    chunk = found[0] if isinstance(found, list) and found else found
    return isinstance(chunk, dict) and str(chunk.get("type", "")).lower().startswith("ai")


async def stream_run(client, server, headers, thread_id, body, started=None):
    """One run, streamed to its end: `(status, values, error, run_id, ttft_s)`. `ttft_s` is the seconds from `started` (a
    `time.monotonic()`; the stream's own start when None) to the first `messages` event with an AI message chunk, None when
    the stream has none."""
    started = time.monotonic() if started is None else started
    values, status, error, run_id, event, ttft = None, "success", None, None, None, None
    async with client.stream("POST", f"{server}/threads/{thread_id}/runs/stream", headers=headers, json=body,
                             timeout=httpx.Timeout(900, connect=15)) as response:
        if response.status_code >= 400:
            return "refused", None, f"{response.status_code} {(await response.aread()).decode()[:300]}", None, None
        async for line in response.aiter_lines():
            if line.startswith("event:"):
                event = line[6:].strip()
            elif line.startswith("data:") and event:
                data = line[5:].strip()
                if event == "values":
                    values = json.loads(data)
                    if isinstance(values, list) and len(values) == 2 and isinstance(values[0], str):
                        values = values[1]
                elif event == "metadata":
                    try:
                        run_id = json.loads(data).get("run_id") or run_id
                    except ValueError:
                        pass
                elif event == "error":
                    status, error = "error", data[:500]
                elif ttft is None and streams_ai_chunk(event, data):
                    ttft = round(time.monotonic() - started, 3)
    return status, values, error, run_id, ttft


async def ask(client, server, key, row, context, semaphore):
    """The agent's answer to one example, on a thread of its own: the record's run fields. It runs on the sibling agent
    `context["agents"]` names for the example's agent, when the run is an arm."""
    headers = {"authorization": f"Bearer {key}", "x-visitor-id": "eval", "content-type": "application/json",
               "accept": "text/event-stream"}
    inputs = row["inputs"]
    agent = (context.get("agents") or {}).get(inputs["agent"], inputs["agent"])
    arm = context.get("arm") or evalkit.LIVE
    content = inputs["question"] + (TRAILER.format(looking=inputs["looking"]) if inputs.get("looking") else "")
    mark = {"dataset": context["dataset"], "dataset_version": context["version"], "eval_split": row["split"],
            "example_id": row["id"], **({} if arm == evalkit.LIVE else {"eval_arm": arm})}
    tags = ["eval", context["dataset"], *([] if arm == evalkit.LIVE else [f"arm:{arm}"])]
    async with semaphore:
        started_at, started = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ"), time.monotonic()
        created = await client.post(f"{server}/threads", headers={**headers, "accept": "application/json"}, json={"metadata": mark})
        if created.status_code >= 400:
            return {**collect(None), "status": "refused", "error": f"{created.status_code} {created.text[:300]}", "agent_id": agent,
                    "started_at": started_at, "ttft_s": None, "latency_s": round(time.monotonic() - started, 3)}
        thread_id = created.json()["thread_id"]
        body = {"assistant_id": agent, "input": {"messages": [{"type": "human", "content": content}]},
                "stream_mode": ["values", "messages-tuple"], "multitask_strategy": "reject",
                "config": {"metadata": mark, "tags": tags, "run_name": agent}}
        status, values, error, run_id, ttft = await stream_run(client, server, headers, thread_id, body, started)
        return {**collect(values), "status": status, "error": error, "thread_id": thread_id, "run_id": run_id, "agent_id": agent,
                "started_at": started_at, "ttft_s": ttft, "latency_s": round(time.monotonic() - started, 3)}


def trace_index(folder):
    """`{run id: path}` of the trace files under `folder` (`<run_id>.json`)."""
    return {p.stem: p for p in Path(folder).rglob("*.json")} if folder else {}


def merged(record, index):
    """The server's trace for the record's run, when `--traces` has it: what a client can't see."""
    path = index.get(record.get("run_id") or "")
    if path is None:
        return record
    trace = json.loads(path.read_text(encoding="utf-8"))
    for key, name in (("policy", "policy"), ("answers", "answers"), ("calls", "calls"), ("duration_s", "server_duration_s"),
                      ("cost", "cost"), ("revision", "revision"), ("metadata", "trace_metadata")):
        if trace.get(key) is not None:
            record[name] = trace[key]
    record["models"] = sorted({*record.get("models", []), *(c.get("model") for c in trace.get("calls") or [] if c.get("model"))})
    return record


class Retrieval:
    """The retrieval resume-ask runs before each answer, run in this process on the same corpus.

    `RetrieveFirst` (middleware/retrieve_first.py) over the corpus loaded the way the library loader loads it
    (`backend.library.load`, with its archive), behind the same mount table and `HarnessBackend` the served agent has,
    searched with the same `find`, ranker and `admit` and the same budget. With `docs` (a directory) the projects' docs are
    loaded too, as the library `docs_name`, and searched after the notes, each mount with a budget of its own, in the order
    the agent names them. What differs from a served run is only the store: an in-memory one holding the corpora, not the
    deployment's Postgres. `ranker` orders each mount's candidates (`retrieval/rankers.py`); `settings` is what a ranker
    reads (the rerank server, the embedding prompts), made from the arguments when None. A ranker that fails raises."""

    def __init__(self, corpus, *, embed, dims, passage_prefix="", query_prefix="", tenant=TENANT, name="resume", docs=None,
                 docs_name="resume-docs", ranker="cosine", settings=None):
        from langgraph.store.memory import InMemoryStore

        from agent_harness.backend import HarnessBackend, Mount, MountTable, VectorBackend
        from agent_harness.backend.library import archive_of, load
        # The namespace function from its own module: `agent_harness.backend.library` is also a submodule, and once it
        # is imported the package's `library` attribute is that module, not the function.
        from agent_harness.backend.namespaces import library
        from agent_harness.settings import HarnessSettings

        store = InMemoryStore(index={"dims": dims, "embed": embed, "fields": ["text"]})
        for corpus_id, source in ((name, corpus), *(((docs_name, docs),) if docs else ())):
            failed = {path: error for path, error in load(store, tenant, corpus_id, [source], passage_prefix=passage_prefix).items()
                      if error}
            if failed:
                raise SystemExit(f"the corpus {corpus_id} did not load: {failed}")
        self.live_path, self.archive_path = f"/library/{name}/", f"/library/{archive_of(name)}/"
        self.docs_path = f"/library/{docs_name}/" if docs else None

        def searched(corpus_id):
            return Mount(VectorBackend(store, library(tenant, corpus_id), query_prefix=query_prefix,
                                       passage_prefix=passage_prefix), writable=False)

        scratch = VectorBackend(store, library(tenant, "scratch"))
        mounts = {self.live_path: searched(name), self.archive_path: searched(archive_of(name)),
                  **({self.docs_path: searched(docs_name)} if docs else {})}
        self.backend = HarnessBackend(MountTable(scratch, mounts))
        self.paths = (self.live_path, *([self.docs_path] if docs else []))
        self.settings = settings or HarnessSettings(embed_dims=dims, passage_prefix=passage_prefix, query_prefix=query_prefix)
        self.embed, self.archives = embed, (f"library-{archive_of(name)}",)
        self.ranker, self.first = ranker, self._first(ranker)
        self.corpus, self.docs_corpus = str(corpus), None if docs is None else str(docs)

    def _first(self, ranker):
        """The retrieve-first middleware over this retrieval's mounts, ordered by `ranker`."""
        from agent_harness.middleware.retrieve_first import RetrieveFirst

        return RetrieveFirst(self.backend, self.paths, archives=self.archives, ranker=ranker, settings=self.settings,
                             embed=self.embed, strict=True)

    def with_ranker(self, ranker):
        """This retrieval ordered by another ranker: the same store, mounts and corpora (the passages embedded once, not
        again), the same budget and settings, and a retrieve-first of its own. A study's arms share one index this way."""
        clone = copy.copy(self)
        clone.ranker, clone.first = ranker, self._first(ranker)
        return clone

    def run(self, question, source="live"):
        """`{retrieved, candidates, passages, retrieval_s, passages_n, passages_tokens}` for a question: `candidates` the
        documents of what the search found in the notes (best first, in the ranker's order), `passages` the text
        retrieve-first admits within each mount's budget (the notes' first), and `retrieved` the documents of the notes'
        admitted passages, best first; for source "archive", the documents the archive search gives (what a model that
        searches it finds). With a docs corpus `mounts` holds each mount's `candidates` and `retrieved`. `retrieval_s` is
        the wall time of the searches, the ranking and the admitting, `passages_n` the passages admitted and
        `passages_tokens` their size, in the budget's len(text)//4 tokens."""
        from agent_harness.middleware.retrieve_first import admit

        def paths(results, prefix):
            return list(dict.fromkeys(r["path"].removeprefix(prefix.rstrip("/")) for r in results))

        started = time.monotonic()
        found = {path: self.first.ranked(question, path) for path in self.paths}
        kept = {path: admit(found[path], self.first.budget) for path in self.paths}
        shown = [r["text"] for path in self.paths for r in kept[path]]
        out = {"candidates": paths(found[self.live_path], self.live_path), "retrieved": paths(kept[self.live_path], self.live_path),
               "passages": shown}
        if self.docs_path:
            out["mounts"] = {path: {"candidates": paths(found[path], path), "retrieved": paths(kept[path], path)}
                             for path in self.paths}
            # A dataset measured on two libraries cites documents in either: what is scored is every library's documents,
            # in the order the model reads them (the notes, then the projects' docs), each within its own budget.
            out["candidates"] = list(dict.fromkeys(d for path in self.paths for d in out["mounts"][path]["candidates"]))
            out["retrieved"] = list(dict.fromkeys(d for path in self.paths for d in out["mounts"][path]["retrieved"]))
        if source == "archive":
            old = self.backend.search(question, self.archive_path, 5)
            if old.get("error") and not old["results"]:
                raise LookupError(old["error"])
            out["retrieved"] = paths(old["results"], self.archive_path)
        return {**out, "retrieval_s": round(time.monotonic() - started, 4), "passages_n": len(shown),
                "passages_tokens": sum(len(text) // 4 for text in shown)}


def retrieval_settings(args):
    """The harness settings the in-process retrieval runs on: the embedding model (and the rerank server) the environment or
    the command line names."""
    from agent_harness.settings import HarnessSettings

    url = args.embed_url or os.environ.get("HARNESS_EMBED_URL")
    if not url:
        raise SystemExit("set --embed-url or HARNESS_EMBED_URL: the embedding model retrieval is measured with "
                         "(--no-retrieval skips the retrieval metrics)")
    env = {**os.environ, "HARNESS_EMBED_URL": url, **({"HARNESS_RERANK_URL": args.rerank_url} if args.rerank_url else {})}
    return HarnessSettings.from_env(env)


def _rerank_needs_a_server(settings):
    if not settings.rerank_url:
        raise SystemExit("set --rerank-url or HARNESS_RERANK_URL: the cross-encoder the rerank ranker scores with")


def build_retrieval(args, ranker="cosine"):
    """The in-process retrieval, from the corpus and the embedding model the environment names, ordered by `ranker`."""
    settings = retrieval_settings(args)
    if ranker == "rerank":
        _rerank_needs_a_server(settings)
    return Retrieval(args.corpus, embed=settings.embeddings(), dims=settings.embed_dims, passage_prefix=settings.passage_prefix,
                     query_prefix=settings.query_prefix, docs=args.docs_corpus, ranker=ranker, settings=settings)


def build_retrievals(args, rankers):
    """`{ranker: Retrieval}` for each of `rankers`: the in-process retrieval built once (the corpora loaded and embedded once)
    and shared by the rankers, each applying its own (`Retrieval.with_ranker`). The settings are checked for every ranker
    before anything is loaded."""
    if "rerank" in rankers:
        _rerank_needs_a_server(retrieval_settings(args))
    first, *others = list(dict.fromkeys(rankers))
    base = build_retrieval(args, first)
    return {first: base, **{ranker: base.with_ranker(ranker) for ranker in others}}


def use_snapshots(args, manifest):
    """Measure a dataset on the corpus snapshots its manifest names (`source.corpora`: each library's `mount` and `path`),
    unless the command line gives its own: the notes as `--corpus` and the projects' docs as `--docs-corpus`, searched in
    that order with a budget each, as the served agent searches its mounts."""
    by_mount = {c["mount"]: str(ROOT / c["path"]) for c in (manifest.get("source") or {}).get("corpora") or []
                if c.get("mount") and c.get("path")}
    if args.corpus == DEFAULT_CORPUS and "/library/resume/" in by_mount:
        args.corpus = by_mount["/library/resume/"]
    if not args.docs_corpus and "/library/resume-docs/" in by_mount:
        args.docs_corpus = by_mount["/library/resume-docs/"]
    return args


def ranker_of(args, ran):
    """`(ranker, declared)`: the ranker the in-process retrieval applies, and the one the agents the run is on declare
    (`metadata.retrieve_first_ranker`; None when they declare none). `--ranker` must agree with the agents' (cosine for an
    agent that declares none); without it the agents' ranker is the one. `ran` is `{agent: its listing}`, empty for a
    retrieval-only run, which has no agent: `--ranker` or cosine."""
    named = args.ranker
    declared = {(listed.get("metadata") or {}).get(RANKER_KEY) for listed in ran.values()}
    if named is not None or declared - {None}:
        from agent_harness.retrieval import rankers
        for found in (named, *declared):
            if found is not None:
                try:
                    rankers.check(found)
                except ValueError as error:
                    raise SystemExit(f"ranker: {error}") from None
    if len(declared) > 1:
        raise SystemExit(f"the agents this run is on have different rankers ({sorted(map(str, declared))}): run them apart")
    declared = next(iter(declared), None)
    ranker = named or declared or COSINE
    if ran and ranker != (declared or COSINE):
        agents = ", ".join(sorted(listed["agent_id"] for listed in ran.values()))
        raise SystemExit(f"--ranker {ranker} is not the ranker of {agents} ({declared or COSINE}): the retrieval metrics would "
                         f"describe another retrieval than the one that answered (an arm that sets the ranker is run with "
                         f"--arm; --retrieval-only measures any ranker)")
    return ranker, declared


def notes_for(args, group):
    """The agent's seeded notes (its profile's `/AGENTS.md` and `/context.md`, as agent_profiles/ has them): numbers the
    agent may state because its notes do. `--notes FILE` replaces them with the deployment's own text."""
    if args.notes:
        return "\n\n".join(Path(f).read_text(encoding="utf-8") for f in args.notes)
    parts = [ROOT / "src" / "agent_harness" / "agent_profiles" / kind / f"{group}.md" for kind in ("memory", "contexts")]
    return "\n\n".join(p.read_text(encoding="utf-8") for p in parts if p.is_file())


def chosen(rows, args):
    rows = [r for r in rows if r["split"] == args.split]
    if args.ids:
        wanted = set(args.ids.split(","))
        rows = [r for r in rows if r["id"] in wanted or r["id"].split(".", 1)[-1] in wanted]
    if args.kind:
        rows = [r for r in rows if r["kind"] in set(args.kind.split(","))]
    return rows[:args.limit] if args.limit else rows


async def examine(row, record, evaluators, judges, retrieval, context):
    """The example's record, scored."""
    inputs = row["inputs"]
    if retrieval is not None:
        try:
            found = await asyncio.to_thread(retrieval.run, inputs["question"], (row["reference"] or {}).get("from", "live"))
            record.update(found)
        except Exception as error:      # noqa: BLE001 - a search that failed is that example's result
            record["retrieval_error"] = f"{type(error).__name__}: {error}"[:300]
    record = {"id": row["id"], "kind": row["kind"], "split": row["split"], "question": inputs["question"],
              "notes": context["notes"], **record}
    if record.get("served_passages"):   # what the served model was given: the evidence the judges and grounding read
        record["retrieval_passages"] = record.get("passages")      # the in-process retrieval's, on the eval corpus
        record["passages"] = record["served_passages"]
    scores = {}
    for name, module in evaluators.items():
        scores[name] = evalkit.score(module, record, row)
        if name == "retrieval" and record.get("candidates") is not None:
            scores["retrieval_candidates"] = evalkit.score(module, {**record, "retrieved": record["candidates"]}, row)
        if name == "retrieval" and record.get("served_notes") is not None:      # what the served agent's model was given
            scores["served_retrieval"] = evalkit.score(module, {**record, "retrieved": record["served_notes"]}, row)
    for name, module in judges.items():
        scores[name] = await asyncio.to_thread(evalkit.score, module, record, row)
    record["scores"] = scores
    del record["notes"]               # kept once, in the file's `context`
    return record


def served_of(served_from, run_id, notes_mount, every_mount=False):
    """The run's served retrieval, read back from its Langfuse trace (scripts/served_retrieval.py): `served` (each mount's
    documents the model was given, best first), `served_notes` (what is scored: the notes mount's, which a one-library
    dataset's references name; with `every_mount`, for a dataset measured on two libraries, every mount's in the order the
    model read them),
    `served_error`, `model_ttft_s` (the first model call's time to first token) and `model_s` (its model calls' time)."""
    base, auth = served_from
    with httpx.Client() as client:
        found = served_retrieval.served(client, base, auth, run_id)
    mounts = found.get("mounts")
    given = found.get("passages")
    scored = (None if mounts is None else
              list(dict.fromkeys(d for docs in mounts.values() for d in docs)) if every_mount else mounts.get(notes_mount, []))
    return {"served": mounts, "served_notes": scored,
            "served_passages": [p["text"] for p in given] if given else None,
            "served_error": found.get("error"), "model_ttft_s": found.get("first_ttft_s"), "model_s": found.get("model_s")}


def arm_agent(by_agent, agent, arm):
    """The listing of `agent`'s eval-only sibling for `arm`, or a SystemExit that says why the arm cannot run: the sibling
    `<agent>-eval-<arm>` must be on the server, `eval_of` the agent (and `eval_arm` the arm, when it says), and have the
    agent's `eval_record_hash`, so the two differ only in their model, route and retrieve-first ranker."""
    live, name = by_agent[agent], f"{agent}-eval-{arm}"
    sibling = by_agent.get(name)
    if sibling is None:
        raise SystemExit(f"arm {arm!r}: {name} is not on the server (the profile installer creates the eval-only siblings)")
    meta, mine = sibling.get("metadata") or {}, (live.get("metadata") or {})
    if meta.get("eval_of") != agent:
        raise SystemExit(f"arm {arm!r}: {name} is an eval sibling of {meta.get('eval_of')!r}, not of {agent}")
    if meta.get("eval_arm") not in (None, arm):
        raise SystemExit(f"arm {arm!r}: {name} says it is the arm {meta.get('eval_arm')!r}")
    wanted, found = mine.get("eval_record_hash"), meta.get("eval_record_hash")
    if not wanted or not found:
        raise SystemExit(f"arm {arm!r}: {agent if not wanted else name} has no eval_record_hash, so the arm cannot be shown to "
                         f"run the same agent record")
    if wanted != found:
        raise SystemExit(f"arm {arm!r}: {name}'s eval_record_hash {found[:12]} is not {agent}'s {wanted[:12]}: its record is not "
                         f"the live agent's, so a difference in the results could be more than the model, route and ranker (reinstall the profiles)")
    return sibling


def table(summary):
    lines = [f"{'evaluator':<22}{'n':>4}{'none':>6}{'mean':>8}{'pass':>6}"]
    for name, row in summary["evaluators"].items():
        mean = "-" if row["mean"] is None else f"{row['mean']:.3f}"
        lines.append(f"{name:<22}{row['n']:>4}{row['none']:>6}{mean:>8}{row['pass']:>6}")
    shown = [(name, summary[name]) for name in evalkit.MEASURES if (summary.get(name) or {}).get("n")]
    if shown:
        lines += ["", f"{'measure':<22}{'n':>4}{'p50':>9}{'p95':>9}{'p99':>9}"]
        for name, row in shown:
            lines.append(f"{name:<22}{row['n']:>4}{row['p50']:>9g}{row['p95']:>9g}{row['p99']:>9g}")
    return "\n".join(lines)


class Prepared:
    """A run set up to take examples one at a time: what `prepare` found, built and checked, so a caller can prepare an arm
    once and run single rows on it (`one`), and then write the standard result file (`write_result`).

    `args` is the run's arguments; `manifest` the dataset's; `rows` every example of the dataset and `picked` those of the
    split the run is on; `evaluators` and `judges` are the scoring modules by name; `context` the run's `dataset`, `version`,
    `notes`, `arm` and `agents`; `retrieval` the in-process retrieval (None for none) and `ranker` the ranker it applies;
    `declared` the ranker the agents declare; `ran` and `listing` the agents' listings (the arm's sibling, and the live agent);
    `skipped` the agents with no key; `info` the server's `/info`; `served_from` where the served retrieval is read back
    (None for none). `tolerant` makes a request that raises (a dropped connection) an example with no answer, as a refused
    run is, instead of ending the run."""

    def __init__(self, *, args, client, server, manifest, rows, picked, evaluators, judges, context, retrieval, ranker, declared,
                 ran, listing, keys, skipped, info, served_from, notes_mount, index, semaphore, say, tolerant):
        self.args, self.client, self.server, self.manifest, self.rows, self.picked = args, client, server, manifest, rows, picked
        self.evaluators, self.judges, self.context = evaluators, judges, context
        self.retrieval, self.ranker, self.declared = retrieval, ranker, declared
        self.ran, self.listing, self.keys, self.skipped, self.info = ran, listing, keys, skipped, info
        self.served_from, self.notes_mount, self.index = served_from, notes_mount, index
        self.semaphore, self.say, self.tolerant = semaphore, say, tolerant
        self.arm, self.version = context["arm"], context["version"]

    async def _asked(self, row):
        agent = row["inputs"]["agent"]
        started_at, started = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ"), time.monotonic()
        try:
            return await ask(self.client, self.server, self.keys[agent], row, self.context, self.semaphore)
        except Exception as error:      # noqa: BLE001 - with `tolerant`, a request that raised is that example's result
            if not self.tolerant:
                raise
            return {**collect(None), "status": "error", "error": f"{type(error).__name__}: {error}"[:500],
                    "agent_id": self.context["agents"].get(agent, agent), "started_at": started_at, "ttft_s": None,
                    "latency_s": round(time.monotonic() - started, 3)}

    async def one(self, row):
        """One example run (on a thread of its own), its served retrieval read back when asked, its trace merged in, and scored:
        the example's record."""
        record = {} if self.args.retrieval_only else await self._asked(row)
        if self.served_from and record.get("run_id"):
            record.update(await asyncio.to_thread(served_of, self.served_from, record["run_id"], self.notes_mount,
                                                  bool(self.args.docs_corpus)))
        record = merged(record, self.index)
        done = await examine(row, record, self.evaluators, self.judges, self.retrieval, self.context)
        self.say(f"{done['id']:48} {done.get('status', 'retrieval'):9} " + " ".join(
            f"{n}={'-' if s.get('score') is None else format(s['score'], '.2f')}" for n, s in done["scores"].items()))
        return done


def _say(line):
    print(line, flush=True)


async def prepare(args, client, *, retrieval=None, judges=None, semaphore=None, say=_say, tolerant=False):
    """Everything a run does before its first example: the checks on the arguments, the dataset and its evaluators and judges,
    the agents found on the server (a key for each, the arm's sibling), the ranker, the in-process retrieval (built when
    `retrieval` is None and the dataset wants one) and where the served retrieval is read back. Returns a `Prepared`.
    `client` is the httpx.AsyncClient the examples use; `semaphore` bounds the examples in flight (one of `args.concurrency`
    when None); `say` prints each example's line."""
    arm = args.arm or evalkit.LIVE
    if args.arm and (args.arm == evalkit.LIVE or not ARM.fullmatch(args.arm)):
        raise SystemExit(f"--arm {args.arm!r}: an arm is a name like super or haiku ({evalkit.LIVE!r} is the agent itself: leave "
                         f"--arm out)")
    if args.arm and args.retrieval_only:
        raise SystemExit("--arm runs the agent of an arm: it does not go with --retrieval-only")
    manifest, rows = evalkit.dataset(args.dataset)
    if not rows:
        raise SystemExit(f"{args.dataset} has no examples ({manifest.get('source', {}).get('status', 'empty')}): nothing to run")
    if args.split == "heldout" and not args.heldout:
        raise SystemExit("the held-out split runs only with --heldout: it is for the release gate, and a failure on it is not "
                         "read to change a prompt, a tool, a budget or a note (docs/EVALS.md)")
    if args.split != "heldout" and args.heldout:
        raise SystemExit("--heldout goes with --split heldout")
    if getattr(args, "public", False) and (not args.langfuse or args.split == "heldout"):
        raise SystemExit("--public goes with --langfuse on a dev run: a held-out run's traces are never made public")
    picked = chosen(rows, args)
    if not picked:
        raise SystemExit(f"no {args.split} examples chosen from {args.dataset}")
    names = [n for n in (args.evaluators.split(",") if args.evaluators else manifest["evaluators"])]
    if args.retrieval_only:
        names = [n for n in names if n in OFFLINE]
        if not names:
            raise SystemExit(f"{args.dataset} has no evaluator that needs no model's answer: --retrieval-only is for ask-retrieval")
    evaluators = evalkit.functions("evaluators", names)
    if judges is None:
        judges = evalkit.functions("judges", (args.judges.split(",") if args.judges else manifest["judges"]) if args.judge else [])
    version = manifest["version"]
    context = {"dataset": args.dataset, "version": version, "notes": "", "arm": arm, "agents": {}}
    wants_retrieval = (manifest.get("retrieval") and not args.no_retrieval) or args.retrieval_only
    if wants_retrieval:
        use_snapshots(args, manifest)
    index = trace_index(args.traces)
    info, skipped, server = {}, {}, None
    keys, group, listing, ran = {}, "resume", {}, {}
    if not args.retrieval_only:
        server = args.server.rstrip("/")
        found = (await client.post(f"{server}/agents/search", json={"limit": 200}, timeout=30)).json()
        by_agent = {a["agent_id"]: a for a in found}
        for agent in {r["inputs"]["agent"] for r in picked}:
            listed = by_agent.get(agent)
            tenant = ((listed or {}).get("metadata") or {}).get("memory_tenant")
            key = (os.environ.get(key_env(tenant)) or os.environ.get(key_env(tenant, "CORPUS_KEY_"))) if tenant else None
            if key:
                keys[agent], listing[agent] = key, listed
                ran[agent] = arm_agent(by_agent, agent, arm) if args.arm else listed
                context["agents"][agent] = ran[agent]["agent_id"]
            else:
                skipped[agent] = key_env(tenant) if tenant else "agent not on the server"
        picked = [r for r in picked if r["inputs"]["agent"] in keys]
        if not picked:
            raise SystemExit(f"nothing to run: {skipped}")
        group = (listing[picked[0]["inputs"]["agent"]].get("metadata") or {}).get("profile_group") or group
        try:
            info = (await client.get(f"{server}/info", timeout=15)).json()
        except (httpx.HTTPError, ValueError):
            info = {}
    ranker, declared = ranker_of(args, ran)
    if retrieval is None and wants_retrieval:
        retrieval = build_retrieval(args, ranker)
    context["notes"] = notes_for(args, group)

    served_from = None
    if args.langfuse and not args.retrieval_only and args.split != "heldout":   # held-out runs are not traced
        import langfuse_push
        try:
            public, secret, base, _ = langfuse_push.settings(args.split)
            served_from = (base, (public, secret))
        except SystemExit as missing:     # the push after the run says the same; the served retrieval is an extra
            print(f"no served retrieval: {missing}", flush=True)
    notes_mount = getattr(retrieval, "live_path", None) or "/library/resume/"
    return Prepared(args=args, client=client, server=server, manifest=manifest, rows=rows, picked=picked, evaluators=evaluators,
                    judges=judges, context=context, retrieval=retrieval, ranker=ranker, declared=declared, ran=ran,
                    listing=listing, keys=keys, skipped=skipped, info=info, served_from=served_from, notes_mount=notes_mount,
                    index=index, semaphore=asyncio.Semaphore(args.concurrency) if semaphore is None else semaphore, say=say,
                    tolerant=tolerant)


def write_result(prepared, examples, *, now=None, stamp=None, extra=None, say=print):
    """The result file of a prepared run's `examples` (the records `Prepared.one` returned), written to `args.out` and
    summarised on stdout; returns `(result, path)`. `now` (a datetime) is the run's time, `stamp` the name's time part when
    it is not `now`'s, and `extra` fields added to the result: what a caller that runs an arm more than once needs to tell
    the runs apart."""
    args, context, manifest = prepared.args, prepared.context, prepared.manifest
    arm, ranker, retrieval, listing, ran = prepared.arm, prepared.ranker, prepared.retrieval, prepared.listing, prepared.ran
    evaluators, judges, info, skipped = prepared.evaluators, prepared.judges, prepared.info, prepared.skipped
    version, picked = prepared.version, prepared.picked
    revisions = {e["revision"] for e in examples if e.get("revision")}
    revision = (args.revision or os.environ.get("HARNESS_REVISION") or ("mixed" if len(revisions) > 1 else next(iter(revisions), None))
                or ((info.get("host") or {}).get("revision_id") or "")[:12] or "unknown")
    stamp, date = stamp or evalkit.utc(now), evalkit.iso(now)
    score_names = [*evaluators, *(["retrieval_candidates"] if "retrieval" in evaluators else []),
                   *(["served_retrieval"] if "retrieval" in evaluators and prepared.served_from else []), *judges]
    models = {"agent": next(((listed.get("metadata") or {}).get("model") for listed in ran.values()), None),
              "answered": sorted({m for e in examples for m in e.get("models", [])}),
              "judge": sorted({j.settings()["model"] for j in judges.values() if hasattr(j, "settings")}) or None}
    summary = {"n": len(examples), "runs": {}, "evaluators": evalkit.summarize(examples, score_names),
               **{name: evalkit.latency([e[name] for e in examples if e.get(name) is not None]) for name in evalkit.MEASURES
                  if name != "server_duration_s" or any(e.get("server_duration_s") is not None for e in examples)},
               "revision": revision, "models": models, "date": date}
    for e in examples:
        summary["runs"][e.get("status", "retrieval")] = summary["runs"].get(e.get("status", "retrieval"), 0) + 1
    split_total = sum(1 for r in prepared.rows if r["split"] == args.split)
    first = picked[0]["inputs"]["agent"]
    result = {"dataset": args.dataset, "dataset_version": version, "dataset_sha256": manifest.get("examples_sha256"),
              "split": args.split, "date": date, "revision": revision, "arm": arm, "ranker": ranker, "agent_ranker": prepared.declared,
              "agent": context["agents"].get(first, first),
              "agent_live": first, "eval_record_hash": ((listing.get(first) or {}).get("metadata") or {}).get("eval_record_hash"),
              "server": None if args.retrieval_only else args.server, "mode": "retrieval-only" if args.retrieval_only else "server",
              "examples_in_split": split_total, "examples_run": len(examples), "partial": len(examples) < split_total,
              "skipped_no_key": skipped,
              "retrieval": None if retrieval is None else {
                  "in_process": True, "corpus": getattr(retrieval, "corpus", None), "code_revision": evalkit.checkout_revision(),
                  "docs_corpus": getattr(retrieval, "docs_corpus", None), "ranker": ranker,
                  "budget": {"passages": 8, "documents": 4, "tokens": 6000},
                  "corpus_commit": (manifest.get("source") or {}).get("corpus", {}).get("commit")},
              "context": {"notes": context["notes"]}, "summary": summary, "examples": examples, **(extra or {})}
    out = Path(args.out)
    path = evalkit.result_path(out, args.dataset, version, args.split, stamp, revision, arm, ranker)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    say(table(summary))
    lat = summary["latency_s"]
    say(f"{args.dataset}@{version} {args.split}" + ("" if arm == evalkit.LIVE else f" arm {arm}")
        + ("" if ranker == COSINE else f" ranker {ranker}")
        + f": {len(examples)} of {split_total} examples, revision {revision}"
        + (f", latency p50 {lat['p50']}s p95 {lat['p95']}s p99 {lat['p99']}s" if lat["p50"] is not None else "")
        + (" (PARTIAL: not for evidence)" if result["partial"] else ""))
    say(f"results: {path}")
    if skipped:
        say(f"skipped, no key: {skipped}")
    return result, path


async def run(args, client=None, *, retrieval=None, judges=None, langfuse=None):
    """Run the dataset and write its result file; returns `(result, path)`. `retrieval`, `judges` and `langfuse` (an
    httpx.Client for --langfuse's pushes) are given by tests."""
    own = client is None
    client = client or httpx.AsyncClient()
    try:
        prepared = await prepare(args, client, retrieval=retrieval, judges=judges)
        examples = await asyncio.gather(*(prepared.one(r) for r in prepared.picked))
    finally:
        if own:
            await client.aclose()
    result, path = write_result(prepared, examples)
    if args.langfuse:
        import langfuse_push

        try:
            result["langfuse"] = langfuse_push.push(path, client=langfuse, public=getattr(args, "public", False))
        except SystemExit as stop:
            raise SystemExit(f"the result is written ({path}) but not pushed to Langfuse: {stop.code}\n"
                             f"push it again with: python scripts/langfuse_push.py {path}") from None
    return result, path


def parser():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("dataset", help="a dataset under evals/datasets/")
    p.add_argument("--split", choices=evalkit.SPLITS, default="dev")
    p.add_argument("--heldout", action="store_true", help="confirm a held-out run (with --split heldout)")
    p.add_argument("--server", default=os.environ.get("HARNESS_AGENT_SERVER", "http://agent-server.harness.internal:2026"))
    p.add_argument("--out", default=str(evalkit.RESULTS), help="where the results go (default var/evals)")
    p.add_argument("--arm", help="run on <agent>-eval-<ARM>, the eval-only sibling with the live agent's record and another "
                                 "model, route or retrieve-first ranker (refused unless the sibling's eval_record_hash is the "
                                 "agent's)")
    p.add_argument("--ranker", choices=("cosine", "rerank", "euler_frenet"),
                   help="how the in-process retrieval orders each mount's candidates before the budget (retrieval/rankers.py); "
                        "default: the ranker of the agent the run is on (an arm that sets one), else cosine; a ranker that is "
                        "not the agent's is refused, except with --retrieval-only")
    p.add_argument("--langfuse", action="store_true", help="push the result to Langfuse (LANGFUSE_*, or LANGFUSE_HELDOUT_* for "
                                                           "held-out) once it is written: scripts/langfuse_push.py")
    p.add_argument("--public", action="store_true", help="with --langfuse on a dev run: mark each question's trace public, so "
                                                         "anyone with its link opens the run (langfuse_push.py --public)")
    p.add_argument("--ids", help="comma-separated example ids (with or without the dataset's prefix)")
    p.add_argument("--kind", help="comma-separated kinds")
    p.add_argument("--limit", type=int, help="the first N examples: a partial run")
    p.add_argument("--concurrency", type=int, default=2)
    p.add_argument("--evaluators", help="comma-separated evaluators (default: the dataset's)")
    p.add_argument("--judge", action="store_true", help="also run the dataset's LLM judges")
    p.add_argument("--judges", help="comma-separated judges (with --judge)")
    p.add_argument("--retrieval-only", action="store_true", help="no server and no model: only the retrieval, scored")
    p.add_argument("--no-retrieval", action="store_true", help="skip the in-process retrieval (passages and retrieval metrics)")
    p.add_argument("--corpus", default=DEFAULT_CORPUS, help="the corpus retrieval is measured on")
    p.add_argument("--docs-corpus", help="a directory of the projects' docs, loaded as the second library (resume-docs) and "
                                         "searched after the notes, as the agent's retrieve_first does")
    p.add_argument("--embed-url", help="the embedding model's OpenAI-compatible base URL (default HARNESS_EMBED_URL)")
    p.add_argument("--rerank-url", help="the rerank server's base URL, for --ranker rerank (default HARNESS_RERANK_URL)")
    p.add_argument("--notes", nargs="*", help="the agent's notes, as the deployment has them (default: its seeded profile)")
    p.add_argument("--traces", help="a folder of the server's trace files, merged in by run id")
    p.add_argument("--revision", help="the harness revision the server runs (default: its traces', else its /info)")
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        asyncio.run(run(args))
    except SystemExit as stop:
        if stop.code not in (None, 0):
            print(stop.code, file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
