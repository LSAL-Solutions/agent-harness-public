#!/usr/bin/env python3
"""Leo's Langfuse annotation queues, as code: the score configs and queues he labels in, and the filler that puts eval answers in
them by the review-by-exception rules of docs/plans/0002-model-evals.md section 4.

    python scripts/langfuse_queue.py setup [--dry-run]            # score configs, then queues, by name; nothing is deleted
    python scripts/langfuse_queue.py fill RESULT.json... [--dry-run] [--cap 40] [--per-rubric 10] [--seed S] [--all-runs]

`setup` reads `evals/langfuse/review.json`: five score configs (one per rubric Leo labels: answer_correctness three-way,
groundedness, answer_quality, turnover, evidence_complete) and four queues: "Leo: review by exception" (all five configs) and an
audit queue per audited rubric, "Leo: audit: answer_correctness", "Leo: audit: groundedness" and "Leo: audit: answer_quality" (each
tied to its one config). A config or queue it made ends its description with `[as code: evals/langfuse/review.json]`; it updates
only such a config (a rubric's text, its categories) and reports one of the same name without the tag as a conflict. The API has
no queue update and no delete: a queue whose configs differ from the file is reported, and changed in the UI. A queue named under
`retired_queues` (the one audit queue these replaced) is emptied of its pending items, which this script put there, and renamed or
removed in the UI; completed items, which carry labels, stay.

`fill` reads result files (`var/evals/<dataset>@<version>/<split>/*.json`) and adds each answer's trace to a queue:

    exception   an answer with at least one disagreement signal, lowest confidence first (most signals), ties in a seeded order, and
                no more than `--cap` in the queue in all (default 40): the rest are counted as unresolved and listed in the ledger,
                never dropped silently. The signals are the ones a result file carries until the jury (WP4) exists:
                  judges_disagree           groundedness and answer_quality passed and failed the same answer
                  judge_vs_code:<judge>     a judge's verdict differs from answer_correct (declined, for a question to decline)
                  judge_none:<judge>        a judge ran and could not answer (a None score), which is never a pass
                  retrieval_disagree        the served read-back and the in-process retrieval disagree on hit_at_k
                Confidence class: no signal is high, one medium, two or more low.
    audit       per audited rubric, a seeded random sample of `--per-rubric` (default 10) answers whatever the confidence, in that
                rubric's own queue, stratified by arm and confidence class (a round robin over the arm x class cells in a seeded
                order), never from `--exclude` (the threshold fold, once there is one), never an answer already in the exception
                queue, and never one answer in two audit queues: 30 answers read, one label each.

The rule is a function `rule(example) -> {"signals": [...], "confidence": 0..1}` in `RULES`; `--rule jury` is where WP4's per-item
jury record plugs in (it refuses until a result carries one). A held-out result is refused: held-out items go only to a held-out
project, which is not set up. Of several results for the same dataset, split, arm and ranker only the newest is read, unless
`--all-runs`. An item already in a queue (any status) is not added again. Items go in lowest confidence first, so the oldest
queue item is the one the judges are least sure of. Each fill writes a ledger (`--ledger`, default `var/evals/queues/`): what was
queued and why, what was already there, what the cap left out. It is a local file, and Langfuse shows Leo none of the reasons.

Endpoints, checked against the langfuse SDK (5.3.0, `langfuse/api/`):

    GET   api/public/score-configs               score_configs/raw_client.py       list (page, limit)
    POST  api/public/score-configs               name, dataType, categories [{label, value}], description
    PATCH api/public/score-configs/{id}          name, categories, description, isArchived
    GET   api/public/annotation-queues           annotation_queues/raw_client.py   list_queues (page, limit)
    POST  api/public/annotation-queues           name, description, scoreConfigIds
    GET   api/public/annotation-queues/{id}/items       list_queue_items (status, page, limit): objectId, objectType, status
    DELETE api/public/annotation-queues/{id}/items/{itemId}   delete_queue_item (a retired queue's pending items)
    POST  api/public/annotation-queues/{id}/items       create_queue_item: objectId, objectType TRACE | OBSERVATION | SESSION
"""

