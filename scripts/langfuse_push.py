#!/usr/bin/env python3
"""Push eval result files (scripts/run_evals.py's) to a self-hosted Langfuse (v4): the dataset, its items, the run and its
scores. Standalone, or from `run_evals.py --langfuse` once a result is written.

    python scripts/langfuse_push.py var/evals/ask-grounding@1/dev/20261208T101500Z-0123456789ab-haiku.json
    python scripts/langfuse_push.py var/evals/ask-grounding@1/dev/*.json --dry-run      # the plan, nothing sent

What one result file becomes:

    dataset      `<dataset>@<version>/<split>` (created when missing); an item per example, upserted under an id made of
                 the dataset, its version, the split and the example (`ask-grounding@1.dev.sandbox-memory`): `input` the
                 question (and `looking`), `expected_output` the example's reference, `metadata` kind, source, split.
    run          `<dataset>@<version>/<arm>/<revision>/<utc stamp>` (`<arm>+<ranker>` when the retrieve-first ranker is not
                 cosine, as `live+euler_frenet`; the run's metadata has `ranker` too): Langfuse v4 has no dataset-run object to create, an
                 experiment is the observations that carry `langfuse.experiment.*` attributes. For each example with a
                 `run_id` the push sends the two spans Langfuse's own SDK sends for an experiment item, in the run's
                 trace: `trace_id = sha256(run_id)[:16].hex()`, which is the id the agent server gives the run's trace
                 (the same as `Langfuse.create_trace_id(seed=run_id)`). No example without a `run_id` (a retrieval-only
                 run, a refused one) has a trace: those are left out and counted.
    scores       on each linked trace, one id each (`sha256(run name, example, score name)[:32]`) and the result's own
                 date as timestamp, so a second push of the same file changes nothing: every evaluator and judge score
                 that is a number; the numeric extras of `retrieval` and `retrieval_candidates` (`retrieval.recall_at_5`,
                 not `k`); and the example's `latency_s`, `ttft_s`, `input_tokens` and `output_tokens`. Each carries
                 `arm`, `ranker`, `dataset`, `split`, `example_id` and `kind` as metadata, and the evaluator's comment.

Where it goes: `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` and `LANGFUSE_BASE_URL` (else `LANGFUSE_HOST`) for dev results;
a held-out result goes only to `LANGFUSE_HELDOUT_PUBLIC_KEY`, `_SECRET_KEY` and `_BASE_URL`, a project the tuning loop has
no keys for, and is refused without them or when they are the dev project's. Keys are never printed. A failed request for
one item, one span batch or one score is counted and reported; a refused key or an unreachable server ends the push.

On success the file gets a `langfuse` record: `url` (the experiment's page), `dataset`, `run_name`, `experiment_id`,
`project_id`, `public`, what was pushed and what failed.

`--public` (a dev result only; a held-out one is refused) also marks each linked trace public: the root span it sends,
`experiment-item-run`, carries the trace attribute `langfuse.trace.public`, as the SDK's `set_trace_as_public()` sets it, so
anyone with the trace's link opens the whole run (the agent server's spans, the tool calls, the answer and these scores)
without signing in to the project. The spans keep their ids, so pushing a file again with `--public` makes the traces of a
run already pushed public and adds nothing. evidence.py lists a run's trace ids by question only when its file says `public`.

A public run's two spans also carry one session id for the whole run, `langfuse.session.id` = `session_of(plan)`
(`eval-dev-<dataset>-<version>-<arm>-<revision>-<stamp>`), recorded as the file's `langfuse.session`. Its session page then
lists every question of the run: input, output and scores, each opening its whole public trace. The agent server's own
spans keep their thread's session. A session is made public apart from its traces: Langfuse has no API or span attribute
for that, only its UI's "Make public". quantlay-infra's `platform/langfuse/public-sessions.sh` sets the same flag for
`eval-` sessions only.

The endpoints, each checked against the generated client in the installed langfuse SDK (5.3.0, `langfuse/api/`):

    GET  api/public/projects                  projects/raw_client.py    the project id (it makes the experiment id)
    GET  api/public/v2/datasets/{name}        datasets/raw_client.py    404 when the dataset is not there
    POST api/public/v2/datasets               datasets/raw_client.py    CreateDatasetRequest: name, description, metadata
    POST api/public/dataset-items             dataset_items/raw_client.py   upserts on `id`: datasetName, input, expectedOutput, metadata, id
    POST api/public/otel/v1/traces            opentelemetry/raw_client.py   OTLP JSON; `x-langfuse-ingestion-version: 4` as _client/span_processor.py sends
    POST api/public/scores                    scores/raw_client.py      a JSON array of CreateScoreRequest; 202, or 207 with accepted/rejected/errors

The SDK has no endpoint that creates a dataset run or a run item (v3's `dataset-run-items`): its `run_experiment` writes
`langfuse.experiment.*` span attributes (`_client/attributes.py`, `_client/propagation.py`, `_client/client.py`
`_process_experiment_item`), and derives the experiment id as `sha256(["langfuse-experiment-v1", project_id, dataset_id,
run_name])[:16]` (`_create_experiment_id`), which is what this does. `--dry-run` cannot know that id: it needs the project.
"""

