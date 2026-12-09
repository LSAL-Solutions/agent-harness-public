"""What scripts/run_evals.py, calibrate_judge.py and evidence.py share: the datasets, the evaluators and judges as
functions, and the results files under var/evals/.

    var/evals/<dataset>@<version>/<split>/<utc>-<revision>.json              the live agent
    var/evals/<dataset>@<version>/<split>/<utc>-<revision>-<arm>.json        an arm: an eval-only sibling agent
    var/evals/<dataset>@<version>/<split>/<utc>-<revision>[-<arm>]-<ranker>.json   a retrieve-first ranker other than cosine

A result file is the runner's record of one run of a dataset's split: `dataset`, `dataset_version`, `split`, `date`,
`revision`, `arm` ("live" for the agent itself), `ranker` (the retrieve-first ranker; cosine when absent), `partial`,
`summary` (n, each evaluator's n, mean and pass count, the latency, time to first token, retrieval time and token
distributions, models) and `examples` (each example's record and its `scores`). Standard library only.
"""

import importlib.util
import json
import os
import re
import statistics
import subprocess
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVALS = ROOT / "evals"
RESULTS = ROOT / "var" / "evals"
SPLITS = ("dev", "heldout")
HELDOUT_LEDGER = "/home/leoc619/agent_harness/var/evals/heldout-ledger.jsonl"   # the canonical checkout's: one durable file
MEASURES = ("latency_s", "ttft_s", "model_ttft_s", "model_s", "retrieval_s", "server_duration_s", "input_tokens",
            "output_tokens")    # the summary's distributions
PASS_AT = 1.0       # an example passes an evaluator with a perfect score: every group met, every number stated, every call right