import argparse
import hashlib
import json
import sys
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import evalkit  # noqa: E402
import langfuse_dashboards as ld  # noqa: E402
import langfuse_push as lfp  # noqa: E402

REVIEW = ld.DEFINITIONS / "review.json"
TAG = "[as code: evals/langfuse/review.json]"
EXCEPTION = "Leo: review by exception"
JUDGES = ("groundedness", "answer_quality")
CODE_VERDICTS = ("answer_correct", "declined")        # the code scorers: the first with a score is the answer's verdict
CLASSES = ("low", "medium", "high")                   # lowest confidence first


def load_review(path=None):
    return json.loads(Path(path or REVIEW).read_text(encoding="utf-8"))


# ---- setup: score configs and queues ----

def config_body(config):
    body = {"name": config["name"], "dataType": config["dataType"], "description": ld.described(config["description"], TAG)}
    if config.get("categories"):
        body["categories"] = config["categories"]
    return body


def sync_configs(lf, configs, say, dry_run=False):
    """Create or update each score config by name; returns `({name: id}, {created, updated, unchanged, conflicts})`."""
    found = {c["name"]: c for c in ld.listed(lf, "/api/public/score-configs", limit=100)}
    ids, count = {}, {"created": 0, "updated": 0, "unchanged": 0, "conflicts": 0}
    for config in configs:
        body, have = config_body(config), found.get(config["name"])
        if have is not None and (TAG not in (have.get("description") or "") or have.get("dataType") != body["dataType"]):
            count["conflicts"] += 1
            say(f"  score config {config['name']}: CONFLICT, one of that name exists that is not ours or has another data type: left alone")
            continue
        if have is not None and ld.matches({k: v for k, v in body.items() if k != "dataType"}, have) and not have.get("isArchived"):
            count["unchanged"] += 1
            ids[config["name"]] = have["id"]
            say(f"  score config {config['name']}: unchanged")
            continue
        verb = "updated" if have else "created"
        count[verb] += 1
        say(f"  score config {config['name']}: {'would be ' if dry_run else ''}{verb} ({config['dataType'].lower()})")
        if dry_run:
            ids[config["name"]] = (have or {}).get("id")
        elif have is None:
            ids[config["name"]] = ld.sent(lf, "POST", "/api/public/score-configs", body, f"score config {config['name']}", say)["id"]
        else:
            patch = {k: v for k, v in body.items() if k != "dataType"} | {"isArchived": False}
            ids[config["name"]] = ld.sent(lf, "PATCH", f"/api/public/score-configs/{have['id']}", patch, f"score config {config['name']}", say)["id"]
    return ids, count


def sync_queues(lf, queues, config_ids, say, dry_run=False):
    """Create each queue by name with its score configs; returns `({name: id}, {created, unchanged, conflicts})`. A queue cannot be updated by the API."""
    found = {q["name"]: q for q in ld.listed(lf, "/api/public/annotation-queues")}
    ids, count = {}, {"created": 0, "unchanged": 0, "conflicts": 0}
    for queue in queues:
        wanted = sorted(config_ids.get(n) or f"(new {n})" for n in queue["score_configs"])
        have = found.get(queue["name"])
        if have is not None:
            ids[queue["name"]] = have["id"]
            if TAG not in (have.get("description") or "") or sorted(have.get("scoreConfigIds") or []) != wanted:
                count["conflicts"] += 1
                say(f"  queue        {queue['name']}: DIFFERS from review.json (not ours, or other score configs): the API cannot update a queue; change it in the UI")
            else:
                count["unchanged"] += 1
                say(f"  queue        {queue['name']}: unchanged")
            continue
        count["created"] += 1
        say(f"  queue        {queue['name']}: {'would be ' if dry_run else ''}created ({len(wanted)} score configs)")
        if not dry_run:
            body = {"name": queue["name"], "description": ld.described(queue["description"], TAG), "scoreConfigIds": wanted}
            ids[queue["name"]] = ld.sent(lf, "POST", "/api/public/annotation-queues", body, f"queue {queue['name']}", say)["id"]
    return ids, count


