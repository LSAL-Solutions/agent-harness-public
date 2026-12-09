#!/usr/bin/env python3
"""Run a pre-registered retrieval study (evals/experiments/<id>.yaml) as one session: every arm of the spec, every pass, in the
spec's order, on the agent server; one standard result file per arm and pass, and a session record the report reads.

    python scripts/run_study.py evals/experiments/ask-trajectory-rankers-v2.yaml --split dev --judge       # three dev passes
    python scripts/run_study.py evals/experiments/ask-trajectory-rankers-v2.yaml --split dev --dry-run     # the arms, the order, the count
    python scripts/run_study.py evals/experiments/ask-trajectory-rankers-v2.yaml --freeze-values          # YAML for the freeze commit
    python scripts/run_study.py evals/experiments/ask-trajectory-rankers-v2.yaml --split heldout --heldout  # the one held-out session
    python scripts/study_report.py var/evals/studies/ask-trajectory-rankers-v2/dev-<stamp>/session.json

Arms come from the spec, not from a list here. The key of each entry under the spec's `arms` is a retrieve-first ranker
(`cosine`, `rerank`, `euler_frenet`: retrieval/rankers.py). The server's agent for it is found by that ranker: the live agent
(no arm) for `cosine`, else the one eval-only sibling `<agent>-eval-<arm>` of the spec's agent whose record's
`metadata.retrieve_first_ranker` is the ranker. The session is refused unless exactly one agent matches each arm, each sibling
passes run_evals's arm checks, the arms answer on one model, and the live agent and the siblings carry one `eval_record_hash`.
The in-process retrieval (the dataset's two corpus snapshots, embedded once) is built once and shared: each arm applies its own
ranker to it (`Retrieval.with_ranker`).

The corpus. The spec pins the corpus by its content (`same_for_all_arms.corpus.content_sha256`: every file the library loader is
given, with its SHA-256 and mtime, per library: scripts/corpus_snapshot.py), and names the resume-corpus image the dataset's snapshots
were taken from (`image`). The agent server serves what its Job `resume-library` (namespace agent-harness) loads from an image, so a
session, dev or held-out, reads that Job's image with kubectl and that image's files from the registry (`served_corpus`, the one
function that asks the cluster), and requires the Job complete and the content to be the pinned one: a mismatch at the start
refuses, and a change by the end of the session marks it `stopped`. Another digest with the same content is the same corpus: every
docs sync writes the synced repositories' commits into files the loader never loads (`public: false`), so the digest changes with
any docs merge. A spec that is `superseded` is refused.

The order (spec `runs.heldout`). For pass p = 1..N, the questions (sorted by id) are shuffled by `random.Random(f"{seed}:{p}")`
and, question by question, the arms (in the spec's order) are shuffled by the same generator, so the arms interleave on each
question. Every trial is a fresh thread. Trials are started in that order; with `--concurrency C` at most C are in flight, and
none starts before every earlier trial has started. The seed is the spec's `freeze.seeds.question_order` for the held-out split
(required there; `--seed` is refused) and `--seed` (default 20261208) on dev. `--passes` defaults to the spec's `runs.per_arm`
(the held-out split takes exactly that).

Each trial's answered model id is recorded. If a trial's differs from the first trial's that has one, no new trial is started,
the trials in flight finish, what finished is written with status `stopped`, and the exit status is 3. A trial that errors or is
refused (or whose request raises) stays in the results as a question with no answer, as run_evals records it; nothing retries it.

Outputs, under `--out` (default var/evals): one result file per arm and pass (`<dataset>@<version>/<split>/<utc>-p<pass>-<revision>
[-<arm>][-<ranker>].json`: run_evals's, with `study` and `concurrency` added; what evidence.py and langfuse_push.py read), and
`studies/<spec id>/<split>-<utc>/session.json`: the spec's path and SHA-256, its freeze block as read, the split, seed, passes,
every trial (pass, question, arm, start, end, status, answered model, run id), the result files, the harness checkout's
revision, the server's, the arms' agents and their `eval_record_hash`, and the status (`finished`, `stopped`, `failed`). The
exit status is 0 for finished, 3 for stopped, 4 for failed, 2 for a refusal.

`--langfuse` pushes each result file once the session is over (dev only; `--public` marks the traces public). The study does not
read the served retrieval back from Langfuse while it runs, so a dev and a held-out session are scored alike.

The held-out session (`--split heldout --heldout`) runs only when the spec is frozen and the code is what it froze (`heldout_problems`
lists every check, and a refusal lists every one that fails), and once. The ledger is one durable file, `EVAL_HELDOUT_LEDGER` or
else /home/leoc619/agent_harness/var/evals/heldout-ledger.jsonl (whatever checkout or --out the session runs from); it gets a
`started` line before the first trial and a final line at the end. A session for the same spec id and dataset hash is refused when
the ledger holds a `finished` or `stopped` one, at any revision, and refused when it holds only a `started` or `failed` one (a
session that did not finish) unless `--repeat-unfinished` is given, which records the repeat. A held-out session is never pushed to
Langfuse. Every trial's run config carries `eval_split: heldout` (run_evals' metadata), which the server's tuning loop skips.

`--freeze-values` prints, as YAML, the freeze block's values that can be computed here (dataset hash, the corpus snapshots'
`files` hash and content hash, the checkout's commit, each ranker's settings and their hashes, the candidate pool, the budget). The rerank arm's
settings include what the rerank endpoint reports for the cross-encoder (`/v1/models`: id, root, max_model_len), read at run time from
`--rerank-url`, else HARNESS_RERANK_URL, else http://vllm-rerank.llm.internal:8605. The agents' `eval_record_hash` is in `--dry-run`'s
output, which reads the server's agent list.
"""

import argparse
import asyncio
import ast
import copy
import hashlib
import json
import os
import random
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import httpx
import yaml

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import corpus_snapshot  # noqa: E402
import evalkit  # noqa: E402
import run_evals  # noqa: E402

ROOT = evalkit.ROOT
SEED = 20261208                                         # a dev session's question-order seed unless --seed says another
RERANK_URL = "http://vllm-rerank.llm.internal:8605"     # the cross-encoder's endpoint when neither --rerank-url nor HARNESS_RERANK_URL says
SERVED_NAMESPACE, SERVED_JOB = "agent-harness", "resume-library"      # the Job that loads the libraries the agent server serves
COSINE = evalkit.COSINE
FINISHED, STOPPED, FAILED, STARTED = "finished", "stopped", "failed", "started"
EXIT = {FINISHED: 0, STOPPED: 3, FAILED: 4}
HEX = re.compile(r"[0-9a-f]{64}")
SHA = re.compile(r"[0-9a-f]{40}")


class Refused(SystemExit):
    """A session that is refused before its first trial: the message says every reason."""


def now():
    return datetime.now(UTC)


def stamp_of(moment):
    return moment.strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def sha256_of(value):
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


# ---- the spec ----

