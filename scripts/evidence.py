#!/usr/bin/env python3
"""Regenerate every number the résumé publishes about the agents, from the eval results: the one place a published number
comes from (docs/plans/0001 W12, 0002 section 7).

    python scripts/evidence.py                                   # var/evals/*  ->  var/evals/evidence.json and evidence.md
    python scripts/evidence.py --site ~/live_resume/src/data/evidence.json    # also the view the site reads
    python scripts/evidence.py --check                           # fail if any number lacks n, dataset version, date or revision
    python scripts/evidence.py --import-ask-p1 --live-resume ~/live_resume    # also ask-p1's historical runs, read with git

It reads the latest complete result of each dataset, version, split and arm under var/evals/ (scripts/run_evals.py writes
them) and writes `evidence.json` and the same in prose, `evidence.md`. The same results give the same bytes: nothing in
them is the time of the run, and every bootstrap is seeded by the number's own id.

`numbers`, a list in which every number has

    id, label, value, n        the number, what it is, and how many examples it is over (`n_trials` is n x `k`, the repeats)
    dataset, dataset_version   which dataset it comes from, at which version (`dataset_sha256`: the file it was)
    split, seen_in_tuning      dev (seen: it was used to tune) or heldout (never)
    revision, date, models     the harness revision that ran, when, and the models that answered and judged
    arm, arm_detail            the arm (a sibling agent: its model, its provider, its agent id and record hash)
    source, method             the result file it was computed from, and how it was measured
    ci                         {level, low, high, method}: a Wilson interval for a rate, a bootstrap one for a mean or a percentile
    count, display             "rate", "count" or "value": a rate over fewer than MIN_N examples prints as a count ({passed, of})
    publishable, reason        whether it may be shown, and in words why not, or what qualifies it (`flags`: the same as codes)
    previous                   the same number from the run before it (value, revision, date, source) and the change, so a
                               regression is published with an improvement; `comparable` is false, and `regressed` null, when
                               that run was scored by another revision of the runner

`comparisons`: each pair of arms run on the same dataset, split and harness revision. Per evaluator the questions each arm got
right, the questions only one did (`lost` by kind), the difference with a paired bootstrap interval, and an exact McNemar test
(Holm-adjusted over the primary evaluators); and each arm's latency, tokens and dollars per answered question side by side.
`questions`, on a dev comparison whose two runs were pushed with public traces (langfuse_push.py --public, every run item
linked), lists each question both arms ran: its id, kind and words, and per arm its scores and the Langfuse trace id that
opens its run without signing in; on any other comparison it is null. A held-out question is never listed (plan 0002: no
held-out question text is published). `sessions`, on the same comparisons, gives each arm's Langfuse session id (the push
records it), the page that lists all of that run's questions; null when either run has none.
`studies` lists the studies a run is still to finish, `missing_arms` the arms a dataset has no run for yet, and `note6` the
stages of the résumé's Note 6 with what each has to show.

Rules the numbers follow (docs/EVALS.md, plan 0001 section 2):
- each carries n, its dataset's version and its date and the harness revision; a result without a revision is left out;
- a run of part of a split is not used; a result whose dataset changed without a new version is left out, and said so under
  `excluded`;
- a rate over fewer than MIN_N examples is a count, never a percent;
- a dev number is labelled as seen in tuning, and only a held-out number is evidence that a change generalises;
- a judge's number is `internal` without an audit record that matches the judge (its model, prompt and few-shot examples): the
  judge has not been checked against a person's labels;
- a regression is published as it is, with `previous`.

`--site PATH` writes the publication view: the publishable numbers only, a count in place of the percent it stands for, and
under `withheld` every other number's id, what it is and why it is not published, without its value.

`--import-ask-p1` adds the live résumé's own runs of its 60 questions (evals/ask-p1/results/ at the commit the datasets were
made from), read with `git show`, each labelled with the method it used (resume-ask built in-process, not the agent
server) and as a dev set seen in tuning: they are the before and after of retrieve-first (agent-harness #143), not a
held-out measurement. They carry no harness revision, so they are `internal`.
"""

import argparse
import hashlib
import json
import math
import statistics
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import evalkit  # noqa: E402
import stats  # noqa: E402

ROOT = evalkit.ROOT
SCHEMA = "evidence.v2"
ASK_P1_COMMIT = "c9f88ce813d96cd5b37129376c43ada4a8169a79"
MIN_N = 30                  # a rate over fewer examples prints as a count (plan 0001 section 2: M2, M9, M12)
WIDE = 0.15                 # a judge number whose interval reaches more than this far either side stays off the page (0002 section 4)
LEVEL = 0.95
PRICES = {"claude-haiku-5-5": (0.10, 0.50), "claude-sonnet-5-5": (2.00, 10.00)}   # US dollars per million tokens, in and out
PRICE_PROMPT_LIMIT = 100_000                # Haiku's price holds for prompts up to this many tokens
PRICES_REF = "docs/plans/README.md: Haiku 5.5 $0.10 / $0.50 and Sonnet 5.5 $2 / $10 per million tokens, prompts up to 100K"
JUDGES = ("groundedness", "answer_quality")             # the evaluators a model scores (evals/judges/)
PRIMARY = ("answer_correct", "declined", "number_grounding")   # the code scorers whose comparisons Holm's adjustment covers
MODEL_INDEPENDENT = ("retrieval", "retrieval_candidates")      # the in-process retrieval does not ask the model anything
RATE_EXTRAS = ("hit_at_k", "mrr", "recall_at_k", "recall_at_1", "recall_at_3", "recall_at_5", "recall_at_8", "hit_at_1",
               "precision_at_k", "ndcg_at_k", "declined")          # the extras that are shares of 0 to 1
EVALUATOR_LABELS = {
    "retrieval": "Retrieval recall@5 (documents that hold the answer, among those put in front of the model)",
    "retrieval_candidates": "Retrieval recall@5 over everything the search found",
    "served_retrieval": "Retrieval recall@5 over what the model was given, read back from its trace",
    "answer_correct": "Answers that state what the corpus states",
    "declined": "Unanswerable questions declined, with nothing made up",
    "number_grounding": "Share of numbers in answers that the agent's sources state",
    "tool_call_validity": "Tool calls that are well formed",
    "policy_compliance": "Runs that kept to the policy",
    "trajectory": "Tool calls that match what was expected",
    "groundedness": "Answers a judge finds grounded in the evidence",
    "answer_quality": "Answers a judge finds good",
    "complete_retrieval": "Questions whose every required passage reached the model",
    "answer_graded": "Answers graded right (1), partly right (0.5) or wrong (0)",
    "turnover": "Answers that state an outdated, planned, contradicted or withheld claim as current (lower is better)",
    "answer_key": "Answers a judge grades right, partly right or wrong against the answer key",
    "turnover_judge": "Answers a judge finds to state an outdated, planned, contradicted or withheld claim as current (lower is better)",
}
EXTRA_LABELS = {"hit_at_k": "hit@5 (any needed document retrieved)", "mrr": "mean reciprocal rank of the first needed document",
                "recall_at_k": "recall@5", "recall_at_1": "recall@1", "recall_at_3": "recall@3", "recall_at_5": "recall@5 (fixed cutoff)",
                "recall_at_8": "recall@8", "hit_at_1": "hit@1 (the first document is a needed one)",
                "precision_at_k": "precision@5 (share of the documents put in front of the model that are needed)",
                "ndcg_at_k": "nDCG@5 (needed documents ranked early)"}