def audit_queues(review):
    """`{rubric: queue name}` of the audit queues in the file: a queue with an `audit` rubric."""
    return {q["audit"]: q["name"] for q in review["queues"] if q.get("audit")}


def retire_queues(lf, names, say, dry_run=False):
    """Empty each retired queue of its PENDING items (this script put them there) and say what is left for the UI. The API can neither
    rename nor delete a queue, and an item already completed carries a label, so it stays. Returns the number of items removed."""
    found = {q["name"]: q for q in ld.listed(lf, "/api/public/annotation-queues")}
    removed = 0
    for name in names:
        have = found.get(name)
        if have is None:
            continue
        if TAG not in (have.get("description") or ""):
            say(f"  retired      {name}: not ours: left alone")
            continue
        items = [i for i in ld.listed(lf, f"/api/public/annotation-queues/{have['id']}/items") if i.get("status") == "PENDING"]
        for item in items:
            if not dry_run:
                response = lf.call("DELETE", f"/api/public/annotation-queues/{have['id']}/items/{item['id']}")
                if response.status_code >= 400:
                    raise SystemExit(f"emptying {name} failed: {lfp._said(response)}")
        removed += len(items)
        say(f"  retired      {name}: {'would remove' if dry_run else 'removed'} {len(items)} pending items; rename or remove the queue in the UI (the API cannot)")
    return removed


# ---- the rule: what makes an answer unsure ----

def verdict(entry):
    """A score entry as pass (True) or fail (False); None when it has no score (a judge that could not answer, a scorer with nothing to score)."""
    score = (entry or {}).get("score")
    return None if score is None else score >= 0.5


def code_verdict(scores):
    for name in CODE_VERDICTS:
        found = verdict(scores.get(name))
        if found is not None:
            return found
    return None


def signal_rule(example):
    """The signals of an answer, from the scores a result file carries: `{"signals": [...], "confidence": 0..1}`. Confidence is
    1 / (1 + signals), so the order is the count of signals; the class is high with none, medium with one, low with more."""
    scores = example.get("scores") or {}
    signals, judged = [], {j: verdict(scores.get(j)) for j in JUDGES}
    if all(j in scores for j in JUDGES) and None not in judged.values() and judged["groundedness"] != judged["answer_quality"]:
        signals.append("judges_disagree")
    code = code_verdict(scores)
    for judge in JUDGES:
        if judge in scores and scores[judge].get("score") is None:
            signals.append(f"judge_none:{judge}")
        elif code is not None and judged[judge] is not None and judged[judge] != code:
            signals.append(f"judge_vs_code:{judge}")
    served, local = ((scores.get(n) or {}).get("extra") or {} for n in ("served_retrieval", "retrieval"))
    if "hit_at_k" in served and "hit_at_k" in local and (served["hit_at_k"] >= 0.5) != (local["hit_at_k"] >= 0.5):
        signals.append("retrieval_disagree")
    return {"signals": signals, "confidence": 1 / (1 + len(signals))}


def jury_rule(example):
    """WP4's rule: the jury's confidence class and verdicts per item. Not built: no result carries a `jury` record yet."""
    if "jury" not in example:
        raise SystemExit("--rule jury: this result has no jury record (WP4, scripts/judge_batch.py, is not built); use --rule signals")
    raise SystemExit("--rule jury: the jury record's shape is WP4's to define; map it to {signals, confidence} here")


RULES = {"signals": signal_rule, "jury": jury_rule}


def klass_of(signals):
    return "high" if not signals else "medium" if len(signals) == 1 else "low"


# ---- what is read, and what is chosen ----

def seeded(seed, *parts):
    """A stable order key: the same seed and parts give the same number on every machine."""
    return hashlib.sha256("\n".join([str(seed), *map(str, parts)]).encode()).hexdigest()