def load_spec(path):
    """`(spec, sha256 of the file's bytes)`; a Refused for a file that is not a study spec."""
    raw = Path(path).read_bytes()
    spec = yaml.safe_load(raw)
    problems = [f"the spec has no {key}" for key in ("id", "status", "agent", "dataset", "arms", "runs", "freeze")
                if not isinstance(spec, dict) or key not in spec]
    if not problems:
        problems += [f"the spec's dataset has no {key}" for key in ("name", "version", "kinds", "counts", "splits")
                     if key not in spec["dataset"]]
        problems += ["the spec's runs.per_arm is not a number of passes" for _ in [0]
                     if type(spec["runs"].get("per_arm")) is not int or spec["runs"]["per_arm"] < 1]
        known = _rankers().NAMES
        problems += [f"the arm {name!r} is not a ranker ({', '.join(known)}): an arm's key is the retrieve-first ranker it runs"
                     for name in spec["arms"] if name not in known]
    if problems:
        raise Refused(f"{path} is not a study spec: " + "; ".join(problems))
    return spec, hashlib.sha256(raw).hexdigest()


def _rankers():
    from agent_harness.retrieval import rankers
    return rankers


def code_candidate_pool():
    return _rankers().candidate_pool()


def code_budget():
    """The budget retrieve-first admits within (`Budget`'s defaults), read from its source: `{passages, documents, tokens}`."""
    source = ROOT / "src" / "agent_harness" / "middleware" / "retrieve_first.py"
    for node in ast.walk(ast.parse(source.read_text(encoding="utf-8"))):
        if isinstance(node, ast.ClassDef) and node.name == "Budget":
            return {item.target.id: item.value.value for item in node.body
                    if isinstance(item, ast.AnnAssign) and isinstance(item.value, ast.Constant)}
    raise LookupError("retrieve_first.py has no Budget")


def rerank_url_of(args=None):
    """The cross-encoder's endpoint: `--rerank-url`, else HARNESS_RERANK_URL, else the cluster's (`RERANK_URL`)."""
    return getattr(args, "rerank_url", None) or os.environ.get("HARNESS_RERANK_URL") or RERANK_URL


def current_settings(args=None):
    """The harness settings the rankers read, from the environment and the rerank endpoint (`rerank_url_of`)."""
    from agent_harness.settings import HarnessSettings

    return HarnessSettings.from_env({**os.environ, "HARNESS_RERANK_URL": rerank_url_of(args)})


def rerank_endpoint(args=None, client=None):
    """What the rerank endpoint reports for the cross-encoder, read at run time: `{id, root, max_model_len}` of its vLLM
    `/v1/models` entry for the model the settings name (the only entry, when there is one and it is not that name). It is what
    the rerank arm's frozen settings record beside the model's name, since a name is not a revision. A Refused when the endpoint
    cannot be read or does not serve the model."""
    base = rerank_url_of(args).rstrip("/")
    base = base[:-3] if base.endswith("/v1") else base
    model = current_settings(args).rerank_model
    try:
        reply = (client or httpx.Client(timeout=15)).get(f"{base}/v1/models")
        reply.raise_for_status()
        listed = reply.json().get("data") or []
    except (httpx.HTTPError, ValueError, AttributeError) as error:
        raise Refused(f"the rerank endpoint {base} cannot be read for its model ({type(error).__name__}: {error}): set --rerank-url") from None
    found = [m for m in listed if isinstance(m, dict) and m.get("id") == model] or (listed if len(listed) == 1 else [])
    if len(found) != 1 or not isinstance(found[0], dict):
        raise Refused(f"the rerank endpoint {base} does not serve {model!r} (it serves {[m.get('id') for m in listed if isinstance(m, dict)]})")
    return {key: found[0].get(key) for key in ("id", "root", "max_model_len")}


def ranker_settings(spec, args=None):
    """`{arm: {sha256, settings}}` of every arm of the spec as the code has it now; the rerank arm's include what its endpoint
    reports (`rerank_endpoint`, read here)."""
    rankers, settings, pool = _rankers(), current_settings(args), code_candidate_pool()
    served = rerank_endpoint(args) if "rerank" in spec["arms"] else None
    return {name: {"sha256": rankers.settings_sha256(name, settings, pool=pool, served=served),
                   "settings": rankers.settings_of(name, settings, pool=pool, served=served)} for name in spec["arms"]}


# ---- what the corpus and the dataset are ----

def snapshots_of(manifest, root=ROOT):
    """`[(library, SOURCE.json's `files`, the snapshot's folder, the manifest's image)]` of the dataset's corpus snapshots."""
    found = []
    for corpus in (manifest.get("source") or {}).get("corpora") or []:
        source = json.loads((Path(root) / corpus["source"]).read_text(encoding="utf-8"))
        found.append((corpus["library"], source["files"], Path(root) / corpus["path"], corpus.get("image")))
    return found


def snapshot_files_sha256(manifest, root=ROOT):
    """The two SOURCE.json files' `files` (path to SHA-256 of each file) as one hash: SHA-256 of the canonical JSON (sorted
    keys, no spaces) of `{library: files}`."""
    return sha256_of({library: files for library, files, _, _ in snapshots_of(manifest, root)})


def snapshot_content_sha256(manifest, root=ROOT):
    """The content hash of the dataset's snapshots (`corpus_snapshot.content_sha256`), from each SOURCE.json's `files` and
    `mtimes` and its folder's manifest: what the loader would be given from them."""
    content = {}
    for corpus in (manifest.get("source") or {}).get("corpora") or []:
        source = json.loads((Path(root) / corpus["source"]).read_text(encoding="utf-8"))
        content[corpus["library"]] = corpus_snapshot.snapshot_content(source, Path(root) / corpus["path"])
    return corpus_snapshot.content_sha256(content)


def snapshot_problems(manifest, root=ROOT):
    """What differs between each snapshot's folder and the `files` its SOURCE.json lists."""
    problems = []
    for library, files, folder, _ in snapshots_of(manifest, root):
        on_disk = {p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                   for p in sorted(folder.rglob("*")) if p.is_file()}
        if on_disk != files:
            changed = sorted(set(on_disk) ^ set(files) | {p for p in on_disk.keys() & files.keys() if on_disk[p] != files[p]})
            problems.append(f"the corpus snapshot {library} is not what its SOURCE.json lists ({', '.join(changed[:5])})")
    return problems


def manifest_of(name, root=evalkit.EVALS):
    """The dataset's manifest alone (not its examples: the freeze values need none of them)."""
    return json.loads((Path(root) / "datasets" / name / "manifest.json").read_text(encoding="utf-8"))


def examples_sha256(name, root=evalkit.EVALS):
    """The SHA-256 of the dataset's examples file (what the manifest's `examples_sha256` says it is)."""
    return hashlib.sha256((Path(root) / "datasets" / name / "examples.jsonl").read_bytes()).hexdigest()


def checkout_facts(path=ROOT):
    """`(HEAD's full commit, the tracked files that differ from it)`; None for a checkout git cannot read."""
    try:
        head = subprocess.run(["git", "-C", str(path), "rev-parse", "HEAD"], capture_output=True, text=True, timeout=20).stdout.strip()
        dirty = subprocess.run(["git", "-C", str(path), "status", "--porcelain", "--untracked-files=no"], capture_output=True,
                               text=True, timeout=20).stdout.splitlines()
    except (OSError, subprocess.SubprocessError):
        return None, None
    return head or None, [line[3:] for line in dirty] if head else None