SPLIT_LABELS = {"dev": "dev set, seen in tuning", "heldout": "held-out set, never used in tuning"}
METHOD = ("Answers and tool calls from real runs on the agent server as the agent's tenant's platform caller; retrieval by "
          "running retrieve-first's own code in-process on the dataset's corpus (scripts/run_evals.py, docs/EVALS.md)")
METHOD_RETRIEVAL_ONLY = ("Retrieval only, no model: retrieve-first's own code run in-process on the dataset's corpus "
                         "(scripts/run_evals.py --retrieval-only, docs/EVALS.md)")
ASK_P1_METHOD = ("ask-p1 (the live résumé's evals/ask-p1/run.py): resume-ask built in-process from the agent-harness checkout, "
                 "with the Omni model and the embedder on the cluster, not the agent server; 60 questions, every one used "
                 "while retrieve-first was tuned. Dev set, seen in tuning")
# What the summary's distributions are called as numbers: (summary key, evaluator name, what it is, which statistics)
MEASURES = (("latency_s", "latency", "Seconds per answer, from the question to the end of the answer", ("median", "p95", "p99")),
            ("ttft_s", "ttft", "Seconds to the first token of the answer", ("median", "p95", "p99")),
            ("model_s", "model_time", "Seconds of model time per answer", ("median", "p95", "p99", "mean")),
            ("input_tokens", "input_tokens", "Input tokens per answer, all model calls", ("median", "p95", "mean")),
            ("output_tokens", "output_tokens", "Output tokens per answer, all model calls", ("median", "p95", "mean")))
QUANTILE = {"median": 50, "p95": 95, "p99": 99}
SETTINGS = ("k", "fewshot")            # extras that say how an evaluator was set, not what it measured
MEASURED = {name for _, name, _, _ in MEASURES} | {"cost"}      # the evaluator names of the numbers that are not evaluators' scores
LOWER_IS_BETTER = ("latency", "ttft", "model_time", "input_tokens", "output_tokens", "usd_per")
STUDIES = ({"id": "retrieval-rankers", "title": "Retrieval order: cosine, a cross-encoder reranker and the Euler–Frenet kernel",
            "what": ("Three ways to order the passages the retrieval step admits: today’s cosine order, a cross-encoder reranker "
                     "(NVIDIA llama-nemotron-rerank-1b-v2) and the Euler–Frenet kernel. Same questions, same token budget, same model. "
                     "Pre-registered: the arms and the comparison are fixed before the runs."),
            "dataset": "ask-retrieval", "rankers": ("cosine", "rerank", "euler_frenet"), "split": "heldout"},)
NOTE6 = (   # the stages plan 0001 section 6 adds to Note 6: the stage, what runs, the metrics (plan 0001 section 2) its number is
    ("Offline evals", "Three datasets, seven code evaluators, a two-judge jury, k=3; dev and held-out apart", ("M9", "M10", "M2")),
    ("Release gate", "Held-out split on each release and fix PR; pass/fail log public", ("M3", "M14")),
    ("Tuning ledger", "Every fix: PR, experiment, gate, outcome, recurrence", ("M1", "M4", "M5")),
    ("Online evals", "Code evaluators on every visitor trace; judges sampled", ("M11", "M10")),
    ("Human oversight", "Approve, edit, reject, time to approve; Cedar decisions", ("M6", "M7", "M12")),
    ("Cost and context", "Tokens per call and cost per task; models compared", ("M8", "M13")))
UNREAD = {"gates": "Release gate", "ledger.jsonl": "Tuning ledger", "online": "Online evals", "oversight": "Human oversight"}


LOWER_EVALUATORS = ("turnover", "turnover_judge")        # a score of 1 is a turnover: the datasets' manifests say so (`lower_is_better`)


def lower_is_better(stat, evaluator=None):
    return stat.startswith(LOWER_IS_BETTER) or evaluator in LOWER_EVALUATORS


# ---- the per-example values behind a number ----

def scored(examples, name, kind=None):
    """`[(kind, result)]` of the examples `name` scored (its score is a number), of one kind when `kind` is given."""
    out = []
    for e in examples:
        r = (e.get("scores") or {}).get(name)
        if r and r.get("score") is not None and kind in (None, e["kind"]):
            out.append((e["kind"], r))
    return out


def extra_of(r, key):
    value = (r.get("extra") or {}).get(key)
    return float(value) if isinstance(value, bool | int | float) else None


def seed_of(number_id):
    return f"{SCHEMA}:{number_id}"


def interval(values, statistic, number_id):
    """`{level, low, high, method}` of a percentile bootstrap of `statistic` over `values`, or None for none."""
    low, high = stats.bootstrap(values, statistic, seed=seed_of(number_id))
    return None if low is None else {"level": LEVEL, "low": round(low, 4), "high": round(high, 4),
                                     "method": f"bootstrap, {stats.RESAMPLES} resamples of the questions, seeded by the number's id"}


def wilson_interval(passed, n):
    low, high = stats.wilson(passed, n)
    return None if low is None else {"level": LEVEL, "low": round(low, 4), "high": round(high, 4), "method": "Wilson score"}


def shape(number, values, form):
    """What a number says about itself: its interval, whether it prints as a count, and what qualifies or blocks it.

    `form` is "pass" (a pass rate: `values` are 0 and 1), "mean" (a mean score), "extra" (a mean of an evaluator's extra),
    "measure" (a statistic of a distribution of seconds or tokens: `number["quantile"]`, or the mean) or "cost"."""
    n, stat, name, q = number["n"], number["stat"], number["evaluator"], number.pop("quantile", None)
    flags, reasons, blocked = [], [], []
    binary = bool(values) and all(v in (0.0, 1.0) for v in values)
    rate = form in ("pass", "mean") or (form == "extra" and stat.split(".")[0] in RATE_EXTRAS)
    number["display"], number["count"], number["ci"] = "value", None, None
    if rate and binary:
        passed = int(sum(values))
        number["count"] = {"passed": passed, "of": len(values)}
        number["display"] = "count" if len(values) < MIN_N else "rate"
        if len(values) >= MIN_N:
            number["ci"] = wilson_interval(passed, len(values))
        else:
            flags.append("count_only")
            reasons.append(f"{passed} of {len(values)}: over fewer than {MIN_N} questions, so a count and not a percent")
    elif rate and n < MIN_N:
        blocked.append(f"under {MIN_N} questions, and a mean of shares has no count to print instead (the pass count is published)")
        flags.append("count_only")
    elif form in ("mean", "extra") and values:
        number["ci"] = interval(values, stats.mean, number["id"])
        number["display"] = "rate" if rate else "value"
    elif form == "measure" and values:
        if q is None:
            number["ci"] = interval(values, stats.mean, number["id"])
        else:
            number["ci"] = interval(values, lambda v: evalkit.percentile(v, q), number["id"])
            if math.ceil(q * len(values) / 100) >= len(values):
                flags.append("tail_is_max")
                reasons.append(f"p{q} of {len(values)} answers is the slowest answer")
    if name in JUDGES:
        if not number.pop("audited", False):
            blocked.append("a judge's opinion with no audit record: it has not been checked against a person's labels")
            flags.append("unaudited_judge")
        elif number["ci"] and (number["ci"]["high"] - number["ci"]["low"]) / 2 > WIDE:
            blocked.append(f"a judge number whose interval is wider than {WIDE:.0%} either side")
            flags.append("wide_judge_interval")
    if number["split"] == "dev":
        flags.append("dev_seen_in_tuning")
        reasons.append("a dev set, seen in tuning: it says the change fits those questions, not that it generalises")
    if number.get("k", 1) == 1:
        flags.append("k1")
        reasons.append("one run of each question (k=1)")
    for code, text in number.pop("more_flags", []):
        flags.append(code)
        reasons.append(text)
    number.pop("audited", None)
    number["flags"] = flags
    number["publishable"] = not blocked
    number["reason"] = "; ".join([*blocked, *reasons])
    return number