def read_results(paths, all_runs=False, say=print):
    """The result files, as `(path, result)`: dev results only, and the newest per dataset, version, split, arm and ranker unless `all_runs`."""
    found = {}
    for path in paths:
        for file in sorted(Path(path).rglob("*.json")) if Path(path).is_dir() else [Path(path)]:
            result = evalkit.read_result(file)
            if "examples" not in result or "split" not in result:
                continue
            if result["split"] == "heldout":
                say(f"  skipped      {file.name}: held-out; its items go only to a held-out project, which is not set up")
                continue
            key = (result["dataset"], result["dataset_version"], result["split"], evalkit.arm_label(result))
            found.setdefault(key, []).append((result["date"], str(file), file, result))
    chosen = []
    for key, runs in sorted(found.items()):
        runs.sort(key=lambda r: r[:2])
        for run in (runs if all_runs else runs[-1:]):
            chosen.append((run[2], run[3]))
        if not all_runs and len(runs) > 1:
            say(f"  newest only  {key[0]}@{key[1]}/{key[3]}: {runs[-1][2].name} ({len(runs) - 1} older run(s) left)")
    return chosen


def candidates_of(results, rule):
    """Every example with a run, as a dict: trace id, where it came from, the rule's signals and class, the rubrics it can be audited on."""
    out = []
    for path, result in results:
        arm = evalkit.arm_label(result)
        for e in result["examples"]:
            if not e.get("run_id"):
                continue
            assessed = rule(e)
            scores = e.get("scores") or {}
            out.append({"trace_id": lfp.trace_id_of(e["run_id"]), "example_id": e["id"], "kind": e.get("kind"),
                        "dataset": f"{result['dataset']}@{result['dataset_version']}", "split": result["split"], "arm": arm,
                        "result": path.name, "signals": assessed["signals"], "confidence": assessed["confidence"],
                        "klass": klass_of(assessed["signals"]),
                        "rubrics": ["answer_correctness"] * (code_verdict(scores) is not None)
                        + [j for j in JUDGES if verdict(scores.get(j)) is not None]})
    return out


def pick_exception(cands, seed, room):
    """The flagged answers, lowest confidence first (a seeded order within a confidence), and the `room` the cap leaves: `(queued, over_cap)`."""
    flagged = sorted((c for c in cands if c["signals"]), key=lambda c: (c["confidence"], seeded(seed, "exception", c["trace_id"])))
    return flagged[:max(room, 0)], flagged[max(room, 0):]