def changed_between(sha, path=ROOT):
    """The files that differ between commit `sha` and HEAD, or None when `sha` is not an ancestor of HEAD (or git cannot say)."""
    try:
        if subprocess.run(["git", "-C", str(path), "merge-base", "--is-ancestor", sha, "HEAD"], capture_output=True, timeout=20).returncode:
            return None
        return subprocess.run(["git", "-C", str(path), "diff", "--name-only", sha, "HEAD"], capture_output=True, text=True,
                              timeout=20).stdout.split()
    except (OSError, subprocess.SubprocessError):
        return None


# ---- the corpus the server serves ----

def served_content_sha256(image, client=None):
    """The content hash of what the loader is given from `image` (`<registry>/<repository>@<digest>`), read from the registry."""
    where, digest = image.split("@", 1)
    host, repository = where.split("/", 1)
    registry = corpus_snapshot.Registry(host, repository, client=client)
    return corpus_snapshot.content_sha256(corpus_snapshot.image_content(corpus_snapshot.image_entries(registry, digest)))


def served_corpus(namespace=SERVED_NAMESPACE, job=SERVED_JOB):
    """What the agent server serves, read from the cluster: the resume-corpus image the Job `resume-library` loads the libraries
    from (it loads /corpus as `resume` and /docs-corpus as `resume-docs`), whether the Job is complete, and the content hash of
    that image's files (`served_content_sha256`). `{image, digest, complete, completed, content_sha256}`. This is the one place
    the runner asks, so a test replaces it. A Refused when kubectl cannot read the Job or the registry cannot give the image."""
    try:
        done = subprocess.run(["kubectl", "-n", namespace, "get", "job", job, "-o", "json"], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError) as error:
        raise Refused(f"the served corpus cannot be read: kubectl failed ({type(error).__name__}: {error})") from None
    if done.returncode:
        raise Refused(f"the served corpus cannot be read: kubectl get job {job} -n {namespace}: {(done.stderr or '').strip()[-300:]}")
    found = json.loads(done.stdout)
    template = found["spec"]["template"]["spec"]
    images = sorted({c["image"] for kind in ("initContainers", "containers") for c in template.get(kind) or []
                     if "/resume-corpus@" in c.get("image", "")})
    status = found.get("status") or {}
    complete = bool(status.get("succeeded")) and any(c.get("type") == "Complete" and c.get("status") == "True"
                                                     for c in status.get("conditions") or [])
    found = {"image": images[0] if len(images) == 1 else None, "images": images,
             "digest": images[0].split("@", 1)[1] if len(images) == 1 else None, "complete": complete,
             "completed": status.get("completionTime"), "content_sha256": None}
    if found["image"]:
        try:
            found["content_sha256"] = served_content_sha256(found["image"])
        except (httpx.HTTPError, OSError, ValueError, KeyError) as error:
            raise Refused(f"the served corpus cannot be read: the registry's {found['image']} ({type(error).__name__}: {error})") from None
    return found


def pinned_image(spec):
    """The image the spec's snapshots were taken from (`same_for_all_arms.corpus.image`), by digest."""
    return (((spec.get("same_for_all_arms") or {}).get("corpus") or {}).get("image"))


def pinned_content(spec):
    """The content the spec pins as the corpus (`same_for_all_arms.corpus.content_sha256`)."""
    return (((spec.get("same_for_all_arms") or {}).get("corpus") or {}).get("content_sha256"))


def corpus_problems(spec, manifest, served):
    """Why the served corpus is not the spec's: the spec names its snapshots' image by digest and pins their content, its dataset's
    snapshots are from that image and are that content, the Job `resume-library` is complete, and what it loaded is that content
    (from any image: the digest is not compared)."""
    pinned, content, problems = pinned_image(spec), pinned_content(spec), []
    if not isinstance(pinned, str) or "@sha256:" not in pinned:
        return ["the spec does not name its snapshots' image by digest (same_for_all_arms.corpus.image)"]
    if not isinstance(content, str) or not HEX.fullmatch(content):
        return ["the spec does not pin its corpus's content (same_for_all_arms.corpus.content_sha256: scripts/corpus_snapshot.py prints it)"]
    images = {c.get("image") for c in (manifest.get("source") or {}).get("corpora") or []}
    if images != {pinned}:
        problems.append(f"the dataset's corpus snapshots are from {', '.join(sorted(map(str, images))) or 'no image'}, not the spec's {pinned}")
    try:
        here = snapshot_content_sha256(manifest)
    except (OSError, ValueError, KeyError) as error:
        problems.append(f"the corpus snapshots' content cannot be read ({type(error).__name__}: {error})")
    else:
        if here != content:
            problems.append(f"the dataset's corpus snapshots are content {here[:12]}, not the spec's {content[:12]}")
    freeze = spec.get("freeze") or {}
    if freeze.get("corpus_image") not in (None, pinned):
        problems.append("freeze.corpus_image is not the image the spec names as the corpus's")
    if freeze.get("corpus_content_sha256") not in (None, content):
        problems.append("freeze.corpus_content_sha256 is not the content the spec pins")
    if not served.get("complete"):
        problems.append(f"the Job {SERVED_JOB} is not complete: the libraries the server serves are still loading, or failed")
    if served.get("content_sha256") != content:
        problems.append(f"the server serves {served.get('digest') or served.get('images') or 'no corpus image'} with content "
                        f"{str(served.get('content_sha256'))[:12]}, the spec pins content {content[:12]}")
    return problems


def check_corpus(spec, manifest):
    """`(problems, served)`: `corpus_problems` for what the cluster says now. A cluster that cannot be read is a problem."""
    try:
        served = served_corpus()
    except Refused as refused:
        return [str(refused)], {"error": str(refused)}
    return corpus_problems(spec, manifest, served), served


# ---- the arms: the server's agents for the spec's rankers ----

def meta_of(listed):
    return (listed or {}).get("metadata") or {}


def resolve_arms(by_agent, spec):
    """`[{name, ranker, agent, arm, eval_record_hash, model}]`, one per arm of the spec in its order: the server's agent for
    each arm's ranker. `by_agent` is `{agent id: listing}`. A Refused unless exactly one agent matches each arm, each sibling
    is the spec's agent's eval-only arm (`run_evals.arm_agent`), the arms answer on one model, and the live agent and the
    siblings have one `eval_record_hash`."""
    agent = spec["agent"]
    live = by_agent.get(agent)
    if live is None:
        raise Refused(f"the spec's agent {agent!r} is not on the server")
    problems, found = [], []
    for name in spec["arms"]:
        if name == COSINE:
            declared = meta_of(live).get(run_evals.RANKER_KEY)
            matches = [live] if declared in (None, COSINE) else []
            if not matches:
                problems.append(f"arm {name}: the live agent {agent} runs the {declared} ranker, and the cosine arm is the live "
                                f"agent (no arm)")
        else:
            matches = [a for a in by_agent.values()
                       if meta_of(a).get("eval_of") == agent and meta_of(a).get(run_evals.RANKER_KEY) == name]
            if len(matches) != 1:
                problems.append(f"arm {name}: {len(matches)} agents are {agent}'s eval-only arms with retrieve_first_ranker "
                                f"{name} ({', '.join(sorted(a['agent_id'] for a in matches)) or 'none'}): there must be exactly one")
        if len(matches) == 1:
            found.append((name, matches[0]))
    if problems:
        raise Refused("\n".join(problems))
    arms = []
    for name, listed in found:
        arm = None
        if listed is not live:
            arm = meta_of(listed).get("eval_arm") or listed["agent_id"].removeprefix(f"{agent}-eval-")
            if listed["agent_id"] != f"{agent}-eval-{arm}":
                raise Refused(f"arm {name}: {listed['agent_id']} says it is the arm {arm!r}, which is {agent}-eval-{arm}")
            run_evals.arm_agent(by_agent, agent, arm)          # its checks: eval_of, eval_arm and the record hash
        arms.append({"name": name, "ranker": name, "agent": listed["agent_id"], "arm": arm,
                     "eval_record_hash": meta_of(listed).get("eval_record_hash"), "model": meta_of(listed).get("model")})
    if len({a["agent"] for a in arms}) != len(arms):
        raise Refused("two arms of the spec are one agent: " + ", ".join(a["agent"] for a in arms))
    hashes = {a["eval_record_hash"] for a in arms}
    if len(hashes) != 1 or None in hashes:
        raise Refused("the arms' agents do not share one eval_record_hash (" + ", ".join(
            f"{a['agent']}: {(a['eval_record_hash'] or 'none')[:12]}" for a in arms) + "): their records differ by more than the ranker")
    if len({a["model"] for a in arms}) != 1:
        raise Refused("the arms' agents do not answer on one model (" + ", ".join(f"{a['agent']}: {a['model']}" for a in arms) + ")")
    return arms