# ---- one result file's numbers ----

def result_facts(path, result, provenance):
    """What a result file says about its run apart from its scores: who answered, what scored it, and (a result's own
    `concurrency`, else the provenance file's) how many questions were in flight at once."""
    answered = ((result.get("summary") or {}).get("models") or {}).get("answered") or []
    note = (provenance or {}).get(path_key(path), {})
    return {"concurrency": result.get("concurrency", note.get("concurrency")), "answered": answered,
            "code_revision": (result.get("retrieval") or {}).get("code_revision"),
            "corpus_commit": (result.get("retrieval") or {}).get("corpus_commit")}


def path_key(path):
    """A result file's place under the results folder, `<dataset>@<version>/<split>/<file>`."""
    parts = Path(path).parts
    return "/".join(parts[-3:])


def provider_of(model):
    return "anthropic API" if str(model).startswith("claude") else "local, served by vLLM"


def judge_identity(examples, name):
    found = {(r["extra"].get("model"), r["extra"].get("prompt"), r["extra"].get("fewshot"))
             for _, r in scored(examples, name) if isinstance(r.get("extra"), dict) and r["extra"].get("judge")}
    return sorted(found, key=str)


def audit_for(name, identity, audit_dir):
    """The audit record of a judge (`evals/judges/audit/*.json`: `rubric`, `model_ids`, `prompt`, `fewshot`, `n_audit`,
    `audit_id`) whose rubric, models, prompt version and few-shot count are the judge that scored the run, or None. Plan 0002
    WP5 writes these; until it does none exists, and every judge number is internal."""
    if not audit_dir or not Path(audit_dir).is_dir() or len(identity) != 1:
        return None
    model, prompt, fewshot = identity[0]
    for path in sorted(Path(audit_dir).glob("*.json")):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            continue
        if record.get("rubric") == name and record.get("model_ids") == [model] and record.get("prompt") == prompt \
                and record.get("fewshot") == fewshot and record.get("audit_id") and record.get("n_audit"):
            return record
    return None


def numbers_of(path, result, summary, provenance=None, audit_dir=None):
    """Each number in one result file: for every evaluator its mean and pass rate (overall and by kind) and its extras, the
    latency, time to first token, model time and tokens, and the cost of an answer. A run of an arm (an eval-only sibling
    agent) is a series of its own, named for the arm, and so is a run with a retrieve-first ranker other than cosine, named
    for the ranker."""
    arm = result.get("arm") or evalkit.LIVE
    ranker = result.get("ranker") if evalkit.has_ranker(result.get("ranker")) else None
    examples = result["examples"]
    facts = result_facts(path, result, provenance)
    answered_by = facts["answered"][0] if len(facts["answered"]) == 1 else None
    base = {"dataset": result["dataset"], "dataset_version": result["dataset_version"], "split": result["split"],
            "seen_in_tuning": result["split"] == "dev", "revision": result["revision"], "date": result["date"],
            "models": (result.get("summary") or {}).get("models"), "source": path, "arm": arm,
            **({"ranker": ranker} if ranker else {}),
            "arm_detail": {"model_id": answered_by, "provider": provider_of(answered_by) if answered_by else None,
                           "agent": result.get("agent"), "eval_record_hash": result.get("eval_record_hash")},
            "dataset_sha256": result.get("dataset_sha256"), "corpus_commit": facts["corpus_commit"],
            "scored_by": facts["code_revision"], "k": 1,
            "method": METHOD_RETRIEVAL_ONLY if result.get("mode") == "retrieval-only" else METHOD}
    tail = ((".retrieval-only" if result.get("mode") == "retrieval-only" else "") + ("" if arm == evalkit.LIVE else f".arm-{arm}")
            + (f".ranker-{ranker}" if ranker else ""))
    series = f"{result['dataset']}@{result['dataset_version']}.{result['split']}{tail}"
    where = f"{result['dataset']} v{result['dataset_version']}, {SPLIT_LABELS[result['split']]}" + (
        "" if arm == evalkit.LIVE else f", arm {arm}") + (f", ranker {ranker}" if ranker else "")
    found = []

    def add(stat, name, label, value, n, values=None, form="mean", digits=4, **more):
        if value is None or not n:
            return
        number = dict(id=f"{series}.{name}.{stat}", label=f"{label}, {where}", value=round(value, digits), n=n, n_trials=n * base["k"],
                      stat=stat, evaluator=name, **more, **base)
        found.append(shape(number, list(values) if values is not None else [], form))

    for name, entry in summary.items():
        label = EVALUATOR_LABELS.get(name, name)
        judge = {}
        if name in JUDGES:
            identity = judge_identity(examples, name)
            audit = audit_for(name, identity, audit_dir)
            judge = {"audited": bool(audit), **({"judge": {"identity": identity, "audit_id": audit["audit_id"],
                                                             "n_audit": audit["n_audit"]}} if audit else {})}
        for kind in (None, *entry["by_kind"]):
            part = entry if kind is None else entry["by_kind"][kind]
            values = [r["score"] for _, r in scored(examples, name, kind)]
            passes = [float(v >= evalkit.PASS_AT) for v in values]
            tag, of_kind = ("", {}) if kind is None else (f".{kind}", {"kind": kind})
            words = "" if kind is None else f", {kind} questions"
            add(f"mean{tag}", name, f"{label} (mean score){words}", part["mean"], part["n"], values, "mean", **of_kind, **judge)
            add(f"pass_rate{tag}", name, f"{label} (share with a perfect score){words}",
                part["pass"] / part["n"] if part["n"] else None, part["n"], passes, "pass", **of_kind, **judge)
        for key, value in entry["extras"].items():
            if key in SETTINGS:
                continue
            values = [v for _, r in scored(examples, name) if (v := extra_of(r, key)) is not None]
            add(key, name, f"{label}: {EXTRA_LABELS.get(key, key)} (mean)", value, entry["n"], values, "extra", **judge)
    failed = sum(1 for e in examples if e.get("served_error"))
    for n in found:
        if n["evaluator"] == "served_retrieval":
            n["served_failed"] = failed
        if n["evaluator"] == "served_retrieval" and failed:
            n["flags"].append("served_read_failed")
            n["reason"] = "; ".join(x for x in (n["reason"], f"the read-back from the trace failed for {failed} of {len(examples)} "
                                                           f"runs, which the runner scores as a miss") if x)
    add_measures(result, examples, add, facts)
    add_cost(examples, add, answered_by, result.get("mode"))
    return found


