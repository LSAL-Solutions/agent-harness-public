#!/usr/bin/env python3
"""Calibrate an LLM judge against a person's labels: does the judge agree with Leo, and where does it not?

A judge (evals/judges/) is a model's opinion until it is checked against a person's. Leo labels 50 to 100 runs himself;
this builds the tooling around that, in three steps:

    # 1. Sample runs from dev result files (var/evals/...) into a file to label. Only runs the judge scored, and no verdict
    #    in the file: a label should be Leo's own, not a reaction to the judge's.
    python scripts/calibrate_judge.py sample --judge groundedness -n 60 --results var/evals/ask-grounding@1/dev/*.json \\
        --out var/evals/calibration/groundedness-labels.jsonl

    #    Leo opens the file and fills each row's "label" with "pass" or "fail" (leave it null to skip a row), and
    #    writes in "note" what decides it: the claim that isn't in the evidence, or why the answer is fine.

    # 2. Agreement of the judge with his labels: n, accuracy, Cohen's kappa, the confusion matrix, the disagreements.
    python scripts/calibrate_judge.py report --labels var/evals/calibration/groundedness-labels.jsonl --fold all \\
        --disagreements var/evals/calibration/groundedness-disagreements.jsonl

    # 3. Put the disagreements in the judge's few-shot file (evals/judges/fewshot/<judge>.jsonl), where the judge reads
    #    them as worked examples. Then run the judge again and report on the other fold.
    python scripts/calibrate_judge.py fewshot --labels var/evals/calibration/groundedness-labels.jsonl --judge groundedness

**Folds.** `sample` assigns each row to fold `a` or `b`. `fewshot` writes the disagreements of fold `a` only, so the judge is
not then measured on the examples it was shown: report on fold `b` (`--fold b`) after adding few-shot, and on fold `a`
only to see how the judge was before. A kappa measured on the examples the judge learned from says nothing.

**Dev data only.** A sample is drawn from dev result files, and `fewshot` refuses a row from a held-out run: the held-out
split is never read to change anything, the judge's prompt included (docs/EVALS.md).

LangSmith annotation queues would do step 1's labelling in a UI, but the org has no active plan, so the labels are a file.
"""

import argparse
import json
import random
import sys
from datetime import UTC, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import evalkit  # noqa: E402

ROOT = evalkit.ROOT
LABELS = ("pass", "fail")
FOLDS = ("a", "b")
JUDGES = ("groundedness", "answer_quality")


def relative(path):
    try:
        return str(Path(path).resolve().relative_to(ROOT))
    except ValueError:
        return str(Path(path).resolve())


def cohens_kappa(pairs):
    """Cohen's kappa of `(first, second)` label pairs: (observed agreement - agreement by chance) / (1 - agreement by
    chance). 1 is perfect agreement, 0 what two raters with these label rates would reach by luck, below 0 worse than luck.
    None when chance agreement is 1 (both always say the same one label: nothing to measure)."""
    n = len(pairs)
    if not n:
        return None
    observed = sum(a == b for a, b in pairs) / n
    labels = {x for pair in pairs for x in pair}
    chance = sum((sum(a == k for a, _ in pairs) / n) * (sum(b == k for _, b in pairs) / n) for k in labels)
    return None if chance == 1 else round((observed - chance) / (1 - chance), 4)


def agreement(pairs):
    """`{n, accuracy, kappa, confusion, human_pass_rate, judge_pass_rate}` for `(human, judge)` label pairs; `confusion`
    is `{human label: {judge label: count}}`."""
    confusion = {h: {j: sum(1 for a, b in pairs if (a, b) == (h, j)) for j in LABELS} for h in LABELS}
    n = len(pairs)
    return {"n": n, "accuracy": round(sum(a == b for a, b in pairs) / n, 4) if n else None, "kappa": cohens_kappa(pairs),
            "confusion": confusion, "human_pass_rate": round(sum(a == "pass" for a, _ in pairs) / n, 4) if n else None,
            "judge_pass_rate": round(sum(b == "pass" for _, b in pairs) / n, 4) if n else None}


def verdict_of(score):
    """The judge's label from its score: 1 is pass, 0 is fail, and a judge that couldn't answer has none."""
    return None if score is None else ("pass" if score >= evalkit.PASS_AT else "fail")