# ---- the order ----

def trial_order(questions, arms, passes, seed):
    """`[(pass, question, arm)]` in the order the trials are started: for each pass, the questions (sorted) shuffled by
    `random.Random(f"{seed}:{p}")` and, for each question, the arms shuffled by the same generator."""
    order = []
    for p in range(1, passes + 1):
        rng = random.Random(f"{seed}:{p}")
        shuffled = sorted(questions)
        rng.shuffle(shuffled)
        for question in shuffled:
            names = list(arms)
            rng.shuffle(names)
            order += [(p, question, name) for name in names]
    return order


class Unbounded:
    """The semaphore a prepared arm gets: the study's scheduler bounds the trials in flight, so the run does not."""

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


async def schedule(order, work, concurrency, halted=lambda: False, records=None):
    """Start `work(trial)` for each trial of `order`, in order, with at most `concurrency` in flight. The next trial is started
    only when the one before it has started and a place is free, and not at all once `halted()`. Returns, in start order,
    `{trial, index, started, ended, outcome, error}` of the trials started (`outcome` is what `work` returned; `error` what it
    raised, when it raised an Exception: a trial that fails that way is the end of the session, in `failed`). `records` is the
    list the trials' records are put in as they start, for a caller that must have them if this is cancelled."""
    free = asyncio.Semaphore(concurrency)
    records = [] if records is None else records
    tasks, failed = [], []

    async def trial(index, item, begun):
        record = {"index": index, "trial": item, "started": stamp_of(now()), "ended": None, "outcome": None, "error": None}
        records.append(record)
        begun.set()
        try:
            record["outcome"] = await work(item)
        except Exception as error:      # noqa: BLE001 - a trial that raised is recorded, and ends the session
            record["error"] = f"{type(error).__name__}: {error}"[:500]
            failed.append(record)
        finally:
            record["ended"] = stamp_of(now())
            free.release()

    for index, item in enumerate(order):
        await free.acquire()
        if failed or halted():
            free.release()
            break
        begun = asyncio.Event()
        tasks.append(asyncio.create_task(trial(index, item, begun)))
        await begun.wait()
    await asyncio.gather(*tasks)
    return sorted(records, key=lambda r: r["index"])


class ModelWatch:
    """The answered model id of each trial: the first one seen is the one every other must be. A trial with none (it errored,
    or the server says no) is not a change."""

    def __init__(self):
        self.first, self.changed = None, None

    def see(self, label, models):
        models = tuple(sorted(models or ()))
        if not models:
            return
        if self.first is None:
            self.first = models
        elif models != self.first and self.changed is None:
            self.changed = {"trial": label, "expected": list(self.first), "answered": list(models)}


# The runner's own connection to the server failing, not the arm: the request could not reach the server, or its stream was
# cut before the run ended (httpx's names for those). Such a trial is not an answer the arm gave, so the first one halts the
# session as `failed`, which is repeated whole (--repeat-unfinished on held-out). A refusal, a timeout or an error event the
# server sends stays the arm's result (right 0), as the spec's rules say. Held-out session heldout-20261209T133743Z was lost
# this way: the port-forward to the server died and 462 of 585 trials were recorded as errors in a session marked finished.
LOST_CONNECTION = ("ConnectError", "ConnectTimeout", "RemoteProtocolError", "ReadError", "WriteError")


class ConnectionWatch:
    """The first trial whose request lost the connection to the server (`LOST_CONNECTION`): the session halts on it."""

    def __init__(self):
        self.lost = None

    def see(self, label, done):
        error = str(done.get("error") or "")
        if self.lost is None and done.get("status") == "error" and error.split(":", 1)[0] in LOST_CONNECTION:
            self.lost = {"trial": label, "error": error[:300]}


# ---- the held-out gate and its ledger ----

def unfilled(value, path=""):
    """The dotted paths of every `None` in `value` (a part of the spec): what the freeze commit has not filled in."""
    if value is None:
        return [path]
    items = value.items() if isinstance(value, dict) else enumerate(value) if isinstance(value, list) else ()
    return [p for key, item in items for p in unfilled(item, f"{path}.{key}" if path else str(key))]