def pick_audit(cands, seed, per_rubric, rubrics, excluded=frozenset(), room=None):
    """A seeded stratified sample: for each audited rubric `per_rubric` answers (`room[rubric]` when a queue already holds some; fewer when
    the pool is short), drawn round robin over the arm x confidence-class cells of the answers that can be labelled on that rubric, never
    twice across the rubrics, never from `excluded`. The rubric with the fewest answers to draw from goes first, and a pool too short for
    all of them is shared out evenly. Returns `[(candidate, rubric)]` in draw order."""
    taken, picked, room, done = set(), [], room or {}, set()
    pool = lambda r: sum(1 for c in cands if r in c["rubrics"] and c["trace_id"] not in excluded)   # noqa: E731
    for rubric in sorted(rubrics, key=pool):                  # the scarcest rubric first, so a short pool is not drained by another
        cells = defaultdict(list)
        for c in cands:
            if rubric in c["rubrics"] and c["trace_id"] not in excluded and c["trace_id"] not in taken:
                cells[(c["arm"], c["klass"])].append(c)
        for cell in cells.values():
            cell.sort(key=lambda c: seeded(seed, "audit", rubric, c["trace_id"]))
        order = sorted(cells, key=lambda k: seeded(seed, "cell", rubric, *k))
        # a short pool is shared out: no rubric takes more than its share of what the rubrics still to draw can use between them
        ahead = [r for r in rubrics if r not in done]
        usable = {c["trace_id"] for c in cands if c["trace_id"] not in excluded and c["trace_id"] not in taken and any(r in c["rubrics"] for r in ahead)}
        want, drawn = min(room.get(rubric, per_rubric), -(-len(usable) // len(ahead))), 0
        done.add(rubric)
        while drawn < want and any(cells[k] for k in order):
            for key in order:
                if cells[key] and drawn < want:
                    c = cells[key].pop(0)
                    taken.add(c["trace_id"])
                    picked.append((c, rubric))
                    drawn += 1
    return picked


# ---- the queues' items ----

def queue_items(lf, queue_id):
    """The object ids already in a queue, any status."""
    return {i["objectId"] for i in ld.listed(lf, f"/api/public/annotation-queues/{queue_id}/items")}


def add_items(lf, queue_id, traces, say, dry_run=False):
    """Add traces to a queue in order; returns `(added, failed)` trace ids. A failure of one (a trace Langfuse does not know) does not stop the rest."""
    added, failed = [], []
    for trace_id in traces:
        if dry_run:
            added.append(trace_id)
            continue
        response = lf.call("POST", f"/api/public/annotation-queues/{queue_id}/items", json={"objectId": trace_id, "objectType": "TRACE"})
        (added if response.status_code < 400 else failed).append(trace_id)
        if response.status_code >= 400:
            say(f"  failed       trace {trace_id[:8]}: {lfp._said(response)}")
    return added, failed


def fill(lf, results, review, *, rule="signals", cap=None, per_rubric=None, seed="langfuse-queue-v1", exclude=(), dry_run=False,
         say=print, ledger_dir=None, now=None):
    """Put the results' answers in the exception queue and the audit queues by the rules above. Returns the ledger (also written unless dry run)."""
    limits = review["limits"]
    cap, per_rubric = cap or limits["exception_cap"], per_rubric or limits["audit_per_rubric"]
    audits = {r: name for r, name in audit_queues(review).items() if r in limits["audit_rubrics"]}
    queues = {q["name"]: q["id"] for q in ld.listed(lf, "/api/public/annotation-queues")}
    for name in (EXCEPTION, *audits.values()):
        if name not in queues:
            raise SystemExit(f"the queue {name!r} does not exist: run `langfuse_queue.py setup` first")
    if rule not in RULES:
        raise SystemExit(f"--rule {rule}: one of {', '.join(RULES)}")
    cands = candidates_of(results, RULES[rule])
    seen = {name: queue_items(lf, queues[name]) for name in (EXCEPTION, *audits.values())}
    in_audit = set().union(*(seen[name] for name in audits.values()))
    fresh = [c for c in cands if c["trace_id"] not in seen[EXCEPTION] | in_audit]
    say(f"  answers      {len(cands)} with a trace, {len(cands) - len(fresh)} already queued; signals: "
        + (", ".join(f"{k} {v}" for k, v in sorted(Counter(s.split(':')[0] for c in cands for s in c['signals']).items())) or "none"))
    say("  confidence   " + ", ".join(f"{k} {n}" for k, n in ((k, sum(1 for c in cands if c['klass'] == k)) for k in CLASSES)))

    excluded = {c["trace_id"] for c in cands if c["trace_id"] in exclude or c["example_id"] in exclude}
    queued, over = pick_exception(fresh, seed, cap - len(seen[EXCEPTION]))
    in_exception = {c["trace_id"] for c in queued} | seen[EXCEPTION]
    room = {r: max(per_rubric - len(seen[name]), 0) for r, name in audits.items()}
    drawn = pick_audit(cands, seed, per_rubric, list(audits), frozenset(in_exception | in_audit | excluded), room)

    ledger = {"date": (now or datetime.now(UTC)).strftime("%Y-%m-%dT%H:%M:%SZ"), "rule": rule, "seed": seed, "cap": cap,
              "audit_per_rubric": per_rubric, "dry_run": dry_run, "results": [p.name for p, _ in results],
              "exception": {"queued": [], "over_cap": [], "already": len(seen[EXCEPTION])}, "audit": {}}
    added, failed = add_items(lf, queues[EXCEPTION], [c["trace_id"] for c in queued], say, dry_run)
    ledger["exception"]["queued"] = [entry(c, c["signals"]) for c in queued if c["trace_id"] in added]
    ledger["exception"]["over_cap"] = [entry(c, c["signals"]) for c in over]
    ledger["exception"]["failed"] = failed
    verb = "would queue" if dry_run else "queued"
    say(f"  exception    {verb} {len(ledger['exception']['queued'])} (cap {cap}, {len(seen[EXCEPTION])} already there), "
        f"{len(over)} flagged left over the cap (unresolved), by class: {dict(Counter(c['klass'] for c in queued))}")
    for rubric, name in audits.items():
        mine = [c for c, r in drawn if r == rubric]
        added_a, failed_a = add_items(lf, queues[name], [c["trace_id"] for c in mine], say, dry_run)
        ledger["audit"][rubric] = {"queue": name, "already": len(seen[name]), "failed": failed_a,
                                   "queued": [entry(c, [rubric]) for c in mine if c["trace_id"] in added_a]}
        say(f"  audit        {name}: {verb} {len(ledger['audit'][rubric]['queued'])} of {per_rubric} ({len(seen[name])} already there), "
            f"by arm: {dict(Counter(c['arm'] for c in mine))}, by class: {dict(Counter(c['klass'] for c in mine))}")
    if ledger_dir is not None and not dry_run:
        out = Path(ledger_dir)
        out.mkdir(parents=True, exist_ok=True)
        path = out / f"{ledger['date'].replace(':', '').replace('-', '')}-{rule}.json"
        path.write_text(json.dumps(ledger, ensure_ascii=False, indent=1), encoding="utf-8")
        say(f"  ledger       {path}")
    return ledger


def entry(c, why):
    return {"trace_id": c["trace_id"], "example_id": c["example_id"], "dataset": c["dataset"], "arm": c["arm"], "kind": c["kind"],
            "class": c["klass"], "why": why}


# ---- the command ----

def main(argv=None, env=None, client=None, say=print):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="command", required=True)
    s = sub.add_parser("setup", help="create or update the score configs and queues")
    s.add_argument("--dry-run", action="store_true")
    f = sub.add_parser("fill", help="add result files' answers to the queues")
    f.add_argument("results", nargs="+", help="result files, or folders of them (var/evals/...)")
    f.add_argument("--dry-run", action="store_true", help="print what would be queued; add nothing")
    f.add_argument("--rule", default="signals", choices=sorted(RULES))
    f.add_argument("--cap", type=int, help="the exception queue's size in all (default review.json's exception_cap, 40)")
    f.add_argument("--per-rubric", type=int, help="the size of each rubric's audit queue (default review.json's audit_per_rubric, 10)")
    f.add_argument("--seed", default="langfuse-queue-v1", help="the audit's and the order's seed: the same inputs and seed queue the same answers")
    f.add_argument("--exclude", help="a file of example ids or trace ids never audited (the threshold fold)")
    f.add_argument("--all-runs", action="store_true", help="read every result given, not the newest per dataset, split and arm")
    f.add_argument("--ledger", default="var/evals/queues", help="where the ledger of a fill goes")
    args = p.parse_args(argv)
    review = load_review()
    try:
        public_key, secret_key, base_url, _ = lfp.settings("dev", env)
    except SystemExit as missing:
        if not getattr(args, "dry_run", False):
            raise
        say(f"dry run, no credentials ({missing.code}): {len(review['score_configs'])} score configs, {len(review['queues'])} queues in the file")
        return 0
    lf = lfp.Langfuse(base_url, public_key, secret_key, client)
    say(f"{base_url}" + (" (dry run: nothing is written)" if args.dry_run else ""))
    try:
        if args.command == "setup":
            ids, _ = sync_configs(lf, review["score_configs"], say, args.dry_run)
            sync_queues(lf, review["queues"], ids, say, args.dry_run)
            retire_queues(lf, review.get("retired_queues", []), say, args.dry_run)
            return 0
        results = read_results(args.results, args.all_runs, say)
        if not results:
            raise SystemExit("no dev result files to read")
        excluded = set(Path(args.exclude).read_text().split()) if args.exclude else set()
        fill(lf, results, review, rule=args.rule, cap=args.cap, per_rubric=args.per_rubric, seed=args.seed,
             exclude=excluded, dry_run=args.dry_run, say=say, ledger_dir=args.ledger)
    except lfp.Failed as error:
        raise SystemExit(f"Langfuse at {lf.base} could not be reached: {error}") from None
    except SystemExit as stop:
        if stop.code in (None, 0):
            return 0
        print(stop.code, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