def candidates(paths, judge):
    """`(file, result, example)` for each example of each dev result file that has an answer and a score from `judge`."""
    found = []
    for path in paths:
        result = evalkit.read_result(path)
        if result.get("split") == "heldout":
            raise SystemExit(f"{path} is a held-out run: a judge is calibrated on dev results only (docs/EVALS.md)")
        for example in result["examples"]:
            score = ((example.get("scores") or {}).get(judge) or {}).get("score")
            if example.get("answer") and score is not None:
                found.append((path, result, example))
    return found


def sample(args):
    """Write the labeling file; returns its rows."""
    pool = candidates(args.results, args.judge)
    if not pool:
        raise SystemExit(f"no example in those results has an answer and a {args.judge} score: run scripts/run_evals.py with "
                         "--judge first (on the dev split)")
    by_kind = {}
    for item in pool:
        by_kind.setdefault(item[2]["kind"], []).append(item)
    rng = random.Random(args.seed)
    for items in by_kind.values():
        rng.shuffle(items)
    chosen, kinds = [], sorted(by_kind)
    while len(chosen) < args.n and any(by_kind.values()):        # round robin over the kinds: every kind is in the sample
        for kind in kinds:
            if by_kind[kind] and len(chosen) < args.n:
                chosen.append(by_kind[kind].pop())
    judge = evalkit.functions("judges", [args.judge])[args.judge]
    datasets, made = {}, []
    for index, (path, result, example) in enumerate(chosen):
        if result["dataset"] not in datasets:
            datasets[result["dataset"]] = evalkit.dataset(result["dataset"])[1]
        row = next((r for r in datasets[result["dataset"]] if r["id"] == example["id"]), {"reference": {}})
        run = {**example, "notes": result.get("context", {}).get("notes")}
        record = judge._record(run)
        made.append({
            "id": f"{Path(path).stem}:{example['id']}", "judge": args.judge, "fold": FOLDS[index % 2],
            "dataset": result["dataset"], "dataset_version": result["dataset_version"], "split": result["split"],
            "example_id": example["id"], "kind": example["kind"], "source_file": relative(path),
            "question": record["question"], "answer": record["answer"], "evidence": judge.evidence_of(record),
            "reference": judge._expected(judge._reference(row)) if hasattr(judge, "_expected") else "",
            "label": None, "note": ""})
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in made), encoding="utf-8")
    counts = {k: sum(r["kind"] == k for r in made) for k in kinds}
    print(f"{len(made)} runs to label in {out} (by kind {counts}; seed {args.seed}).\n"
          'Fill each row\'s "label" with "pass" or "fail" (null skips it) and its "note" with what decides it. The judge\'s own '
          "verdict is not in the file.", file=sys.stderr)
    return made


def read_labels(path):
    if not Path(path).is_file():
        raise SystemExit(f"no labels file {path}: scripts/calibrate_judge.py sample writes one to label")
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def judged(rows, results_root=None):
    """The labelled rows with the judge's verdict beside the person's: `[(row, human, judge_verdict, judge_reason)]`, and the
    counts of rows skipped for no label, a label that isn't pass or fail, or a judge that has no score."""
    found, skipped, cache = [], {"unlabelled": 0, "bad_label": 0, "no_judge_score": 0}, {}
    for row in rows:
        label = row.get("label")
        if label is None or label == "":
            skipped["unlabelled"] += 1
            continue
        if str(label).lower() not in LABELS:
            skipped["bad_label"] += 1
            continue
        path = Path(row["source_file"])
        path = path if path.is_absolute() else (Path(results_root) / path.name if results_root else ROOT / path)
        result = cache.setdefault(str(path), evalkit.read_result(path))
        example = next((e for e in result["examples"] if e["id"] == row["example_id"]), None)
        score = ((example or {}).get("scores") or {}).get(row["judge"]) or {}
        verdict = verdict_of(score.get("score"))
        if verdict is None:
            skipped["no_judge_score"] += 1
            continue
        found.append((row, str(label).lower(), verdict, score.get("comment", "")))
    return found, skipped