def heldout_problems(spec, manifest, *, args, arms=None, info=None, current=None, checkout=None):
    """Every reason a held-out session of the spec may not run, as sentences (none when it may): the spec is frozen and
    everything the freeze block names is filled in and equal to what is here (the dataset, the corpus snapshots, the commit
    and a clean tree, each ranker's settings, the candidate pool, the budget), and, once `arms` and the server's `info` are known,
    the server runs that commit and the arms' agents have the frozen record hash. `args` carries the flags; `current` is
    `ranker_settings(spec, args)` and `checkout` is `checkout_facts()`, read here when None."""
    problems, freeze = [], spec["freeze"]
    if spec.get("status") != "frozen":
        problems.append(f"the spec's status is {spec.get('status')!r}, not 'frozen' (the freeze commit comes before the held-out session)")
    if not args.heldout:
        problems.append("a held-out session needs --heldout as well as --split heldout")
    if args.langfuse or args.public:
        problems.append("a held-out session is never pushed to Langfuse or made public (drop --langfuse and --public)")
    if args.seed is not None:
        problems.append("the held-out question order is seeded by the spec's freeze.seeds.question_order, not --seed")
    if args.passes is not None and args.passes != spec["runs"]["per_arm"]:
        problems.append(f"the held-out session has exactly the spec's {spec['runs']['per_arm']} passes (--passes {args.passes})")
    nulls = [*unfilled(freeze, "freeze"), *unfilled(spec["arms"], "arms"),
             *(["same_for_all_arms.candidate_pool"] if (spec.get("same_for_all_arms") or {}).get("candidate_pool", 0) is None else [])]
    problems += [f"the spec still has {path} unfilled (null): the freeze commit fills it" for path in nulls]
    for key, kind in (("dataset_sha256", HEX), ("corpus_snapshot_files_sha256", HEX), ("corpus_content_sha256", HEX), ("harness_sha", SHA),
                      ("agent_record_hash", None)):
        value = freeze.get(key)
        if value is not None and (not isinstance(value, str) or (kind and not kind.fullmatch(value)) or not value):
            problems.append(f"freeze.{key} is not {'a hex digest' if kind else 'a string'}: {value!r}")
    cost = freeze.get("estimated_cost_usd")
    if not isinstance(cost, int | float) or isinstance(cost, bool) or cost < 0:
        problems.append(f"freeze.estimated_cost_usd is not a number of dollars: {str(cost)[:40]!r}")
    seed = (freeze.get("seeds") or {}).get("question_order")
    if seed is not None and (isinstance(seed, bool) or not isinstance(seed, int | str) or seed == ""):
        problems.append(f"freeze.seeds.question_order is not a number or a string: {seed!r}")
    # what is here against what was frozen
    if freeze.get("dataset_sha256") not in (None, manifest.get("examples_sha256")):
        problems.append(f"freeze.dataset_sha256 {str(freeze['dataset_sha256'])[:12]} is not the manifest's examples_sha256 "
                        f"{str(manifest.get('examples_sha256'))[:12]}")
    if examples_sha256(spec["dataset"]["name"]) != manifest.get("examples_sha256"):
        problems.append("the dataset's examples file is not the one its manifest's examples_sha256 names")
    try:
        files = snapshot_files_sha256(manifest)
        problems += snapshot_problems(manifest)
        content = snapshot_content_sha256(manifest)
    except (OSError, ValueError, KeyError) as error:
        files = content = None
        problems.append(f"the corpus snapshots cannot be read ({type(error).__name__}: {error})")
    if freeze.get("corpus_snapshot_files_sha256") not in (None, files):
        problems.append(f"freeze.corpus_snapshot_files_sha256 {str(freeze['corpus_snapshot_files_sha256'])[:12]} is not the "
                        f"snapshots' {str(files)[:12]}")
    if freeze.get("corpus_content_sha256") not in (None, content):
        problems.append(f"freeze.corpus_content_sha256 {str(freeze['corpus_content_sha256'])[:12]} is not the snapshots' content "
                        f"{str(content)[:12]}")
    images = {image for *_, image in snapshots_of(manifest)}
    if freeze.get("corpus_image") not in (None, *images) or len(images) != 1:
        problems.append(f"freeze.corpus_image is not the one image the dataset's snapshots name ({', '.join(sorted(map(str, images)))})")
    head, dirty = checkout or checkout_facts()
    frozen = freeze.get("harness_sha")
    if frozen is not None and head != frozen:
        # The freeze commit holds the sha of the commit before it, so HEAD may be the frozen commit or a commit on top of it
        # that changes nothing but the spec: the code that runs is the frozen code.
        changed = changed_between(frozen) if head else None
        spec_file = _relative(args.spec)
        if changed is None:
            problems.append(f"freeze.harness_sha {frozen[:12]} is neither this checkout's HEAD {(head or 'unknown')[:12]} nor a commit before it")
        elif set(changed) - {spec_file}:
            problems.append(f"freeze.harness_sha {frozen[:12]} is not this checkout's HEAD {head[:12]}, and more than the spec "
                            f"changed since it ({', '.join(sorted(set(changed) - {spec_file})[:5])})")
    if dirty is None:
        problems.append("this checkout's git state cannot be read")
    elif dirty:
        problems.append(f"the working tree has uncommitted changes to tracked files ({', '.join(dirty[:5])}): commit them, or run from the frozen commit")
    current = current or ranker_settings(spec, args)
    frozen_settings = freeze.get("ranker_settings") or {}
    for name in spec["arms"]:
        value = frozen_settings.get(name)
        if value is None:
            continue
        sha = value.get("sha256") if isinstance(value, dict) else value
        if sha != current[name]["sha256"]:
            problems.append(f"freeze.ranker_settings.{name} {str(sha)[:12]} is not the {name} settings' hash here "
                            f"{current[name]['sha256'][:12]} (a ranker's constant, kernel, model or the candidate pool changed)")
        elif isinstance(value, dict) and value.get("settings") not in (None, current[name]["settings"]):
            problems.append(f"freeze.ranker_settings.{name}.settings are not the settings the hash was made of")
    arm_values = spec["arms"]
    if (arm_values.get("euler_frenet") or {}).get("settings_sha256") not in (None, (current.get("euler_frenet") or {}).get("sha256")):
        problems.append("arms.euler_frenet.settings_sha256 is not the kernel settings' hash here")
    rerank = (current.get("rerank") or {}).get("settings", {})
    if (arm_values.get("rerank") or {}).get("model") not in (None, rerank.get("rerank_model")):
        problems.append("arms.rerank.model is not the cross-encoder the settings name")
    if (arm_values.get("rerank") or {}).get("served") not in (None, rerank.get("served")):
        problems.append("arms.rerank.served is not what the rerank endpoint reports for the model now")
    pool = code_candidate_pool()
    for where, value in (("freeze.candidate_pool", freeze.get("candidate_pool")),
                         ("same_for_all_arms.candidate_pool", (spec.get("same_for_all_arms") or {}).get("candidate_pool"))):
        if value is not None and value != pool:
            problems.append(f"{where} {value} is not the candidate pool in the code ({pool}: retrieve-first's per_mount)")
    budget = {k: v for k, v in (freeze.get("budget") or {}).items() if k != "per"}
    if budget != code_budget():
        problems.append(f"freeze.budget {budget} is not retrieve-first's budget in the code {code_budget()}")
    # what the server runs
    if arms is not None:
        revision = ((info or {}).get("host") or {}).get("revision_id") or ""
        if frozen is not None and revision[:12] not in {frozen[:12], (head or "?")[:12]}:
            problems.append(f"the server runs revision {revision[:12] or 'unknown'}, not the frozen {frozen[:12]} "
                            f"(nor this checkout's HEAD {(head or 'unknown')[:12]}, which differs from it by the spec alone)")
        shared = {a["eval_record_hash"] for a in arms}
        if freeze.get("agent_record_hash") not in (None, *shared):
            problems.append(f"freeze.agent_record_hash {freeze['agent_record_hash'][:12]} is not the arms' eval_record_hash "
                            f"{', '.join(sorted(h[:12] for h in shared if h))}")
    return problems


def ledger_entries(path=None):
    path = Path(path or evalkit.heldout_ledger())
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def ledger_states(entries, spec_id, dataset_sha):
    """`{session: last status}` of the ledger's sessions of this spec and dataset hash, at any revision: a re-freeze at a new
    commit does not make the held-out split new."""
    states = {}
    for entry in entries:
        if (entry.get("spec"), entry.get("dataset_sha256")) == (spec_id, dataset_sha):
            states[entry["session"]] = entry["status"]
    return states


def ledger_check(entries, spec_id, dataset_sha, repeat_unfinished=False):
    """The sessions this one repeats (those the ledger holds as `started` or `failed` only). A Refused when the ledger has a
    `finished` or `stopped` one for the spec and the dataset hash, whatever the revision, or an unfinished one and
    `repeat_unfinished` is not set."""
    states = ledger_states(entries, spec_id, dataset_sha)
    done = sorted(s for s, status in states.items() if status in (FINISHED, STOPPED))
    if done:
        raise Refused(f"the held-out split was run once already for {spec_id} on dataset {dataset_sha[:12]} "
                      f"(session {', '.join(done)}: {states[done[0]]}): a second held-out run is refused, at any revision")
    open_ = sorted(s for s, status in states.items() if status in (STARTED, FAILED))
    if open_ and not repeat_unfinished:
        raise Refused(f"the ledger holds a held-out session of {spec_id} on dataset {dataset_sha[:12]} that did not finish "
                      f"({', '.join(open_)}); a run that did not finish is repeated whole: give --repeat-unfinished to repeat it")
    return open_