import argparse
import hashlib
import json
import os
import re
import sys
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote

import httpx

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import evalkit  # noqa: E402

ENVIRONMENT = "sdk-experiment"          # langfuse/_client/constants.py LANGFUSE_SDK_EXPERIMENT_ENVIRONMENT
SERVICE = "agent-harness-evals"
SCORE_BATCH, SPAN_BATCH, COMMENT_LIMIT, RETRIES = 100, 25, 500, 3
SCORED_EXTRAS = ("retrieval", "retrieval_candidates", "served_retrieval")      # the evaluators whose numeric extras are scores
RUN_SCORES = ("latency_s", "ttft_s", "model_ttft_s", "model_s", "input_tokens", "output_tokens")
EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
pause = time.sleep                                         # tests replace it


class Failed(Exception):
    """A request that never got an answer (the connection failed on every try)."""


# ---- ids and names ----

def trace_id_of(run_id):
    """The Langfuse trace id of an agent-server run: `sha256(run_id)[:16].hex()`, which is the id the server gives the run's
    trace, and what `Langfuse.create_trace_id(seed=run_id)` returns."""
    return hashlib.sha256(run_id.encode("utf-8")).digest()[:16].hex()


def span_id_of(seed):
    """A 16-hex span id from a seed, as `Langfuse.create_observation_id(seed=...)`."""
    return hashlib.sha256(seed.encode("utf-8")).digest()[:8].hex()


def experiment_id_of(project_id, dataset_id, run_name):
    """The experiment id Langfuse derives for a run name on a dataset (`_create_experiment_id` in the SDK's client.py)."""
    payload = json.dumps(["langfuse-experiment-v1", project_id, dataset_id, run_name], separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def dataset_name_of(result):
    return f"{result['dataset']}@{result['dataset_version']}/{result['split']}"


def stamp_of(date):
    """The UTC stamp of a result's ISO date, as the result files' names have it (`20261208T101500Z`)."""
    return datetime.strptime(date, "%Y-%m-%dT%H:%M:%SZ").strftime("%Y%m%dT%H%M%SZ")


def run_name_of(result):
    """`<dataset>@<version>/<arm>/<revision>/<utc stamp>`, the arm followed by `+<ranker>` when the retrieve-first ranker is
    not cosine (`live+euler_frenet`): the three arms of a ranker comparison are runs of their own."""
    return "/".join([f"{result['dataset']}@{result['dataset_version']}", evalkit.arm_label(result),
                     evalkit.safe(result["revision"]), stamp_of(result["date"])])


def item_id_of(result, example_id):
    """The id of a dataset item: made of the dataset, its version, the split and the example, so a push twice is an upsert."""
    short = example_id.removeprefix(result["dataset"] + ".")
    made = re.sub(r"[^A-Za-z0-9._@-]", "-", f"{result['dataset']}@{result['dataset_version']}.{result['split']}.{short}")
    return made if len(made) <= 255 else made[:200] + hashlib.sha256(made.encode()).hexdigest()[:32]


def score_id_of(run_name, example_id, name):
    return hashlib.sha256(f"{run_name}\n{example_id}\n{name}".encode()).hexdigest()[:32]


def nanos(when):
    """Nanoseconds since the epoch of an ISO UTC time (`2026-12-08T10:15:00Z`, fractions allowed), in integers."""
    for form in ("%Y-%m-%dT%H:%M:%S.%fZ", "%Y-%m-%dT%H:%M:%SZ"):
        try:
            then = datetime.strptime(when, form).replace(tzinfo=UTC)
            break
        except ValueError:
            continue
    else:
        raise ValueError(f"not a time: {when!r}")
    delta = then - EPOCH
    return ((delta.days * 86400 + delta.seconds) * 1_000_000 + delta.microseconds) * 1000


def compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True, default=str)