def load_file(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def dataset(name, root=EVALS):
    """`(manifest, rows)` of evals/datasets/<name>/. Raises SystemExit for a dataset that isn't there."""
    folder = Path(root) / "datasets" / name
    if not (folder / "manifest.json").is_file():
        known = sorted(p.name for p in (Path(root) / "datasets").iterdir() if (p / "manifest.json").is_file())
        raise SystemExit(f"no dataset {name!r}: they are {', '.join(known)}")
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    rows = [json.loads(line) for line in (folder / "examples.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    return manifest, rows


def functions(kind, names, root=EVALS):
    """`{name: module}` of evals/<kind>/<name>.py (`kind` is "evaluators" or "judges"): the modules, whose `perform_eval`
    scores a run."""
    out = {}
    for name in names:
        path = Path(root) / kind / f"{name}.py"
        if not path.is_file():
            raise SystemExit(f"no {kind[:-1]} {name!r} in evals/{kind}/")
        out[name] = load_file(path, f"eval_{kind}_{name}")
    return out


def score(module, record, example):
    """One evaluator's result for one record: `{score, comment, extra?}`. An evaluator that raises scores nothing, and says so."""
    try:
        found = module.perform_eval(record, example)
    except Exception as error:          # noqa: BLE001 - a broken evaluator is a result for that example, not the run's end
        return {"score": None, "comment": f"the evaluator raised {type(error).__name__}: {error}"[:300]}
    found = dict(found) if isinstance(found, dict) else {"score": None, "comment": f"not a result: {found!r}"[:200]}
    if found.get("score") is not None:
        found["score"] = float(found["score"])
    return found


def utc(now=None):
    return (now or datetime.now(UTC)).strftime("%Y%m%dT%H%M%SZ")


def iso(now=None):
    return (now or datetime.now(UTC)).strftime("%Y-%m-%dT%H:%M:%SZ")


def safe(text, limit=40):
    return re.sub(r"[^A-Za-z0-9._-]+", "-", str(text)).strip("-")[:limit] or "unknown"


LIVE = "live"       # the arm of a run on the agent itself, not on an eval-only sibling


COSINE = "cosine"   # the retrieve-first ranker of a run that names none


def has_ranker(ranker):
    """Whether a result's `ranker` is one other than the default, which names nothing."""
    return ranker not in (None, COSINE)


def arm_label(result):
    """What names a result's series: its arm, and `+<ranker>` for a ranker other than cosine (`live+euler_frenet`)."""
    label = safe(result.get("arm") or LIVE)
    return label + (f"+{safe(result['ranker'])}" if has_ranker(result.get("ranker")) else "")


def result_path(root, dataset_name, version, split, stamp, revision, arm=LIVE, ranker=None):
    """Where a run's result goes. An arm other than "live" and a ranker other than cosine are in the file name, so two arms
    or two rankers run in the same second on the same revision do not meet; the live cosine agent's name is what it always
    was."""
    tail = ("" if arm in (None, LIVE) else f"-{safe(arm)}") + (f"-{safe(ranker)}" if has_ranker(ranker) else "")
    return Path(root) / f"{dataset_name}@{version}" / split / f"{stamp}-{safe(revision)}{tail}.json"


def heldout_ledger():
    """Where the held-out ledger is: the file `EVAL_HELDOUT_LEDGER` names, else the canonical checkout's
    (`HELDOUT_LEDGER`). One durable file whatever checkout, worktree or `--out` a session runs from: a worktree in /tmp is wiped on
    a reboot and another checkout would not see its lines."""
    return Path(os.environ.get("EVAL_HELDOUT_LEDGER") or HELDOUT_LEDGER)


def checkout_revision(path=ROOT):
    """The short commit of the checkout these scripts run from, `+dirty` with uncommitted changes, or "unknown"."""
    try:
        head = subprocess.run(["git", "-C", str(path), "rev-parse", "--short=12", "HEAD"], capture_output=True, text=True,
                              timeout=10).stdout.strip()
        dirty = subprocess.run(["git", "-C", str(path), "status", "--porcelain", "--untracked-files=no"], capture_output=True,
                               text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    return (head + ("+dirty" if dirty else "")) if head else "unknown"


def percentile(values, q):
    """The nearest-rank percentile `q` (0-100) of `values`; None for none."""
    ordered = sorted(values)
    if not ordered:
        return None
    return ordered[max(0, min(len(ordered) - 1, -(-q * len(ordered) // 100) - 1))]


def _mean(values):
    return round(statistics.fmean(values), 4) if values else None


def tally(scored):
    """`{n, mean, pass}` for a list of scores."""
    return {"n": len(scored), "mean": _mean(scored), "pass": sum(s >= PASS_AT for s in scored)}


def summarize(examples, names):
    """Each evaluator's `{n, none, mean, pass, by_kind, extras}` over the examples' `scores`: `n` the examples it scored,
    `none` those it could not (no data), `pass` those with a perfect score, `extras` the mean of each numeric `extra`."""
    out = {}
    for name in names:
        results = [(e["kind"], (e.get("scores") or {}).get(name)) for e in examples]
        scored = [(k, r) for k, r in results if r and r.get("score") is not None]
        entry = {**tally([r["score"] for _, r in scored]), "none": len(examples) - len(scored), "by_kind": {}, "extras": {}}
        for kind in sorted({k for k, _ in scored}):
            entry["by_kind"][kind] = tally([r["score"] for k, r in scored if k == kind])
        keys = sorted({key for _, r in scored for key, v in (r.get("extra") or {}).items()
                       if isinstance(v, bool | int | float)})
        for key in keys:
            entry["extras"][key] = _mean([float((r.get("extra") or {})[key]) for _, r in scored
                                          if isinstance((r.get("extra") or {}).get(key), bool | int | float)])
        out[name] = entry
    return out


def distribution(values, digits=3):
    """`{n, mean, min, p50, p90, p95, p99, max, median}` of numbers (seconds, tokens): the percentiles are nearest-rank, so
    each is a value that was measured; `median` is p50, kept for the readers that have it. All None for none."""
    values = [v for v in values if v is not None]
    if not values:
        return {"n": 0, **dict.fromkeys(("mean", "min", "p50", "p90", "p95", "p99", "max", "median"))}
    found = {"n": len(values), "mean": statistics.fmean(values), "min": min(values),
             **{f"p{q}": percentile(values, q) for q in (50, 90, 95, 99)}, "max": max(values)}
    found["median"] = found["p50"]
    return {k: v if k == "n" else round(v, digits) for k, v in found.items()}


def latency(seconds):
    """The distribution of a list of seconds."""
    return distribution(seconds)


def result_files(root=RESULTS):
    """Every result file under `root`, oldest first within each dataset and split (their names start with the UTC time)."""
    return sorted(Path(root).glob("*@*/*/*.json"), key=lambda p: (p.parent.parent.name, p.parent.name, p.name))


def read_result(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))