def ledger_append(entry, path=None):
    path = Path(path or evalkit.heldout_ledger())
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, ensure_ascii=False, sort_keys=True) + "\n")
        handle.flush()
        os.fsync(handle.fileno())


# ---- freeze values ----

def freeze_values(spec, args=None):
    """The freeze block's values this checkout can compute, as a dict that dumps to the YAML to paste: the dataset hash, the
    snapshots' `files` hash and content hash, the commit, each ranker's settings and hash, the candidate pool and the budget."""
    manifest = manifest_of(spec["dataset"]["name"])
    settings = ranker_settings(spec, args)
    head, dirty = checkout_facts()
    return {"freeze": {"dataset_sha256": manifest.get("examples_sha256"),
                       "corpus_snapshot_files_sha256": snapshot_files_sha256(manifest),
                       "corpus_content_sha256": snapshot_content_sha256(manifest),
                       "harness_sha": head,
                       "ranker_settings": settings,
                       "candidate_pool": code_candidate_pool(),
                       "budget": {**code_budget(), "per": (spec["freeze"].get("budget") or {}).get("per", "mount")}},
            "same_for_all_arms": {"candidate_pool": code_candidate_pool()},
            "arms": {**({"rerank": {"model": settings["rerank"]["settings"]["rerank_model"],
                                    "served": settings["rerank"]["settings"]["served"]}} if "rerank" in settings else {}),
                     **({"euler_frenet": {"settings": settings["euler_frenet"]["settings"],
                                          "settings_sha256": settings["euler_frenet"]["sha256"]}} if "euler_frenet" in settings else {})},
            "_checkout": {"head": head, "dirty": dirty, "examples_file_matches_manifest":
                          examples_sha256(spec["dataset"]["name"]) == manifest.get("examples_sha256")}}


class NoAliases(yaml.SafeDumper):
    """A YAML dumper that repeats a value that appears twice, where the default writes an anchor and an alias."""

    def ignore_aliases(self, data):
        return True


def print_freeze_values(spec, args=None, out=print):
    found = freeze_values(spec, args)
    check = found.pop("_checkout")
    out("# Values this checkout computes for the freeze commit (paste them into the spec; `status: frozen` goes with them).")
    out("# harness_sha is the commit the code is at: the freeze commit that holds these values may change the spec and nothing else.")
    out(f"# checkout {check['head']}" + (", git state unreadable: harness_sha is null" if check["head"] is None else
                                       f", UNCOMMITTED CHANGES to {', '.join(check['dirty'][:5])}" if check["dirty"] else ", tree clean")
        + ("" if check["examples_file_matches_manifest"] else "; the examples file is NOT the one the manifest hashes"))
    out(yaml.dump(found, Dumper=NoAliases, sort_keys=False, default_flow_style=False, width=120).rstrip())
    out("# Not computed here: freeze.agent_record_hash (--dry-run prints the arms' eval_record_hash), freeze.seeds.question_order,")
    out("# freeze.estimated_cost_usd (a number of dollars; the draft's text is a placeholder).")


# ---- the session ----

def judge_names_of(spec):
    """The judges the spec names (`freeze.judge_versions`) that are in evals/judges/."""
    return [name for name in (spec["freeze"].get("judge_versions") or {}) if (evalkit.EVALS / "judges" / f"{name}.py").is_file()]


def arguments(args, spec):
    """`run_evals`'s arguments for the study's dataset and split, with what the command line gave."""
    base = run_evals.parser().parse_args([spec["dataset"]["name"]])
    base.split, base.heldout, base.server, base.out, base.concurrency = args.split, args.heldout, args.server, str(args.out), args.concurrency
    base.judge, base.judges = args.judge, ",".join(judge_names_of(spec)) or None
    for name in ("embed_url", "docs_corpus", "notes", "traces", "revision"):
        setattr(base, name, getattr(args, name))
    base.rerank_url = rerank_url_of(args)
    if args.corpus:
        base.corpus = args.corpus
    base.langfuse = base.public = False         # the study pushes once it is over, and never reads the served retrieval back
    return base


async def run_session(args, client=None, *, retrievals=None, judges=None, langfuse=None):
    """Run the study. Returns `(session, path)`; the session's `status` is `finished`, `stopped` or `failed`, and a Refused
    (SystemExit) says why nothing ran. With `--dry-run` it returns `(what would run, None)` and runs nothing. `retrievals`
    (`{ranker: retrieval}`), `judges` and `langfuse` (an httpx.Client for the pushes) are given by tests."""
    spec, spec_sha = load_spec(args.spec)
    heldout = args.split == "heldout"
    if spec["status"] == "superseded":
        raise Refused(f"the spec {spec['id']} is superseded by {spec.get('superseded_by')}: run that one")
    if heldout and not args.heldout:
        raise Refused("the held-out split runs only with --heldout: it is for the release gate, and nothing is tuned on it")
    if args.heldout and not heldout:
        raise Refused("--heldout goes with --split heldout")
    if args.public and not args.langfuse:
        raise Refused("--public goes with --langfuse on a dev session")
    if heldout and (args.langfuse or args.public):
        raise Refused("a held-out session is never pushed to Langfuse or made public")
    if heldout and args.seed is not None:
        raise Refused("the held-out question order is seeded by the spec's freeze.seeds.question_order, not --seed")
    name = spec["dataset"]["name"]
    manifest, rows = evalkit.dataset(name)
    if manifest.get("version") != spec["dataset"]["version"]:
        raise Refused(f"the spec is for {name} version {spec['dataset']['version']}, the checkout's is {manifest.get('version')}")
    split = [r for r in rows if r["split"] == args.split]
    counts = {kind: sum(r["kind"] == kind for r in split) for kind in spec["dataset"]["kinds"]}
    if counts != spec["dataset"]["counts"][args.split] or len(split) != sum(counts.values()):
        raise Refused(f"the {args.split} split has {counts} questions per kind, the spec registered {spec['dataset']['counts'][args.split]}")
    seed = (spec["freeze"].get("seeds") or {}).get("question_order") if heldout else (SEED if args.seed is None else args.seed)
    passes = args.passes if args.passes is not None else spec["runs"]["per_arm"]
    problems = None
    if heldout:
        problems = heldout_problems(spec, manifest, args=args)
        if problems and not args.dry_run:
            raise Refused("the held-out session is refused:\n  " + "\n  ".join(problems))
    corpus_issues, served_start = check_corpus(spec, manifest)       # dev as well as held-out: what is measured is what is served
    if corpus_issues and not args.dry_run:
        raise Refused("the served corpus is not the spec's:\n  " + "\n  ".join(corpus_issues))
    own = client is None
    client = client or httpx.AsyncClient()
    try:
        server = args.server.rstrip("/")
        by_agent = {a["agent_id"]: a for a in (await client.post(f"{server}/agents/search", json={"limit": 200}, timeout=30)).json()}
        try:
            info = (await client.get(f"{server}/info", timeout=15)).json()
        except (httpx.HTTPError, ValueError):
            info = {}
        arms = resolve_arms(by_agent, spec)
        if heldout:
            problems = heldout_problems(spec, manifest, args=args, arms=arms, info=info)
            try:
                ledger_check(ledger_entries(), spec["id"], manifest["examples_sha256"], args.repeat_unfinished)
            except Refused as refused:
                problems.append(str(refused))
            if problems and not args.dry_run:
                raise Refused("the held-out session is refused:\n  " + "\n  ".join(problems))
        order = trial_order(sorted(r["id"] for r in split), [a["name"] for a in arms], passes, seed)
        if args.dry_run:
            return dry_run(args, spec, arms, info, order, split, seed, passes, problems, corpus_issues, served_start), None
        return await _session(args, spec, spec_sha, manifest, arms, info, order, split, seed, passes, client, retrievals, judges, langfuse,
                              served_start)
    finally:
        if own:
            await client.aclose()