def add_measures(result, examples, add, facts):
    """Latency, time to first token, model time and tokens: the runner's own percentiles, with an interval from the examples
    when they give back the same percentile."""
    summary = result.get("summary") or {}
    in_flight = ([("concurrency", f"measured with {facts['concurrency']} questions in flight at once, not in a latency pass")]
                 if facts["concurrency"] else [])
    for key, name, what, stat_names in MEASURES:
        spent = summary.get(key) or {}
        values = [e[key] for e in examples if e.get(key) is not None]
        for stat in stat_names:
            q = QUANTILE.get(stat)
            point = spent.get(stat)
            if point is None or len(values) != spent.get("n"):
                same = False
            elif q is None:
                same = abs(statistics.fmean(values) - point) < 1e-2
            else:
                same = abs(round(evalkit.percentile(values, q), 3) - point) < 1e-9
            add(f"{name}_{stat}", name, f"{what}, {stat}", point, spent.get("n"), values if same else [], "measure", quantile=q,
                more_flags=in_flight if key in ("latency_s", "ttft_s", "model_s") else [])


def add_cost(examples, add, answered_by, mode):
    """What an answer cost: every trial's tokens at the model's price, over the trials that gave an answer (a failure costs
    money and stays in the numerator). A local model has no cash price: its model time is its cost."""
    if answered_by is None or mode == "retrieval-only" or not examples:
        return
    price = PRICES.get(answered_by)
    if price is None and str(answered_by).startswith("claude"):
        return                         # an API model with no price here: nothing is guessed
    tokens_in, tokens_out = [e.get("input_tokens") for e in examples], [e.get("output_tokens") for e in examples]
    if price and any(v is None for v in (*tokens_in, *tokens_out)):
        return                         # the server did not say what a run took, and a count it does not give is not 0
    answered = sum(1 for e in examples if e.get("status", "success") == "success" and (e.get("answer") or "").strip())
    if not answered:
        return
    dollars = sum((i * price[0] + o * price[1]) / 1e6 for i, o in zip(tokens_in, tokens_out, strict=True)) if price else 0.0
    more_flags = []
    if price:
        basis = (f"every input token at ${price[0]:.2f} and every output token at ${price[1]:.2f} per million ({answered_by}, prompts "
                 f"up to 100K); cached tokens are not discounted, so this is an upper bound; the judges' calls are not in it")
        if any(i > PRICE_PROMPT_LIMIT for i in tokens_in):
            more_flags.append(("price_limit", f"a run took more than {PRICE_PROMPT_LIMIT:,} input tokens, which may be priced higher"))
    else:
        basis = "a local model: no cash price is set, so its cost is its model time (see seconds of model time per answer)"
    add("usd_per_answered", "cost", "Dollars per answered question", dollars / answered, len(examples), [], "cost", digits=6, answered=answered,
        trials=len(examples), basis=basis, prices_ref=PRICES_REF if price else None, more_flags=more_flags)


# ---- ranking out which result files are used ----

def usable(path, result, manifests):
    """Why a result file is not used, or None."""
    for key in ("dataset", "dataset_version", "split", "date", "revision", "examples", "partial"):
        if key not in result:
            return f"not a result file (no {key})"
    if result["partial"]:
        return "a partial run: a number is published only from a whole split"
    if result["revision"] in (None, "", "unknown", "mixed"):
        return "no single harness revision: a number names the revision that ran"
    manifest = manifests(result["dataset"])
    if manifest and manifest["version"] == result["dataset_version"] and result.get("dataset_sha256") != manifest["examples_sha256"]:
        return "the dataset changed without a new version"
    return None


def latest(root, manifests):
    """`({series: [(path, result), ...] oldest first}, [excluded])` of the usable result files under `root`."""
    series, excluded = {}, []
    for path in evalkit.result_files(root):
        shown = _shown(path)
        try:
            result = evalkit.read_result(path)
        except ValueError:
            excluded.append({"source": shown, "reason": "not JSON"})
            continue
        why = usable(shown, result, manifests)
        if why:
            excluded.append({"source": shown, "reason": why})
            continue
        key = (result["dataset"], result["dataset_version"], result["split"], result.get("mode", "server"),
               result.get("ranker") or evalkit.COSINE, result.get("arm") or evalkit.LIVE)
        series.setdefault(key, []).append((shown, result))
    return series, excluded


def _shown(path):
    try:
        return str(Path(path).resolve().relative_to(ROOT))
    except ValueError:
        return str(path)


def with_previous(found, before):
    """Each number with the same number from the run before it, and the change. A run before it that another revision of
    the runner scored (`scored_by`) is shown but not compared: `comparable` is false, `regressed` null."""
    by_id = {n["id"]: n for n in before}
    out = []
    for n in found:
        old = by_id.get(n["id"])
        n = dict(n)
        n["direction"] = "lower" if lower_is_better(n["stat"], n.get("evaluator")) else "higher"
        if old is None:
            n["previous"] = None
        else:
            change = round(n["value"] - old["value"], 4)
            n["previous"] = {"value": old["value"], "n": old["n"], "revision": old["revision"], "date": old["date"],
                             "source": old["source"], "change": change,
                             "regressed": change > 0 if n["direction"] == "lower" else change < 0}
            if n.get("scored_by") and old.get("scored_by") and n["scored_by"] != old["scored_by"]:
                n["previous"].update(regressed=None, comparable=False, why=(
                    f"the run before was scored by runner revision {old['scored_by']} and this one by {n['scored_by']}: "
                    f"the evaluators and judges did not read the same evidence, so the two are not compared"))
        out.append(n)
    return out


def from_series(series, provenance=None, audit_dir=None):
    numbers = []
    for runs in series.values():
        computed = []
        for path, result in runs[-2:]:
            names = list({n for e in result["examples"] for n in (e.get("scores") or {})})
            summary = evalkit.summarize(result["examples"], names)
            computed.append(numbers_of(path, result, summary, provenance, audit_dir))
        numbers += with_previous(computed[-1], computed[-2] if len(computed) > 1 else [])
    return numbers


def from_results(root=evalkit.RESULTS, manifests=None, provenance=None, audit_dir=None):
    """`(numbers, excluded)` from the results under `root`."""
    manifests = manifests or (lambda name: _manifest(name))
    series, excluded = latest(root, manifests)
    return from_series(series, provenance, audit_dir), excluded


def _manifest(name):
    try:
        return evalkit.dataset(name)[0]
    except SystemExit:
        return None


# ---- two arms side by side ----

def paired(examples_a, examples_b, name):
    """`[(id, kind, score_a, score_b)]` of the questions both arms' examples scored for `name`."""
    b_by = {e["id"]: e for e in examples_b}
    out = []
    for e in examples_a:
        other = b_by.get(e["id"])
        ra, rb = (e.get("scores") or {}).get(name), ((other or {}).get("scores") or {}).get(name)
        if ra and rb and ra.get("score") is not None and rb.get("score") is not None:
            out.append((e["id"], e["kind"], ra["score"], rb["score"]))
    return out


def rounded(x, digits=4):
    return None if x is None else round(x, digits)


def paired_interval(low, high):
    return None if low is None else {"level": LEVEL, "low": rounded(low), "high": rounded(high), "method": "paired bootstrap over questions"}