def number(value):
    return isinstance(value, int | float)           # a bool is 1 or 0


def cut(comment):
    return comment if len(comment) <= COMMENT_LIMIT else comment[:COMMENT_LIMIT - 1] + "…"


# ---- where it goes ----

def settings(split, env=None):
    """`(public_key, secret_key, base_url, label)` for a result of `split`: LANGFUSE_* for dev, LANGFUSE_HELDOUT_* only for
    held-out. A SystemExit names what is missing (never a value), or says the held-out project is the dev one."""
    env = os.environ if env is None else env
    if split == "heldout":
        names = ("LANGFUSE_HELDOUT_PUBLIC_KEY", "LANGFUSE_HELDOUT_SECRET_KEY", "LANGFUSE_HELDOUT_BASE_URL")
        found = [env.get(n) for n in names]
        missing = [n for n, v in zip(names, found, strict=True) if not v]
        if missing:
            raise SystemExit(f"a held-out result goes only to the held-out Langfuse project: set {', '.join(missing)} "
                             f"(LANGFUSE_* is the dev project, and is not used for it)")
        if found[0] == env.get("LANGFUSE_PUBLIC_KEY"):
            raise SystemExit("LANGFUSE_HELDOUT_PUBLIC_KEY is the dev project's key: held-out results are not pushed there")
        return found[0], found[1], found[2].rstrip("/"), "held-out project (LANGFUSE_HELDOUT_*)"
    base = env.get("LANGFUSE_BASE_URL") or env.get("LANGFUSE_HOST")
    found = [env.get("LANGFUSE_PUBLIC_KEY"), env.get("LANGFUSE_SECRET_KEY"), base]
    missing = [n for n, v in zip(("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "LANGFUSE_BASE_URL (or LANGFUSE_HOST)"), found,
                                 strict=True) if not v]
    if missing:
        raise SystemExit(f"set {', '.join(missing)}: where the results are pushed")
    return found[0], found[1], base.rstrip("/"), "project (LANGFUSE_*)"


# ---- the plan: everything that can be known without the server ----

def _row_source(row):
    source = row.get("source")
    return source if isinstance(source, dict) else {"origin": source}


def build_plan(result, dataset=None):
    """What one result file pushes, without the server: `{dataset, items, run, links, scores, skipped, split, arm}`.
    `dataset` is `(manifest, rows)`, read from the checkout when not given. A result whose dataset differs from the
    checkout's (another version, or the same version with other examples) is refused: its items would be wrong."""
    for key in ("dataset", "dataset_version", "split", "date", "revision", "examples"):
        if key not in result:
            raise SystemExit(f"not a result file (no {key})")
    arm = result.get("arm") or evalkit.LIVE
    try:
        manifest, rows = dataset or evalkit.dataset(result["dataset"])
    except SystemExit:
        manifest, rows = None, []
    if manifest is not None and (manifest.get("version") != result["dataset_version"]
                                 or result.get("dataset_sha256") not in (None, manifest.get("examples_sha256"))):
        raise SystemExit(f"{result['dataset']} in this checkout is not the dataset the run used (version {manifest.get('version')} "
                         f"of {str(manifest.get('examples_sha256'))[:12]}, the result has {result['dataset_version']} of "
                         f"{str(result.get('dataset_sha256'))[:12]}): push from a checkout of the revision that ran it")
    by_id = {r["id"]: r for r in rows}
    name, run_name, when = dataset_name_of(result), run_name_of(result), result["date"]
    summary = result.get("summary") or {}
    items, links, scores, skipped, no_row = [], [], [], [], []
    for e in result["examples"]:
        row = by_id.get(e["id"])
        if row is None:
            no_row.append(e["id"])
        inputs = (row or {}).get("inputs") or {"question": e.get("question", "")}
        reference = (row or {}).get("reference")
        item = {"id": item_id_of(result, e["id"]), "example_id": e["id"],
                "input": {"question": inputs["question"], **({"looking": inputs["looking"]} if inputs.get("looking") else {})},
                "expected_output": reference or None,
                "metadata": {"kind": e.get("kind"), "source": _row_source(row) if row else None, "split": result["split"],
                             "example_id": e["id"], "dataset": result["dataset"], "dataset_version": result["dataset_version"],
                             "dataset_sha256": result.get("dataset_sha256")}}
        item["metadata"] = {k: v for k, v in item["metadata"].items() if v is not None}
        items.append(item)
        if not e.get("run_id"):
            skipped.append(e["id"])
            continue
        trace_id = trace_id_of(e["run_id"])
        start = e.get("started_at") or when
        links.append({"example_id": e["id"], "item_id": item["id"], "trace_id": trace_id, "run_id": e["run_id"],
                      "input": item["input"], "output": e.get("answer") or "", "expected_output": item["expected_output"],
                      "item_metadata": item["metadata"], "status": e.get("status"), "error": e.get("error"),
                      "thread_id": e.get("thread_id"), "agent_id": e.get("agent_id"), "start": nanos(start),
                      "end": nanos(start) + round(float(e.get("latency_s") or 0) * 1_000_000_000)})
        meta = {"arm": arm, "ranker": result.get("ranker"), "dataset": f"{result['dataset']}@{result['dataset_version']}",
                "split": result["split"], "example_id": e["id"], "kind": e.get("kind")}
        meta = {k: v for k, v in meta.items() if v is not None}
        named = []
        for evaluator, found in (e.get("scores") or {}).items():
            named.append((evaluator, found.get("score"), found.get("comment")))
            if evaluator in SCORED_EXTRAS:
                named += [(f"{evaluator}.{key}", value, None) for key, value in sorted((found.get("extra") or {}).items()) if key != "k"]
        named += [(key, e.get(key), None) for key in RUN_SCORES]
        for score_name, value, comment in named:
            if number(value):
                scores.append({"id": score_id_of(run_name, e["id"], score_name), "traceId": trace_id, "name": score_name,
                               "value": float(value), "dataType": "NUMERIC", "metadata": meta, "timestamp": when,
                               **({"comment": cut(comment)} if comment else {})})
    run_metadata = {"arm": arm, "ranker": result.get("ranker"), "agent": result.get("agent"), "agent_live": result.get("agent_live"),
                    "eval_record_hash": result.get("eval_record_hash"), "models": summary.get("models"),
                    "revision": result["revision"], "partial": bool(result.get("partial")), "split": result["split"],
                    "dataset": result["dataset"], "dataset_version": result["dataset_version"],
                    "dataset_sha256": result.get("dataset_sha256"), "examples_run": result.get("examples_run"),
                    "examples_in_split": result.get("examples_in_split"), "date": when, "mode": result.get("mode"),
                    "summary": {"evaluators": {n: {k: v[k] for k in ("n", "none", "mean", "pass") if k in v}
                                               | ({"extras": v["extras"]} if v.get("extras") else {})
                                               for n, v in (summary.get("evaluators") or {}).items()},
                                **{m: summary[m] for m in evalkit.MEASURES if (summary.get(m) or {}).get("n")}}}
    return {"dataset": {"name": name, "description": f"{result['dataset']} v{result['dataset_version']}, {result['split']} split "
                        f"({(manifest or {}).get('description') or 'agent-harness eval dataset'})"[:500],
                        "metadata": {"dataset": result["dataset"], "dataset_version": result["dataset_version"],
                                     "split": result["split"], "dataset_sha256": result.get("dataset_sha256")}},
            "items": items, "links": links, "scores": scores, "skipped": skipped, "no_row": no_row, "split": result["split"],
            "arm": arm, "run": {"name": run_name, "metadata": {k: v for k, v in run_metadata.items() if v is not None},
                                "description": f"{result['dataset']} v{result['dataset_version']} {result['split']}, arm {arm}, "
                                               + (f"ranker {result['ranker']}, " if evalkit.has_ranker(result.get("ranker")) else "")
                                               + f"revision {result['revision']}"}}


def counts(plan):
    """How many of each object the plan pushes."""
    return {"datasets": 1, "dataset_items": len(plan["items"]), "runs": 1 if plan["links"] else 0,
            "run_items": len(plan["links"]), "spans": 2 * len(plan["links"]), "scores": len(plan["scores"]),
            "skipped_no_run_id": len(plan["skipped"])}


def describe(plan, target):
    """The plan, in lines."""
    n = counts(plan)
    names = Counter(s["name"] for s in plan["scores"])
    lines = [f"  target       {target}",
             f"  dataset      {plan['dataset']['name']}  (created when missing)",
             f"  items        {n['dataset_items']}  (upserted by id, e.g. {plan['items'][0]['id'] if plan['items'] else '-'})",
             f"  run          {plan['run']['name']}  (arm {plan['arm']})",
             f"  run items    {n['run_items']} linked to a trace by sha256(run_id)[:16]  ({n['spans']} spans)",
             f"  scores       {n['scores']}" + (f"  ({len(names)} names: {', '.join(sorted(names))})" if names else "")]
    if plan["skipped"]:
        lines.append(f"  skipped      {len(plan['skipped'])} examples have no run_id (no trace to link): "
                     f"{', '.join(plan['skipped'][:3])}{', ...' if len(plan['skipped']) > 3 else ''}")
    if plan["no_row"]:
        lines.append(f"  no row       {len(plan['no_row'])} examples are not in the checkout's dataset: items with no reference")
    if not plan["links"]:
        lines.append("  note         nothing links to a trace: only the dataset and its items are pushed, and no run")
    return lines


# ---- the OTLP spans of one example ----

def _string(key, value):
    return {"key": key, "value": {"stringValue": value}}


PUBLIC = "langfuse.trace.public"       # langfuse/_client/attributes.py TRACE_PUBLIC, a boolean
SESSION = "langfuse.session.id"        # langfuse/_client/attributes.py TRACE_SESSION_ID
SESSION_PREFIX = "eval-"               # what public-sessions.sh (quantlay-infra) publishes, and nothing else: a visitor's is a UUID


def session_of(plan):
    """The one Langfuse session of a public dev run: `eval-<split>-<run name>`, every character outside `[A-Za-z0-9._-]`
    a dash (`eval-dev-ask-retrieval-1-haiku-ed4d13d431af-20261208T205444Z`). A held-out run has none."""
    if plan["split"] == "heldout":
        raise SystemExit("a held-out run has no public session")
    return SESSION_PREFIX + re.sub(r"[^A-Za-z0-9._-]+", "-", f"{plan['split']}/{plan['run']['name']}").strip("-")


def spans_of(link, plan, experiment_id, dataset_id, public=False):
    """The two spans of an experiment item, as the SDK's `_process_experiment_item` makes them, in the run's trace: an
    `experiment-item-run` and its child `experiment-item-task`, which is the item's root observation. Their ids come from
    the experiment and the item, so a second push is the same observations. `public` marks the trace public on the root
    span and puts both spans in the run's session (`session_of`), a dev result's only: `push` refuses it for a held-out one."""
    run = plan["run"]
    outer = span_id_of(f"{experiment_id}/{link['item_id']}/run")
    inner = span_id_of(f"{experiment_id}/{link['item_id']}/task")
    shared = {"langfuse.environment": ENVIRONMENT, "langfuse.experiment.id": experiment_id,
              "langfuse.experiment.name": run["name"], "langfuse.experiment.metadata": compact(run["metadata"]),
              "langfuse.experiment.dataset.id": dataset_id, "langfuse.experiment.item.id": link["item_id"],
              "langfuse.experiment.item.metadata": compact(link["item_metadata"]),
              "langfuse.experiment.item.root_observation_id": inner,
              "langfuse.experiment.description": run["description"],
              "langfuse.experiment.item.expected_output": compact(link["expected_output"]) if link["expected_output"] else None}
    observed = {"langfuse.observation.type": "span", "langfuse.observation.input": compact(link["input"]),
                "langfuse.observation.output": link["output"] or None}
    if link["status"] not in (None, "success") or link["error"]:
        observed["langfuse.observation.level"] = "ERROR"
        observed["langfuse.observation.status_message"] = str(link["error"] or link["status"])[:500]
    metadata = {"experiment_name": run["name"], "experiment_run_name": run["name"], "dataset_id": dataset_id,
                "dataset_item_id": link["item_id"], "arm": plan["arm"], "run_id": link["run_id"],
                "thread_id": link["thread_id"], "agent_id": link["agent_id"], "status": link["status"]}
    kept = {f"langfuse.observation.metadata.{k}": json.dumps(v, ensure_ascii=False) for k, v in metadata.items() if v is not None}
    if public:
        shared[SESSION] = session_of(plan)
    out = []
    for name, span_id, parent in (("experiment-item-run", outer, None), ("experiment-item-task", inner, outer)):
        values = {**shared, **observed, **kept}
        span = {"traceId": link["trace_id"], "spanId": span_id, "name": name, "kind": 1,
                "startTimeUnixNano": str(link["start"]), "endTimeUnixNano": str(link["end"]),
                "attributes": [_string(k, v) for k, v in values.items() if v is not None]}
        if parent:
            span["parentSpanId"] = parent
        elif public:
            span["attributes"].append({"key": PUBLIC, "value": {"boolValue": True}})
        out.append(span)
    return out


# ---- the server ----

class Langfuse:
    """The few calls the push makes, over httpx: basic auth with the project's keys, retries for 429, 5xx and a dropped
    connection, and a SystemExit when the keys are refused."""

    def __init__(self, base_url, public_key, secret_key, client=None):
        self.base, self.auth, self.public_key = base_url.rstrip("/"), (public_key, secret_key), public_key
        self.http = client or httpx.Client(timeout=httpx.Timeout(60, connect=15))

    def call(self, method, path, **more):
        for attempt in range(RETRIES):
            last = attempt + 1 == RETRIES
            try:
                response = self.http.request(method, f"{self.base}{path}", auth=self.auth, **more)
            except httpx.TransportError as error:
                if last:
                    raise Failed(f"{method} {path}: {type(error).__name__}") from None
                pause(0.5 * 2 ** attempt)
                continue
            if response.status_code in (429, 500, 502, 503, 504) and not last:
                pause(0.5 * 2 ** attempt)
                continue
            break
        if response.status_code in (401, 403):
            raise SystemExit(f"Langfuse at {self.base} answered {response.status_code} to {method} {path}: the keys are refused "
                             f"(check the public and secret keys and the base URL belong to one project)")
        return response


def _said(response):
    return f"{response.status_code} {response.text[:200]}"


def _body(response):
    """The JSON of a response, `{}` when it has none."""
    try:
        found = response.json()
    except ValueError:
        return {}
    return found if isinstance(found, dict) else {}


def _settled(response, what):
    """What a request that must not fail did: the response, or a SystemExit for the setup calls (a project, a dataset)."""
    if response.status_code >= 400:
        raise SystemExit(f"{what} failed: {_said(response)}")
    return response


def send_scores(lf, batch, report):
    """Scores in one request; a batch that fails as a whole is halved until the one score that does is found. Returns the
    number accepted; `report` collects what failed."""
    try:
        response = lf.call("POST", "/api/public/scores", json=batch)
    except Failed as error:
        report.append(str(error))
        return 0
    if response.status_code in (200, 201, 202) and not _body(response).get("rejected"):
        return len(batch)
    if response.status_code == 207:
        body = _body(response)
        report += [e.get("message", "rejected") for e in body.get("errors") or []][:3]
        return int(body.get("accepted", 0))
    if len(batch) > 1:
        half = len(batch) // 2
        return send_scores(lf, batch[:half], report) + send_scores(lf, batch[half:], report)
    report.append(f"score {batch[0]['name']} of trace {batch[0]['traceId'][:8]}: {_said(response)}")
    return 0


def push_plan(plan, lf, say=print, public=False):
    """Send a plan; returns the `langfuse` record of what was pushed and what failed. `public` marks the linked traces public."""
    if public and plan["split"] == "heldout":
        raise SystemExit("a held-out result's traces are never made public")
    name = plan["dataset"]["name"]
    projects = _body(_settled(lf.call("GET", "/api/public/projects"), "reading the project")).get("data") or []
    if not projects or not projects[0].get("id"):
        raise SystemExit("Langfuse knows no project for these keys")
    project_id = projects[0]["id"]
    found = lf.call("GET", f"/api/public/v2/datasets/{quote(name, safe='')}")
    if found.status_code == 404:
        found = lf.call("POST", "/api/public/v2/datasets", json=plan["dataset"])
    dataset_id = _body(_settled(found, f"the dataset {name}")).get("id")
    if not dataset_id:
        raise SystemExit(f"Langfuse gave no id for the dataset {name}: {_said(found)}")
    failed, notes = Counter(), []
    stored = set()
    for item in plan["items"]:
        body = {"datasetName": name, "id": item["id"], "input": item["input"], "metadata": item["metadata"],
                **({"expectedOutput": item["expected_output"]} if item["expected_output"] is not None else {})}
        try:
            response = lf.call("POST", "/api/public/dataset-items", json=body)
        except Failed as error:
            failed["dataset_items"] += 1
            notes.append(str(error))
            continue
        if response.status_code < 400:
            stored.add(item["id"])
        else:
            failed["dataset_items"] += 1
            notes.append(f"item {item['id']}: {_said(response)}")
    links = [link for link in plan["links"] if link["item_id"] in stored]
    failed["run_items"] += len(plan["links"]) - len(links)
    experiment_id = experiment_id_of(project_id, dataset_id, plan["run"]["name"])
    linked = {link["trace_id"] for link in links}
    for start in range(0, len(links), SPAN_BATCH):
        batch = links[start:start + SPAN_BATCH]
        spans = [s for link in batch for s in spans_of(link, plan, experiment_id, dataset_id, public)]
        body = {"resourceSpans": [{"resource": {"attributes": [_string("service.name", SERVICE)]},
                                   "scopeSpans": [{"scope": {"name": SERVICE}, "spans": spans}]}]}
        try:
            response = lf.call("POST", "/api/public/otel/v1/traces", json=body,
                               headers={"x-langfuse-ingestion-version": "4", "x-langfuse-public-key": lf.public_key})
        except Failed as error:
            failed["run_items"] += len(batch)
            linked -= {link["trace_id"] for link in batch}
            notes.append(str(error))
            continue
        rejected = (_body(response).get("partialSuccess") or {}).get("rejectedSpans") if response.status_code < 400 else None
        if response.status_code >= 400 or rejected:
            failed["run_items"] += len(batch)
            linked -= {link["trace_id"] for link in batch}
            notes.append(f"spans: {_said(response)}")
    scores = [s for s in plan["scores"] if s["traceId"] in linked]
    accepted = 0
    for start in range(0, len(scores), SCORE_BATCH):
        batch = scores[start:start + SCORE_BATCH]
        problems = []
        accepted += send_scores(lf, batch, problems)
        notes += problems
    failed["scores"] = len(scores) - accepted
    pushed = {"datasets": 1, "dataset_items": len(stored), "run_items": len(linked), "scores": accepted}
    for note in notes[:10]:
        say(f"  failed: {note}")
    if len(notes) > 10:
        say(f"  ... and {len(notes) - 10} more failures")
    return {"url": f"{lf.base}/project/{project_id}/experiments/results?baseline={quote(experiment_id, safe='')}",
            "project_id": project_id, "dataset": name, "dataset_id": dataset_id, "run_name": plan["run"]["name"],
            "experiment_id": experiment_id, "public": public, "session": session_of(plan) if public else None,
            "pushed": pushed, "failed": {k: v for k, v in failed.items() if v}}


def push(path, *, env=None, client=None, dry_run=False, say=print, public=False):
    """Push one result file. Returns its `langfuse` record (also written into the file), or None for a dry run.
    `public` (a dev result only) marks its traces public. `client` is an httpx.Client, given by tests."""
    path = Path(path)
    try:
        result = evalkit.read_result(path)
    except (OSError, ValueError) as error:
        raise SystemExit(f"{path} is not a result file: {error}") from None
    plan = build_plan(result)
    held = plan["split"] == "heldout"
    if public and held:
        raise SystemExit(f"{path}: a held-out result's traces are never made public (--public is for dev results)")
    label = "held-out project (LANGFUSE_HELDOUT_*)" if held else "project (LANGFUSE_*)"
    say(f"{path}" + (" (dry run: nothing is sent)" if dry_run else ""))
    for line in describe(plan, label):
        say(line)
    if public:
        say(f"  public       the {len(plan['links'])} linked traces open to anyone with their link")
        say(f"  session      {session_of(plan)} (public once public-sessions.sh has flagged it)")
    if dry_run:
        try:
            settings(plan["split"], env)
            say("  credentials  set")
        except SystemExit as missing:
            say(f"  credentials  NOT SET: {missing.code}")
        return None
    public_key, secret_key, base_url, _ = settings(plan["split"], env)
    lf = Langfuse(base_url, public_key, secret_key, client)
    try:
        record = push_plan(plan, lf, say, public)
    except Failed as error:
        raise SystemExit(f"Langfuse at {lf.base} could not be reached: {error}") from None
    record["skipped_no_run_id"] = len(plan["skipped"])
    result["langfuse"] = record
    path.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    say(f"  pushed       {record['pushed']}" + (f", FAILED {record['failed']}" if record["failed"] else ""))
    say(f"  run          {record['url']}")
    return record


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("results", nargs="+", help="result files (var/evals/<dataset>@<version>/<split>/*.json)")
    p.add_argument("--dry-run", action="store_true", help="print the plan, with the count of each object, and send nothing")
    p.add_argument("--public", action="store_true", help="also mark each linked trace public, so anyone with its link opens it "
                                                         "(dev results only; a held-out one is refused)")
    args = p.parse_args(argv)
    failures = 0
    try:
        for path in args.results:
            record = push(path, dry_run=args.dry_run, public=args.public)
            failures += sum((record or {}).get("failed", {}).values())
    except SystemExit as stop:
        if stop.code not in (None, 0):
            print(stop.code, file=sys.stderr)
            return 2
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