def dry_run(args, spec, arms, info, order, split, seed, passes, problems=None, corpus_issues=(), served=None, out=print):
    """Print what a session would do, and run nothing; returns the same facts."""
    revision = ((info or {}).get("host") or {}).get("revision_id") or "unknown"
    out(f"{spec['id']} ({spec['status']}) on {args.split}: {len(split)} questions, {passes} passes, {len(arms)} arms, seed {seed}")
    for a in arms:
        out(f"  arm {a['name']:13} agent {a['agent']:28} ranker {a['ranker']:13} eval_record_hash {a['eval_record_hash']} model {a['model']}")
    out(f"  server revision {revision[:12]}, checkout {evalkit.checkout_revision()}")
    out(f"  {len(order)} trials ({passes} passes x {len(split)} questions x {len(arms)} arms): {len(order)} answers by "
        f"{(spec.get('same_for_all_arms') or {}).get('answer_model', {}).get('model', 'the answer model')}")
    out(f"  served corpus: {(served or {}).get('image') or 'unknown'} (Job {SERVED_JOB} complete: {(served or {}).get('complete')}), content "
        f"{str((served or {}).get('content_sha256'))[:12]}; the spec pins content {str(pinned_content(spec))[:12]} (snapshots of "
        f"{pinned_image(spec)}): " + ("the same" if not corpus_issues else f"{len(corpus_issues)} not met:"))
    for line in corpus_issues:
        out(f"    - {line}")
    if problems is not None:
        out("  held-out gate: " + ("every check passes" if not problems else f"{len(problems)} not met:"))
        for line in problems:
            out(f"    - {line}")
    for n, (p, question, arm) in enumerate(order, 1):
        out(f"  {n:4} pass {p} {arm:13} {question}")
    return {"trials": len(order), "answers": len(order), "arms": arms, "problems": [*(problems or []), *corpus_issues]}


async def _session(args, spec, spec_sha, manifest, arms, info, order, split, seed, passes, client, retrievals, judges, langfuse, served_start):
    heldout = args.split == "heldout"
    started = now()
    session_id = f"{args.split}-{evalkit.utc(started)}"
    out = Path(args.out)
    folder = out / "studies" / spec["id"] / session_id
    revision = spec["freeze"]["harness_sha"] if heldout else evalkit.checkout_revision()
    repeats = ledger_check(ledger_entries(), spec["id"], manifest["examples_sha256"], args.repeat_unfinished) if heldout else []
    base = arguments(args, spec)
    run_evals.use_snapshots(base, manifest)
    if judges is None:
        judges = evalkit.functions("judges", judge_names_of(spec)) if args.judge else {}
    if retrievals is None:
        retrievals = run_evals.build_retrievals(base, [a["ranker"] for a in arms])
    prepared = {}
    for a in arms:
        if getattr(retrievals[a["ranker"]], "ranker", a["ranker"]) != a["ranker"]:
            raise Refused(f"the retrieval given for {a['name']} orders by {retrievals[a['ranker']].ranker}, not {a['ranker']}")
        arm_args = copy.copy(base)
        arm_args.arm = a["arm"]
        prepared[a["name"]] = await run_evals.prepare(arm_args, client, retrieval=retrievals[a["ranker"]], judges=judges,
                                                      semaphore=Unbounded(), say=lambda line: None, tolerant=True)
    picked = next(iter(prepared.values())).picked
    if len(picked) != len(split) or any([r["id"] for r in p.picked] != [r["id"] for r in picked] for p in prepared.values()):
        raise Refused("the arms do not all run every question of the split: "
                      + str({n: p.skipped for n, p in prepared.items() if p.skipped}))
    by_id = {r["id"]: (i, r) for i, r in enumerate(picked)}
    session = {"study": spec["id"], "session": session_id, "spec": {"path": _relative(args.spec), "sha256": spec_sha},
               "freeze": spec["freeze"], "split": args.split, "seed": seed, "passes": passes, "concurrency": args.concurrency,
               "dataset": {"name": spec["dataset"]["name"], "version": manifest["version"], "sha256": manifest["examples_sha256"]},
               "started": stamp_of(started), "ended": None, "status": "running", "stop_reason": None,
               "checkout_revision": evalkit.checkout_revision(),
               "server": {"url": args.server, "revision": ((info or {}).get("host") or {}).get("revision_id"),
                          "info": {k: info[k] for k in ("version", "host") if k in (info or {})}},
               "arms": arms, "eval_record_hash": arms[0]["eval_record_hash"], "judges": sorted(judges),
               "planned": [list(t) for t in order], "trials": [], "not_started": len(order), "answered_models": [], "results": {},
               "served_corpus": {"pinned": pinned_image(spec), "content_sha256": pinned_content(spec), "start": served_start, "end": None},
               "rerank_endpoint": rerank_endpoint(args) if "rerank" in spec["arms"] else None,
               "results_root": str(out.resolve()), "repeats": repeats, "langfuse": None}
    write_session(folder, session)
    entry = {"spec": spec["id"], "spec_sha256": spec_sha, "dataset_sha256": manifest["examples_sha256"], "revision": revision,
             "started": evalkit.iso(started), "session": session_id}
    if heldout:                                     # before the first trial: a session that dies is on the ledger as started
        ledger_append({**entry, "status": STARTED, **({"repeats": repeats} if repeats else {})})
    watch, lost, done_by_trial, records, status = ModelWatch(), ConnectionWatch(), {}, [], FAILED
    kept = folder / "trials.jsonl"                  # every finished trial's record as it finishes, whatever happens after

    async def work(item):
        p, question, arm = item
        done = await prepared[arm].one(by_id[question][1])
        done_by_trial[item] = done
        with kept.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps({"trial": list(item), "record": done}, ensure_ascii=False) + "\n")
        watch.see(f"pass {p} {arm} {question}", done.get("models"))
        lost.see(f"pass {p} {arm} {question}", done)
        grade = (done.get("scores") or {}).get("answer_graded") or {}
        print(f"[{len(done_by_trial):>3}/{len(order)}] pass {p} {arm:13} {question:44} {done.get('status', '?'):8} "
              f"graded={'-' if grade.get('score') is None else format(grade['score'], '.1f')} "
              f"{','.join(done.get('models') or []) or 'no model id'}", flush=True)
        return done

    try:
        await schedule(order, work, args.concurrency, halted=lambda: watch.changed is not None or lost.lost is not None,
                       records=records)
        failed = next((r["error"] for r in records if r["error"]), None)
        status = FAILED if failed or lost.lost else STOPPED if watch.changed else FINISHED
        session["stop_reason"] = failed or (lost.lost and {"connection to the server lost": lost.lost}) or (
            watch.changed and {"answered model changed": watch.changed})
        moved, session["served_corpus"]["end"] = check_corpus(spec, manifest)       # the same corpus at the end as at the start
        if moved:
            status = STOPPED if status == FINISHED else status
            session["stop_reason"] = session["stop_reason"] or {"served corpus changed": moved}
    finally:
        ended = now()
        records.sort(key=lambda r: r["index"])
        session.update(status=status, ended=stamp_of(ended), not_started=len(order) - len(records),
                       trials=[trial_record(r, done_by_trial.get(r["trial"])) for r in records],
                       answered_models=sorted({m for d in done_by_trial.values() for m in d.get("models") or []}))
        if heldout:
            ledger_append({**entry, "status": status, "ended": evalkit.iso(ended)})
        session["results"] = write_results(args, prepared, done_by_trial, by_id, session)
        write_session(folder, session)
    if not session["answered_models"]:
        print("no trial recorded an answered model id: the server's messages carry no response_metadata.model_name", flush=True)
    if args.langfuse:
        session["langfuse"] = push_results(session, langfuse, args.public)
        write_session(folder, session)
    print(f"session {session_id}: {status}" + (f" ({json.dumps(session['stop_reason'])})" if session["stop_reason"] else "")
          + f", {len(session['trials'])} of {len(order)} trials started: {folder / 'session.json'}", flush=True)
    return session, folder / "session.json"