def compare_metric(name, rows, key, split, audited):
    """One evaluator's comparison of arm a and arm b over the questions both were scored on: each arm's passes, the questions
    only one got right (and by kind, where each lost), the difference with a paired bootstrap interval and an exact McNemar test."""
    a_pass = [s >= evalkit.PASS_AT for _, _, s, _ in rows]
    b_pass = [s >= evalkit.PASS_AT for _, _, _, s in rows]
    a_only = sum(x and not y for x, y in zip(a_pass, b_pass, strict=True))
    b_only = sum(y and not x for x, y in zip(a_pass, b_pass, strict=True))
    both = sum(x and y for x, y in zip(a_pass, b_pass, strict=True))
    n = len(rows)
    diff, (low, high) = stats.paired_bootstrap([float(x) for x in a_pass], [float(y) for y in b_pass], seed=f"{key}.pass")
    mean_diff, (mean_low, mean_high) = stats.paired_bootstrap([r[2] for r in rows], [r[3] for r in rows], seed=f"{key}.mean")
    p = stats.mcnemar_exact(a_only, b_only)

    def lost_by_kind(arm):
        """The questions `arm` got wrong and the other got right, by kind."""
        out = {}
        for (_, kind, _, _), x, y in zip(rows, a_pass, b_pass, strict=True):
            if (y and not x) if arm == "a" else (x and not y):
                out[kind] = out.get(kind, 0) + 1
        return dict(sorted(out.items()))

    flags, reasons, blocked = (["dev_seen_in_tuning"] if split == "dev" else []), [], []
    if name in JUDGES and not audited:
        blocked.append("a judge's opinion with no audit record: it has not been checked against a person's labels")
        flags.append("unaudited_judge")
    if n < MIN_N:
        flags.append("count_only")
        reasons.append(f"over {n} questions: the passes are counts and the difference is not given as a percent")
    return {"evaluator": name, "n": n,
            "a": {"passed": sum(a_pass), "mean": rounded(statistics.fmean(r[2] for r in rows))},
            "b": {"passed": sum(b_pass), "mean": rounded(statistics.fmean(r[3] for r in rows))},
            "a_only": a_only, "b_only": b_only, "both": both, "neither": n - a_only - b_only - both,
            "pass_diff": rounded(diff), "pass_diff_ci": paired_interval(low, high),
            "mean_diff": rounded(mean_diff), "mean_diff_ci": paired_interval(mean_low, mean_high),
            "test": "exact McNemar on the questions only one arm got right", "p": rounded(p), "holm_p": None,
            "display": "count" if n < MIN_N else "rate", "leader": None if p >= 0.05 else ("a" if a_only > b_only else "b"),
            "lost": {"a": lost_by_kind("a"), "b": lost_by_kind("b")},
            "flags": flags, "publishable": not blocked, "reason": "; ".join([*blocked, *reasons])}


QUESTION_CHARS = 240        # a listed question's words, cut


def trace_of(example):
    """The Langfuse trace id of an example's agent-server run, `sha256(run_id)[:16].hex()` (langfuse_push.trace_id_of);
    None for an example with no run."""
    run_id = example.get("run_id")
    return hashlib.sha256(run_id.encode("utf-8")).digest()[:16].hex() if run_id else None


def traces_public(result):
    """Whether a result was pushed with public traces and every one of its run items was linked."""
    record = result.get("langfuse") or {}
    return record.get("public") is True and not (record.get("failed") or {}).get("run_items")


def questions_of(ra, rb, names):
    """Each question both arms ran, with its words, each arm's scores for `names` and the trace that opens its run: only for
    a dev comparison whose two runs have public traces (`traces_public`), else None. Held-out questions are never listed."""
    if ra["split"] != "dev" or rb["split"] != "dev" or not (traces_public(ra) and traces_public(rb)):
        return None

    def arm(e):
        scores = {n: rounded(s["score"], 3) for n in names
                  if (s := (e.get("scores") or {}).get(n)) and s.get("score") is not None}
        return {"trace": trace_of(e), "status": e.get("status", "success"), "scores": scores}

    b_by = {e["id"]: e for e in rb["examples"]}
    return sorted(({"id": e["id"], "kind": e["kind"], "question": (e.get("question") or "")[:QUESTION_CHARS],
                    "a": arm(e), "b": arm(b_by[e["id"]])} for e in ra["examples"] if e["id"] in b_by), key=lambda q: q["id"])


def sessions_of(ra, rb):
    """Each arm's Langfuse session (langfuse_push.session_of), which lists every question the run asked on one page: only for
    a dev comparison whose two runs have public traces and a recorded session, else None. A held-out run has none."""
    if ra["split"] != "dev" or rb["split"] != "dev" or not (traces_public(ra) and traces_public(rb)):
        return None
    a, b = ((r.get("langfuse") or {}).get("session") for r in (ra, rb))
    return {"a": a, "b": b} if a and b else None


def judge_audited(name, ra, rb, audit_dir):
    """Whether one audit record covers the judge that scored both arms (it must be the same judge)."""
    identity = judge_identity(ra["examples"], name)
    return identity == judge_identity(rb["examples"], name) and bool(audit_for(name, identity, audit_dir))


def compare_runs(a, b, provenance=None, audit_dir=None):
    """The comparison of two arms' runs `(path, result)` of one dataset's split."""
    ra, rb = a[1], b[1]
    arm_a, arm_b = ra.get("arm") or evalkit.LIVE, rb.get("arm") or evalkit.LIVE
    key = f"{ra['dataset']}@{ra['dataset_version']}.{ra['split']}.{arm_a}-vs-{arm_b}"
    why = []
    if ra.get("dataset_sha256") != rb.get("dataset_sha256"):
        why.append("the arms ran different dataset files")
    if ra["revision"] != rb["revision"]:
        why.append(f"the arms ran on harness revisions {ra['revision']} and {rb['revision']}")
    code_a, code_b = (ra.get("retrieval") or {}).get("code_revision"), (rb.get("retrieval") or {}).get("code_revision")
    if code_a and code_b and code_a != code_b:
        why.append(f"the arms were scored by runner revisions {code_a} and {code_b}")
    ids = [{e["id"] for e in r["examples"]} for r in (ra, rb)]
    if ids[0] != ids[1]:
        why.append("the arms' questions are not the same")
    names = sorted({n for r in (ra, rb) for e in r["examples"] for n in (e.get("scores") or {})} - set(MODEL_INDEPENDENT))
    metrics = []
    for name in names:
        rows = paired(ra["examples"], rb["examples"], name)
        if rows:
            metrics.append(compare_metric(name, rows, f"{key}.{name}", ra["split"], name in JUDGES and judge_audited(name, ra, rb, audit_dir)))
    family = [m for m in metrics if m["evaluator"] in PRIMARY and m["publishable"]]
    for m, adjusted in zip(family, stats.holm([m["p"] for m in family]), strict=True):
        m["holm_p"] = rounded(adjusted)
    arms = {}
    for tag, (path, r), arm in (("a", a, arm_a), ("b", b, arm_b)):
        facts = result_facts(path, r, provenance)
        model = (facts["answered"] or [None])[0]
        arms[tag] = {"arm": arm, "model_id": model, "provider": provider_of(model) if model else None, "source": path, "date": r["date"],
                     "agent": r.get("agent"), "eval_record_hash": r.get("eval_record_hash"), "concurrency": facts["concurrency"],
                     "runs": {s: sum(1 for e in r["examples"] if e.get("status", "success") == s)
                              for s in sorted({e.get("status", "success") for e in r["examples"]})}}
    latency = {}
    for measure, label in (("latency_s", "latency"), ("ttft_s", "ttft"), ("model_s", "model_time")):
        va = {e["id"]: e[measure] for e in ra["examples"] if e.get(measure) is not None}
        vb = {e["id"]: e[measure] for e in rb["examples"] if e.get(measure) is not None}
        shared = sorted(set(va) & set(vb))
        for stat, q in (("p50", 50), ("p95", 95)):
            if not shared:
                continue
            diff, (low, high) = stats.paired_bootstrap([va[i] for i in shared], [vb[i] for i in shared],
                                                       lambda v, q=q: evalkit.percentile(v, q), seed=f"{key}.{label}.{stat}")
            latency[f"{label}_{stat}"] = {"n": len(shared), "diff": rounded(diff, 3), "ci": {
                "level": LEVEL, "low": rounded(low, 3), "high": rounded(high, 3), "method": "paired bootstrap over questions"},
                "leader": "a" if high < 0 else "b" if low > 0 else None}
    dev = ra["split"] == "dev"
    return {"id": key, "dataset": ra["dataset"], "dataset_version": ra["dataset_version"], "dataset_sha256": ra.get("dataset_sha256"),
            "split": ra["split"], "seen_in_tuning": dev, "revision": ra["revision"], "date": max(ra["date"], rb["date"]),
            "n": len(ids[0] & ids[1]), "k": 1, "n_trials": len(ids[0] & ids[1]), "arms": arms, "comparable": not why,
            "why_not": "; ".join(why) or None, "metrics": metrics, "latency": latency, "publishable": not why,
            "questions": questions_of(ra, rb, names), "sessions": sessions_of(ra, rb),
            "method": "the same questions, one run of each, on sibling agents with the same record (the same eval_record_hash); paired by question",
            "reason": "; ".join([*why, *(["a dev set, seen in tuning: it fits those questions and does not show a change generalises",
                                          "one run of each question (k=1)"] if dev else [])])}