def report(args):
    """Agreement of the judge with the labels; returns the report dict."""
    rows = read_labels(args.labels)
    if args.judge:
        rows = [r for r in rows if r["judge"] == args.judge]
    if args.fold != "all":
        rows = [r for r in rows if r.get("fold") == args.fold]
    found, skipped = judged(rows, args.results_root)
    out = {"judge": args.judge or sorted({r["judge"] for r in rows}), "fold": args.fold, "labels_file": relative(args.labels),
           **agreement([(h, j) for _, h, j, _ in found]), "skipped": skipped}
    out["by_kind"] = {k: agreement([(h, j) for r, h, j, _ in found if r["kind"] == k]) for k in sorted({r["kind"] for r, *_ in found})}
    disagreements = [{**{k: r[k] for k in ("id", "judge", "fold", "kind", "question", "answer", "note")}, "human": h, "judge_verdict": j,
                      "judge_reason": reason} for r, h, j, reason in found if h != j]
    out["disagreements"] = len(disagreements)
    if args.disagreements:
        path = Path(args.disagreements)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(d, ensure_ascii=False) + "\n" for d in disagreements), encoding="utf-8")
    c = out["confusion"]
    print(f"judge {out['judge']}, fold {args.fold}: n={out['n']}  accuracy={out['accuracy']}  kappa={out['kappa']}  "
          f"(skipped {skipped})\n"
          f"                 judge pass   judge fail\n  human pass   {c['pass']['pass']:>8}     {c['pass']['fail']:>8}\n"
          f"  human fail   {c['fail']['pass']:>8}     {c['fail']['fail']:>8}\n"
          f"  pass rate: human {out['human_pass_rate']}, judge {out['judge_pass_rate']}; {len(disagreements)} disagreements"
          + (f" in {args.disagreements}" if args.disagreements else ""))
    if out["n"] and out["n"] < 50:
        print(f"note: n={out['n']} is small: a kappa from fewer than 50 labels moves a lot with one label", file=sys.stderr)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return out


def fewshot(args):
    """Append the disagreements of `--fold` to the judge's few-shot file; returns the rows written."""
    rows = [r for r in read_labels(args.labels) if r["judge"] == args.judge and r.get("fold") == args.fold]
    held = [r["id"] for r in rows if r.get("split") == "heldout"]
    if held:
        raise SystemExit(f"{held[0]} is from a held-out run: the judge's few-shot examples come from dev results only")
    found, _ = judged(rows, args.results_root)
    path = args.file or evalkit.EVALS / "judges" / "fewshot" / f"{args.judge}.jsonl"
    path = Path(path)
    kept = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()] if path.is_file() else []
    seen = {(k["question"], k["answer"]) for k in kept}
    added = []
    for row, human, verdict, _ in found:
        if human == verdict or (row["question"], row["answer"]) in seen:
            continue
        added.append({"question": row["question"], "answer": row["answer"], "evidence": row["evidence"],
                      "reference": row.get("reference", ""), "verdict": human,
                      "reason": row.get("note") or f"A person who knows the corpus judged this {human}.",
                      "source": row["id"], "added": datetime.now(UTC).strftime("%Y-%m-%d")})
    if not added:
        print("no new disagreements on this fold: the few-shot file is unchanged", file=sys.stderr)
        return []
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.writelines(json.dumps(a, ensure_ascii=False) + "\n" for a in added)
    bare = sum(1 for a in added if a["reason"].startswith("A person who knows"))
    print(f"{len(added)} examples added to {relative(path)}" + (f" ({bare} without a note: a reason makes a better example)" if bare else "")
          + f". Run the judge again, and report on the other fold: --fold {'b' if args.fold == 'a' else 'a'}.", file=sys.stderr)
    return added


def parser():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="command", required=True)
    s = sub.add_parser("sample", help="write a file of runs to label")
    s.add_argument("--judge", choices=JUDGES, required=True)
    s.add_argument("--results", nargs="+", required=True, help="dev result files (var/evals/<dataset>@<v>/dev/*.json)")
    s.add_argument("-n", type=int, default=60, help="how many runs (Leo labels 50 to 100)")
    s.add_argument("--seed", type=int, default=1)
    s.add_argument("--out", required=True)
    r = sub.add_parser("report", help="the judge's agreement with the labels")
    r.add_argument("--labels", required=True)
    r.add_argument("--judge", choices=JUDGES)
    r.add_argument("--fold", choices=[*FOLDS, "all"], default="all")
    r.add_argument("--disagreements", help="write the rows where the judge and the person differ")
    r.add_argument("--out", help="write the report as JSON")
    r.add_argument("--results-root", help="where the result files are, when the paths in the labels no longer are")
    f = sub.add_parser("fewshot", help="add fold a's disagreements to the judge's few-shot file")
    f.add_argument("--labels", required=True)
    f.add_argument("--judge", choices=JUDGES, required=True)
    f.add_argument("--fold", choices=FOLDS, default="a")
    f.add_argument("--file", help="the few-shot file (default evals/judges/fewshot/<judge>.jsonl)")
    f.add_argument("--results-root")
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        {"sample": sample, "report": report, "fewshot": fewshot}[args.command](args)
    except SystemExit as stop:
        if stop.code not in (None, 0):
            print(stop.code, file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