def _relative(path):
    path = Path(path).resolve()
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)


def trial_record(record, done):
    """One trial as the session records it: where it was in the order, when it started and ended, how it ended, the model
    that answered and the run."""
    p, question, arm = record["trial"]
    done = done or {}
    return {"n": record["index"] + 1, "pass": p, "question": question, "arm": arm, "agent": done.get("agent_id"),
            "started": record["started"], "ended": record["ended"],
            "status": done.get("status") or ("failed" if record["error"] else None), "models": done.get("models") or [],
            "run_id": done.get("run_id"), "thread_id": done.get("thread_id"), "error": record["error"] or done.get("error")}


def write_session(folder, session):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "session.json").write_text(json.dumps(session, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def write_results(args, prepared, done_by_trial, by_id, session):
    """One result file per arm and pass that has a finished trial (`run_evals.write_result`): `{arm: {pass: path relative
    to --out}}`. A pass that lacks a question is `partial`, so evidence.py publishes nothing from it. The file's date is when
    the arm's pass ended (a second later when an earlier file of the arm has that date: the date names the run in Langfuse)."""
    results, used, out = {}, set(), Path(args.out)
    for name, run in prepared.items():
        for p in range(1, session["passes"] + 1):
            mine = sorted(((by_id[q][0], done) for (pp, q, a), done in done_by_trial.items() if pp == p and a == name),
                          key=lambda pair: pair[0])
            if not mine:
                continue
            ends = [t["ended"] for t in session["trials"] if t["arm"] == name and t["pass"] == p and t["ended"]]
            when = datetime.strptime(max(ends), "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=UTC)
            while (name, evalkit.iso(when)) in used:
                when = datetime.fromtimestamp(when.timestamp() + 1, UTC)
            used.add((name, evalkit.iso(when)))
            study = {"id": session["study"], "session": session["session"], "arm": name, "pass": p, "passes": session["passes"],
                     "seed": session["seed"], "spec_sha256": session["spec"]["sha256"], "status": session["status"]}
            _, path = run_evals.write_result(run, [done for _, done in mine], now=when, stamp=f"{evalkit.utc(when)}-p{p}",
                                             extra={"study": study, "concurrency": session["concurrency"]},
                                             say=lambda line: None)
            results.setdefault(name, {})[str(p)] = str(path.relative_to(out))
    return results


def push_results(session, client, public):
    """Push every result file of a dev session (`langfuse_push.push`): `{file: its record, or why it was not pushed}`."""
    import langfuse_push

    pushed, root = {}, Path(session["results_root"])
    for passes in session["results"].values():
        for relative in passes.values():
            try:
                pushed[relative] = langfuse_push.push(root / relative, client=client, public=public, say=lambda line: None)
            except SystemExit as stop:
                pushed[relative] = {"failed": str(stop.code)}
                print(f"not pushed to Langfuse: {relative}: {stop.code}", file=sys.stderr)
    return pushed


# ---- the command line ----

def parser():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("spec", help="the study's pre-registration (evals/experiments/<id>.yaml)")
    p.add_argument("--split", choices=evalkit.SPLITS, default="dev")
    p.add_argument("--heldout", action="store_true", help="confirm the held-out session (with --split heldout)")
    p.add_argument("--passes", type=int, help="passes of the split per arm (default: the spec's runs.per_arm)")
    p.add_argument("--seed", type=int, help="the question order's seed on dev (default 20261208; the held-out split uses the spec's)")
    p.add_argument("--langfuse", action="store_true", help="push each result file to Langfuse when the session is over (dev only)")
    p.add_argument("--public", action="store_true", help="with --langfuse: mark each linked trace public (dev only)")
    p.add_argument("--judge", action="store_true", help="also run the spec's judges (freeze.judge_versions)")
    p.add_argument("--concurrency", type=int, default=2, help="trials in flight at once (default 2)")
    p.add_argument("--server", default=os.environ.get("HARNESS_AGENT_SERVER", "http://agent-server.harness.internal:2026"))
    p.add_argument("--out", type=Path, default=evalkit.RESULTS, help="where results and sessions go (default var/evals)")
    p.add_argument("--dry-run", action="store_true", help="resolve the arms and print the order and the counts; run nothing")
    p.add_argument("--freeze-values", action="store_true", help="print the freeze block's computable values as YAML and exit")
    p.add_argument("--repeat-unfinished", action="store_true",
                   help="held-out: repeat a session the ledger holds as started or failed only (a run that did not finish is repeated whole)")
    p.add_argument("--corpus", help="the notes corpus (default: the dataset's snapshot)")
    p.add_argument("--docs-corpus", help="the projects' docs corpus (default: the dataset's snapshot)")
    p.add_argument("--embed-url", help="the embedding model's OpenAI-compatible base URL (default HARNESS_EMBED_URL)")
    p.add_argument("--rerank-url", help=f"the rerank server's base URL, whose /v1/models says what the cross-encoder is (default "
                                        f"HARNESS_RERANK_URL, else {RERANK_URL})")
    p.add_argument("--notes", nargs="*", help="the agent's notes, as the deployment has them (default: its seeded profile)")
    p.add_argument("--traces", help="a folder of the server's trace files, merged in by run id")
    p.add_argument("--revision", help="the harness revision the server runs (default: its /info)")
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        if args.freeze_values:
            print_freeze_values(load_spec(args.spec)[0], args)
            return 0
        session, _ = asyncio.run(run_session(args))
    except SystemExit as stop:
        if stop.code not in (None, 0):
            print(stop.code, file=sys.stderr)
            return 2
        return 0
    if args.dry_run:
        return 2 if session["problems"] else 0
    return EXIT[session["status"]]


if __name__ == "__main__":
    sys.exit(main())