def comparisons_of(series, provenance=None, audit_dir=None):
    """Every pair of arms with a run of the same dataset, version, split, mode and ranker, the latest run of each."""
    groups = {}
    for key, runs in series.items():
        groups.setdefault(key[:-1], {})[key[-1]] = runs[-1]
    out = []
    for key in sorted(groups):
        names = sorted(groups[key])
        for i, first in enumerate(names):
            out += [compare_runs(groups[key][first], groups[key][second], provenance, audit_dir) for second in names[i + 1:]]
    return out


def costs_beside(comparison, numbers):
    """Each arm's cost and tokens, from its numbers, on the comparison that sets the two side by side."""
    by_source = {}
    for n in numbers:
        by_source.setdefault(n["source"], {})[(n["evaluator"], n["stat"])] = n
    for arm in comparison["arms"].values():
        mine = by_source.get(arm["source"], {})
        cost = mine.get(("cost", "usd_per_answered"))
        arm["cost"] = None if not cost else {"usd_per_answered": cost["value"], "answered": cost["answered"], "trials": cost["trials"],
                                              "basis": cost["basis"], "number": cost["id"]}
        for field, key in (("input_tokens_mean", ("input_tokens", "input_tokens_mean")),
                           ("output_tokens_mean", ("output_tokens", "output_tokens_mean")),
                           ("model_seconds_mean", ("model_time", "model_time_mean"))):
            arm[field] = mine[key]["value"] if key in mine else None
    return comparison


# ---- what is not there yet ----

def missing_arms(series):
    """The arms that some dataset has no run for on a split where another dataset has one, as `{dataset, split, arm}`."""
    on_split, have = {}, {}
    for dataset, version, split, mode, ranker, arm in series:
        if mode != "retrieval-only" and not evalkit.has_ranker(ranker):
            on_split.setdefault(split, set()).add(arm)
            have.setdefault((dataset, version, split), set()).add(arm)
    return [{"dataset": d, "dataset_version": v, "split": s, "arm": arm, "reason": "no complete run of this arm on this split yet"}
            for (d, v, s), arms in sorted(have.items()) for arm in sorted(on_split[s] - arms - {evalkit.LIVE})]


def studies_of(series):
    """Each declared study, `running` until every one of its rankers has a complete run on the split it is registered for."""
    out = []
    for study in STUDIES:
        have = {}
        for dataset, _, split, _, ranker, _ in series:
            if dataset == study["dataset"]:
                have.setdefault(ranker, set()).add(split)
        reported = all(study["split"] in have.get(r, ()) for r in study["rankers"])
        out.append({"id": study["id"], "title": study["title"], "what": study["what"], "dataset": study["dataset"], "split": study["split"],
                    "rankers": {r: sorted(have.get(r, ())) for r in study["rankers"]}, "status": "reported" if reported else "running",
                    "reason": "" if reported else f"no complete {study['split']} run for every ranker yet, so no comparison is made"})
    return out


def note6_of(numbers):
    """Note 6's stages: what each has to show. A stage whose input does not exist yet is `no_data`, not left out."""
    shown = [n for n in numbers if n["publishable"] and n["evaluator"] != "ask-p1"]
    has = {"Offline evals": [n for n in shown if n["evaluator"] not in MEASURED],
           "Cost and context": [n for n in shown if n["evaluator"] in ("cost", "input_tokens", "output_tokens")]}
    waiting = {"Offline evals": "held-out runs, three repeats of each question, and a two-judge jury checked against my own labels",
               "Release gate": "the CI gate and its pass/fail log",
               "Tuning ledger": "the first fix the tuning loop proposes",
               "Online evals": "evaluators on visitor traces",
               "Human oversight": "the approval log and the judge audit",
               "Cost and context": "tokens per call before and after a context change"}
    rows = []
    for stage, runs, metrics in NOTE6:
        mine = has.get(stage, [])
        splits = sorted({n["split"] for n in mine})
        rows.append({"stage": stage, "runs": runs, "metrics": list(metrics), "state": "partial" if mine else "no_data",
                     "has": f"{len(mine)} numbers: {len({n['dataset'] for n in mine})} datasets on the {' and '.join(splits)} split, "
                            f"{len({n['arm'] for n in mine})} arms" if mine else None, "waiting_on": waiting[stage]})
    return rows


def datasets_of(series):
    """Each dataset the numbers come from, at its version: its size by split and kind, from its manifest (a version the
    checkout no longer has is left out)."""
    out = []
    for name, version in sorted({(k[0], k[1]) for k in series}):
        manifest = _manifest(name)
        if manifest and manifest["version"] == version:
            counts = manifest["counts"]
            out.append({"name": name, "version": version, "created": manifest["created"], "examples_sha256": manifest["examples_sha256"],
                        "n": counts["by_split"], "n_by_kind": counts["by_split_kind"], "description": manifest["description"]})
    return out


def unread_inputs(root):
    return [{"source": name, "reason": f"an input for Note 6's {stage} stage is here, and evidence.py has no reader for it yet"}
            for name, stage in UNREAD.items() if (Path(root) / name).exists()]


# ---- ask-p1's historical results, read with git ----

P1_METRICS = (("doc_admitted", "Right document admitted to the model's context", ("single", "multi")),
              ("doc_candidate", "Right document among the search's candidates", ("single", "multi")),
              ("context_has_answer", "Admitted passages contain the answer", ("single", "multi")),
              ("archive_top3", "Archive search puts the right document in the top 3", ("history",)),
              ("ok", "Answer correct (ask-p1's rubric)", ("single", "multi", "unanswerable", "history")),
              ("declined", "Declined or pointed to Leo", ("unanswerable",)))


def git(repo, *args):
    done = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, timeout=60)
    if done.returncode:
        raise SystemExit(f"git {' '.join(args[:2])} failed in {repo}: {done.stderr.strip()[:200]}")
    return done.stdout


def import_ask_p1(repo, commit=ASK_P1_COMMIT):
    """ask-p1's result files at `commit` of the live résumé repository, as numbers."""
    folder = "evals/ask-p1/results/"
    names = [n for n in git(repo, "ls-tree", "--name-only", commit, folder).split() if n.endswith(".json")]
    if not names:
        raise SystemExit(f"no ask-p1 results at {commit} in {repo}")
    when = git(repo, "log", "-1", "--format=%cs", commit).strip()
    found = []
    for name in names:
        data = json.loads(git(repo, "show", f"{commit}:{name}"))
        stem = Path(name).stem
        if data.get("retrieval_only"):
            continue          # no model: nothing it says is an answer
        rows = data["rows"]
        short = commit[:7]
        base = {"dataset": "ask-p1", "dataset_version": short, "split": "dev", "seen_in_tuning": True, "revision": None,
                "date": when, "models": {"agent": "nemotron-3-nano-omni", "answered": [], "judge": None},
                "source": f"live-resume@{short}:{name}", "method": ASK_P1_METHOD, "historical": True, "arm": data.get("arm"),
                "direction": "higher", "previous": None, "evaluator": "ask-p1", "k": 1,
                "publishable": False, "flags": ["no_revision", "dev_seen_in_tuning"], "display": "count",
                "reason": "no harness revision: ask-p1 ran before runs were tied to one; a dev set, seen in tuning"}
        for key, label, kinds in P1_METRICS:
            overall = []
            for kind in kinds:
                part = [r for r in rows if r["kind"] == kind and key in r]
                overall += part
                if part:
                    found.append(dict(id=f"ask-p1@{short}.dev.{stem}.{key}.{kind}",
                                        label=f"{label}, {kind} questions, ask-p1 run {stem} ({data.get('arm')} arm), dev set, seen in tuning",
                                        value=round(sum(bool(r[key]) for r in part) / len(part), 4), n=len(part), n_trials=len(part),
                                        stat=f"pass_rate.{kind}", kind=kind, count={"passed": sum(bool(r[key]) for r in part), "of": len(part)},
                                        ci=None, **base))
            if key == "ok" and overall:
                found.append(dict(id=f"ask-p1@{short}.dev.{stem}.{key}.all",
                                    label=f"{label}, all 60 questions, ask-p1 run {stem} ({data.get('arm')} arm), dev set, seen in tuning",
                                    value=round(sum(bool(r[key]) for r in overall) / len(overall), 4), n=len(overall), n_trials=len(overall),
                                    stat="pass_rate", count={"passed": sum(bool(r[key]) for r in overall), "of": len(overall)},
                                    ci=None, **base))
    return found


# ---- the document ----

REQUIRED = ("id", "label", "value", "n", "dataset", "dataset_version", "split", "date", "revision", "source", "publishable", "reason")
EMPTY_OK = ("value", "publishable", "reason")


def validate(evidence):
    """The problems in an evidence document: a number without n, dataset version, date or harness revision; a publishable one
    that prints as a count with none or is a rate with no interval; ids that repeat or are not in order."""
    problems = []
    if evidence.get("schema") != SCHEMA:
        problems.append(f"schema is not {SCHEMA}")
    ids = [n.get("id") for n in evidence.get("numbers", [])]
    if ids != sorted(ids) or len(set(ids)) != len(ids):
        problems.append("number ids are not unique and in order")
    for n in evidence.get("numbers", []):
        missing = [k for k in REQUIRED if k not in n or (k not in EMPTY_OK and n[k] in (None, "", 0))]
        if missing:
            problems.append(f"{n.get('id')}: lacks {', '.join(missing)}")
        elif n["publishable"] and n.get("display") == "count" and not n.get("count"):
            problems.append(f"{n['id']}: prints as a count and has none")
        elif n["publishable"] and n.get("display") == "rate" and not n.get("ci"):
            problems.append(f"{n['id']}: a rate with no interval")
    for c in evidence.get("comparisons", []):
        problems += [f"comparison {c.get('id')}: lacks {k}" for k in ("id", "dataset", "dataset_version", "split", "date", "revision", "n",
                                                                       "arms", "metrics", "publishable", "reason") if k not in c]
    return problems


def check(evidence):
    """What `--check` fails on: the document's problems, a result left out for want of a revision, an input nothing reads."""
    return [*validate(evidence), *(f"{e['source']}: {e['reason']}" for e in evidence["excluded"]
                                   if e["reason"].startswith(("no single harness revision", "an input for")))]


def build(args):
    root = Path(args.results)
    provenance_file = root / "provenance.json"
    provenance = json.loads(provenance_file.read_text(encoding="utf-8")) if provenance_file.is_file() else {}
    audit_dir = getattr(args, "audit", None) or evalkit.EVALS / "judges" / "audit"
    series, excluded = latest(root, _manifest)
    numbers = from_series(series, provenance, audit_dir)
    comparisons = [costs_beside(c, numbers) for c in comparisons_of(series, provenance, audit_dir)]
    imported = import_ask_p1(Path(args.live_resume).expanduser(), args.commit) if args.import_ask_p1 else []
    numbers = sorted([*numbers, *imported], key=lambda n: n["id"])
    dates = [n["date"] for n in numbers]
    return {"schema": SCHEMA, "as_of": max(dates) if dates else None, "generator": "scripts/evidence.py", "rules": "docs/EVALS.md",
            "results": _shown(root), "min_n": MIN_N, "level": LEVEL,
            "prices": {"usd_per_million_tokens_in_out": {k: list(v) for k, v in PRICES.items()}, "ref": PRICES_REF},
            "imported_ask_p1": bool(imported), "excluded": [*excluded, *unread_inputs(root)], "numbers": numbers,
            "datasets": datasets_of(series), "comparisons": comparisons, "missing_arms": missing_arms(series),
            "studies": studies_of(series), "note6": note6_of(numbers)}


WITHHELD = ("id", "label", "evaluator", "stat", "kind", "n", "dataset", "dataset_version", "split", "arm", "date", "revision",
            "reason", "flags")


def publication(evidence):
    """The view the site reads: only what may be shown. A count stands in for the percent it makes; whatever is not
    publishable moves to `withheld` with its id, what it is and why, and without its value."""
    shown, withheld = [], []
    for n in evidence["numbers"]:
        if not n["publishable"]:
            withheld.append({k: n[k] for k in WITHHELD if k in n})
            continue
        n = dict(n)
        if n.get("display") == "count":
            n["value"], n["ci"] = None, None
            if n.get("previous"):
                n["previous"] = {k: v for k, v in n["previous"].items() if k not in ("value", "change")}
        shown.append(n)
    comparisons = []
    for c in evidence["comparisons"]:
        c, kept = dict(c), []
        for m in c["metrics"]:
            if not m["publishable"]:
                withheld.append({"id": f"{c['id']}.{m['evaluator']}", "label": f"{m['evaluator']} compared, {c['id']}",
                                 "evaluator": m["evaluator"], "n": m["n"], "dataset": c["dataset"], "dataset_version": c["dataset_version"],
                                 "split": c["split"], "date": c["date"], "revision": c["revision"], "reason": m["reason"], "flags": m["flags"]})
                continue
            m = dict(m)
            if m["display"] == "count":
                m.update(pass_diff=None, pass_diff_ci=None, mean_diff=None, mean_diff_ci=None,
                         a={"passed": m["a"]["passed"]}, b={"passed": m["b"]["passed"]})
            kept.append(m)
        if c.get("questions"):          # a question's scores only for the evaluators the comparison shows
            shown_names = {m["evaluator"] for m in kept}
            c["questions"] = [{**q, **{arm: {**q[arm], "scores": {k: v for k, v in q[arm]["scores"].items() if k in shown_names}}
                                       for arm in ("a", "b")}} for q in c["questions"]]
        comparisons.append({**c, "metrics": kept})
    return {**{k: v for k, v in evidence.items() if k not in ("numbers", "comparisons")}, "view": "publication",
            "numbers": shown, "comparisons": comparisons, "withheld": withheld}


def fmt(n):
    """A number as the page prints it: a count, or the value with its interval."""
    if n.get("display") == "count" and n.get("count"):
        return f"{n['count']['passed']} of {n['count']['of']}"
    value, ci = n["value"], n.get("ci")
    text = f"{value:g}"
    return text + (f" ({ci['low']:g} to {ci['high']:g})" if ci else "")


def markdown(evidence):
    """`evidence.md`: the same document in prose and tables."""
    by_id = {n["id"]: n for n in evidence["numbers"]}
    out = [f"# Evidence, as of {evidence['as_of']}", "",
           f"Regenerated by `scripts/evidence.py` from `{evidence['results']}` (schema `{evidence['schema']}`). A rate over fewer than "
           f"{evidence['min_n']} questions is a count. Intervals are {evidence['level']:.0%}: Wilson for a rate, a seeded bootstrap for "
           f"a mean or a percentile. A dev number is from a set that was seen in tuning.", ""]
    for c in evidence["comparisons"]:
        a, b = c["arms"]["a"], c["arms"]["b"]
        out += [f"## {c['dataset']} v{c['dataset_version']}, {SPLIT_LABELS[c['split']]}: {a['arm']} and {b['arm']}", "",
                f"{a['arm']} is {a['model_id']}, {b['arm']} is {b['model_id']}. {c['n']} questions, one run of each. "
                + ("Comparable." if c["comparable"] else f"Not comparable: {c['why_not']}."), "",
                f"| Evaluator | n | {a['arm']} passed | {b['arm']} passed | only {a['arm']} | only {b['arm']} | McNemar p | Holm p |",
                "|---|---|---|---|---|---|---|---|"]
        out += [f"| {m['evaluator']}{'' if m['publishable'] else ' (internal)'} | {m['n']} | {m['a']['passed']} | {m['b']['passed']} | "
                f"{m['a_only']} | {m['b_only']} | {m['p']} | {'' if m['holm_p'] is None else m['holm_p']} |" for m in c["metrics"]]
        out += ["", "| Arm | latency p50 s | p95 s | p99 s | model time s (mean) | input tokens (mean) | output tokens (mean) | $ per answered | answered |",
                "|---|---|---|---|---|---|---|---|---|"]
        stem = c["id"].split("-vs-")[0].rsplit(".", 1)[0]
        for arm in (a, b):
            series = stem if arm["arm"] == evalkit.LIVE else f"{stem}.arm-{arm['arm']}"
            cells = [fmt(by_id[i]) if i in by_id else "" for i in (f"{series}.latency.latency_median", f"{series}.latency.latency_p95",
                                                                   f"{series}.latency.latency_p99", f"{series}.model_time.model_time_mean",
                                                                   f"{series}.input_tokens.input_tokens_mean",
                                                                   f"{series}.output_tokens.output_tokens_mean")]
            cost = arm.get("cost") or {}
            out.append(f"| {arm['arm']} | " + " | ".join(cells) + f" | {cost.get('usd_per_answered', '')} | "
                       f"{cost.get('answered', '')} of {cost.get('trials', '')} |")
        out.append("")
    out += ["## Numbers", "", "| Number | n | Value | Publishable | Note |", "|---|---|---|---|---|"]
    out += [f"| {n['id']} | {n['n']} | {fmt(n)} | {'yes' if n['publishable'] else 'no'} | {n['reason']} |" for n in evidence["numbers"]]
    if evidence["missing_arms"]:
        out += ["", "## Pending arms", ""]
        out += [f"- {m['dataset']} v{m['dataset_version']}, {m['split']}: arm {m['arm']}: {m['reason']}" for m in evidence["missing_arms"]]
    out += ["", "## Studies", ""] + [f"- {s['title']}: {s['status']}. {s['reason']}" for s in evidence["studies"]]
    out += ["", "## Note 6", ""] + [f"- {r['stage']}: {r['state']}. {r['runs']}. Waiting on: {r['waiting_on']}." for r in evidence["note6"]]
    if evidence["excluded"]:
        out += ["", "## Left out", ""] + [f"- {e['source']}: {e['reason']}" for e in evidence["excluded"]]
    return "\n".join(out) + "\n"


def dump(document):
    return json.dumps(document, ensure_ascii=False, indent=1) + "\n"


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--results", default=str(evalkit.RESULTS), help="the results folder (default var/evals)")
    p.add_argument("--out", help="where to write evidence.json (default <results>/evidence.json)")
    p.add_argument("--md", help="where to write evidence.md (default beside evidence.json)")
    p.add_argument("--site", help="also write the publication view here (the live résumé's src/data/evidence.json)")
    p.add_argument("--audit", help="the judges' audit records (default evals/judges/audit)")
    p.add_argument("--check", action="store_true",
                   help="exit 1 when a number lacks n, dataset version, date or revision, or the document is malformed")
    p.add_argument("--import-ask-p1", action="store_true", help="also import ask-p1's historical result files, read with git")
    p.add_argument("--live-resume", default=str(Path.home() / "live_resume"), help="a checkout of the live résumé repository")
    p.add_argument("--commit", default=ASK_P1_COMMIT, help="the commit of it to read ask-p1's results at")
    args = p.parse_args(argv)
    evidence = build(args)
    out = Path(args.out or Path(args.results) / "evidence.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(dump(evidence), encoding="utf-8")
    Path(args.md or out.with_suffix(".md")).write_text(markdown(evidence), encoding="utf-8")
    if args.site:
        Path(args.site).parent.mkdir(parents=True, exist_ok=True)
        Path(args.site).write_text(dump(publication(evidence)), encoding="utf-8")
    held = sum(1 for n in evidence["numbers"] if n["split"] == "heldout")
    shown = sum(1 for n in evidence["numbers"] if n["publishable"])
    print(f"{len(evidence['numbers'])} numbers ({held} held-out, {shown} publishable) and {len(evidence['comparisons'])} comparisons "
          f"from {args.results} -> {out}" + (f"; excluded {len(evidence['excluded'])} result files" if evidence["excluded"] else ""))
    for entry in evidence["excluded"]:
        print(f"  excluded {entry['source']}: {entry['reason']}", file=sys.stderr)
    problems = check(evidence) if args.check else []
    for problem in problems:
        print(f"  check: {problem}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
