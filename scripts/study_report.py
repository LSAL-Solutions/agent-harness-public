#!/usr/bin/env python3
"""The report of a pre-registered study session (scripts/run_study.py), by the spec's own rules.

    python scripts/study_report.py var/evals/studies/ask-trajectory-rankers/dev-<stamp>/session.json
    python scripts/study_report.py SESSION --out DIR            # report.json and report.md in DIR (default: beside the session)
    python scripts/study_report.py SESSION --results DIR        # where the result files are, when the session was moved
    python scripts/study_report.py SESSION --spec FILE          # the spec to read, when its path in the session is not this checkout's

It reads the session record, the spec it names and one result file per arm and pass, and writes `report.json` and `report.md`. A
session that did not finish (`stopped`, `failed`), or whose result files are not whole, gets a report that says so and gives no
number and no verdict: a run that did not finish is repeated, not patched.

Notation (the spec's): for an arm and a kind, K, C and R are the euler_frenet, cosine and rerank arms' run-level rates, one per
pass; a run-level right-answer rate is the mean `answer_graded` score of the kind's questions in that run (a run with no answer
scores 0; so does a question whose score is missing), a run-level evidence rate the mean `complete_retrieval` score, a run's
turnover count the number of the kind's questions whose `turnover` score is 1. Everything in the range rule is exact (fractions),
so a tie is a tie. Every table has one line per kind, with n, and a pooled line labelled "decides nothing" after them.

The verdicts, as the spec writes them:

    H1 (multi_step), H2 (what_changed)   confirmed: min(K) > max(R) and min(K) > max(C)
                                         killed: mean(K) <= mean(R), or K worse than R, or K worse than C
                                         inconclusive: anything else
    H3 (single_fact)                     confirmed: K not worse than R and not worse than C; killed: worse than R or than C
    H4 (every kind)                      on turnover counts per run: confirmed: for every kind mean(K) <= mean(R) and <= mean(C), and
                                         on one kind lower than both; killed: on any kind mean(K) is higher than both by 1 or more;
                                         inconclusive: anything else
    overall                              confirmed: H1, H2, H3, H4 all confirmed; killed: any of them killed; inconclusive: else
    "X worse than Y"                     max(X) < min(Y): X's best run is below Y's worst run

The bottleneck rule: the result recorded is "the kernel retrieves more of the trail and the answer step is the bottleneck" for a
kind of what_changed and multi_step on which euler_frenet beats both baselines on `complete_retrieval` by the same min/max rule
while the hypothesis of that kind (H2 for what_changed, H1 for multi_step) is not confirmed. (The spec's sentence read as one
condition, "on what_changed or multi_step but H1 or H2 is not confirmed", can pair a kind with the other kind's hypothesis; the
report gives that reading beside this one as `literal_reading`, and the two agree unless one hypothesis is confirmed and the
other is not.) It is a finding about the answer step, and H1 and H2 keep the verdict the right-answer rule gave.

Statistics, secondary and reported beside the range rule (never used for a verdict): the unit is the question, its score the mean
over its runs. For each kind, a paired bootstrap of the difference in mean right-answer score (10,000 resamples of questions,
seed `freeze.seeds.bootstrap`, 20261208, a 95% percentile interval) for euler_frenet - rerank (primary), euler_frenet - cosine and
rerank - cosine; an exact two-sided McNemar test on the discordant questions, a question being right when it is graded 1 in more
than half of its runs (at least 2 of 3). Holm's adjustment at alpha 0.05 runs over the four euler_frenet vs rerank contrasts that
back the hypotheses: H1, McNemar on multi_step right answers; H2, on what_changed; H3, on single_fact; H4, McNemar on "a turnover
in more than half of its runs" with every kind pooled (a question with no forbidden claim has none). A hypothesis the range rule
confirms and Holm's adjusted p does not take under 0.05 is reported as "confirmed by range, not by test" (for H3, whose contrast
is a test of difference, a p over 0.05 is what no worse looks like; the line says so). Everything else is exploratory.

The judges (`answer_key`, `turnover_judge`) are printed beside as unaudited, and no verdict reads them. Latency, tokens and
cost are reported and not used.

For a held-out session the report also carries the session's lines of the held-out ledger (`EVAL_HELDOUT_LEDGER`, a file outside
the repository): `report.json` and `report.md` hold them, so the commit that adds the report is what records in the repository
that the held-out split was run, once, and how it ended.
"""

import argparse
import hashlib
import json
import sys
from fractions import Fraction
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import evalkit  # noqa: E402
import stats  # noqa: E402
import yaml  # noqa: E402

ROOT = evalkit.ROOT
K, R, C = "euler_frenet", "rerank", "cosine"
ALPHA = 0.05
BOTTLENECK = "the kernel retrieves more of the trail and the answer step is the bottleneck"
BY_BASELINE = ((K, R, "primary"), (K, C, "secondary"), (R, C, "secondary"))
JUDGES = ("answer_key", "turnover_judge")
NOT_BY_TEST = "confirmed by range, not by test"


# ---- the range rule ----

def mean_of(values):
    return Fraction(sum(values), len(values))


def worse(a, b):
    """`a` is worse than `b`: a's best run is below b's worst run."""
    return max(a) < min(b)


def beats(a, b):
    """`a` beats `b` by more than the run-to-run range: a's worst run is above b's best run."""
    return min(a) > max(b)


def win_verdict(k, r, c):
    """H1 and H2: `(verdict, why)` from the three arms' run-level rates (lists, one per pass)."""
    if beats(k, r) and beats(k, c):
        return "confirmed", "min(K) is above max(R) and above max(C)"
    reasons = [text for hit, text in ((mean_of(k) <= mean_of(r), "mean(K) <= mean(R)"), (worse(k, r), "K is worse than R"),
                                      (worse(k, c), "K is worse than C")) if hit]
    if reasons:
        return "killed", " and ".join(reasons)
    return "inconclusive", "K is not past the run-to-run range of both baselines, and not behind them"


def control_verdict(k, r, c):
    """H3: K is no worse than R and no worse than C (two-sided: never inconclusive)."""
    reasons = [text for hit, text in ((worse(k, r), "K is worse than R"), (worse(k, c), "K is worse than C")) if hit]
    return ("killed", " and ".join(reasons)) if reasons else ("confirmed", "K is worse than neither R nor C")


def turnover_verdict(counts):
    """H4: `counts[kind] = {K, R, C}` of the lists of turnover counts per run. Every kind, each on its own."""
    means = {kind: {arm: mean_of(runs) for arm, runs in arms.items()} for kind, arms in counts.items()}
    killers = [kind for kind, m in means.items() if m[K] - m[R] >= 1 and m[K] - m[C] >= 1]
    if killers:
        return "killed", f"on {', '.join(killers)} the mean turnover count per run of K is higher than both baselines' by at least one question"
    never_more = all(m[K] <= m[R] and m[K] <= m[C] for m in means.values())
    lower = [kind for kind, m in means.items() if m[K] < m[R] and m[K] < m[C]]
    if never_more and lower:
        return "confirmed", f"K is at or under both baselines on every kind, and lower than both on {', '.join(lower)}"
    over = [kind for kind, m in means.items() if m[K] > m[R] or m[K] > m[C]]
    return "inconclusive", (f"K is over a baseline on {', '.join(over)}, by less than one question over both" if over
                            else "K is under both baselines on no kind")


def overall_verdict(verdicts):
    if all(v == "confirmed" for v in verdicts.values()):
        return "confirmed"
    if any(v == "killed" for v in verdicts.values()):
        return "killed"
    return "inconclusive"


# ---- the data ----

def score_of(example, name):
    return ((example.get("scores") or {}).get(name) or {}).get("score")


def extra_of(example, name, key):
    value = (((example.get("scores") or {}).get(name) or {}).get("extra") or {}).get(key)
    return value if isinstance(value, int | float) and not isinstance(value, bool) else None


def mean_score(examples, name):
    """The mean of the evaluator's scores over the examples as an exact fraction; a missing score is a question with no
    answer or no retrieval: 0. None for no examples."""
    return Fraction(sum(Fraction(score_of(e, name) or 0) for e in examples), len(examples)) if examples else None


def strict_share(examples):
    """The share of answers right outright: `answer_correct` where the run has it, else the share graded 1."""
    if all(score_of(e, "answer_correct") is not None for e in examples):
        return Fraction(sum(Fraction(score_of(e, "answer_correct")) for e in examples), len(examples))
    return Fraction(sum(score_of(e, "answer_graded") == 1 for e in examples), len(examples))


def turnover_count(examples):
    return sum(score_of(e, "turnover") == 1 for e in examples)


def turnover_rate(examples):
    """Turnovers over the rows that list a forbidden claim (the rows `turnover` scores); None when there are none."""
    scored = [e for e in examples if score_of(e, "turnover") is not None]
    return Fraction(turnover_count(scored), len(scored)) if scored else None


def series(runs):
    return {"runs": list(runs), "min": min(runs), "max": max(runs), "mean": mean_of(runs)}


class Study:
    """A session's results laid out: `cells[arm][pass]` the examples of that arm's run, `kinds` and `ids[kind]`."""

    def __init__(self, spec, session, results):
        self.spec, self.session, self.results = spec, session, results
        self.kinds = list(spec["dataset"]["kinds"])
        self.arms = list(spec["arms"])
        self.passes = list(range(1, session["passes"] + 1))
        self.cells = {arm: {p: results[arm][p]["examples"] for p in self.passes} for arm in self.arms}
        first = self.cells[self.arms[0]][1]
        self.kind_of = {e["id"]: e["kind"] for e in first}
        self.ids = {kind: sorted(i for i, k in self.kind_of.items() if k == kind) for kind in self.kinds}

    def examples(self, arm, p, kind=None):
        return [e for e in self.cells[arm][p] if kind is None or e["kind"] == kind]

    def runs(self, arm, kind, measure):
        """`measure(examples of the kind)` for each pass of the arm."""
        return [measure(self.examples(arm, p, kind)) for p in self.passes]

    def per_question(self, arm, kind, name):
        """`{question: its scores over the passes}` of an evaluator, a missing score 0."""
        found = {}
        for p in self.passes:
            for e in self.examples(arm, p, kind):
                found.setdefault(e["id"], []).append(Fraction(score_of(e, name) or 0))
        return found


def problems_with(spec, session, results):
    """Why a session cannot be reported: it did not finish, or an arm's pass is not a whole result."""
    found = [] if session.get("status") == "finished" else [f"the session's status is {session.get('status')!r}, not 'finished'"]
    ids = None
    for arm in spec["arms"]:
        for p in range(1, session["passes"] + 1):
            result = (results.get(arm) or {}).get(p)
            if result is None:
                found.append(f"no result file for arm {arm}, pass {p}")
                continue
            if result.get("partial") or result.get("examples_run") != result.get("examples_in_split"):
                found.append(f"the result of {arm} pass {p} is partial ({result.get('examples_run')} of {result.get('examples_in_split')})")
            here = sorted(e["id"] for e in result["examples"])
            ids = here if ids is None else ids
            if here != ids:
                found.append(f"the result of {arm} pass {p} has other questions than the first")
    return found


# ---- the tables ----

def table_of(study, measure, with_pooled=True):
    """`{kind: {arm: series}}` of a run-level `measure(examples) -> number`, and a `pooled` entry after the kinds."""
    out = {kind: {arm: series(study.runs(arm, kind, measure)) for arm in study.arms} for kind in study.kinds}
    if with_pooled:
        out["pooled"] = {arm: series(study.runs(arm, None, measure)) for arm in study.arms}
    return out


def shares(study, name, key):
    """The mean of an evaluator's `extra[key]` over a kind's examples in every run, per arm: `{kind: {arm: mean or None}}`."""
    out = {}
    for kind in [*study.kinds, "pooled"]:
        out[kind] = {}
        for arm in study.arms:
            found = [v for p in study.passes for e in study.examples(arm, p, None if kind == "pooled" else kind)
                     if (v := extra_of(e, name, key)) is not None]
            out[kind][arm] = Fraction(sum(Fraction(v) for v in found), len(found)) if found else None
    return out


def turnover_table(study):
    table = {}
    for kind in [*study.kinds, "pooled"]:
        pick = None if kind == "pooled" else kind
        table[kind] = {arm: {**series(study.runs(arm, pick, turnover_count)), "rates": study.runs(arm, pick, turnover_rate),
                             "rows_with_a_forbidden_claim": sum(score_of(e, "turnover") is not None for e in study.examples(arm, 1, pick))}
                       for arm in study.arms}
    return table


def hypotheses_of(study, tables):
    """H1 to H4, overall and the bottleneck rule, each with the numbers it was decided on."""
    right, recall = tables["right_answer"], tables["evidence_recall"]

    def arms_of(table, kind):
        return {arm: table[kind][arm]["runs"] for arm in (K, R, C)}

    out = {}
    for name, kind, rule, text in (("H1", "multi_step", win_verdict, "euler_frenet gets more right answers than rerank and than cosine"),
                                   ("H2", "what_changed", win_verdict, "euler_frenet gets more right answers than rerank and than cosine"),
                                   ("H3", "single_fact", control_verdict, "euler_frenet is no worse than cosine or rerank (the control)")):
        runs = arms_of(right, kind)
        verdict, why = rule(runs[K], runs[R], runs[C])
        out[name] = {"kind": kind, "claim": text, "verdict": verdict, "why": why, "runs": runs}
    counts = {kind: arms_of(tables["turnover"], kind) for kind in study.kinds}
    verdict, why = turnover_verdict(counts)
    out["H4"] = {"kind": "every kind", "claim": "euler_frenet gives fewer or equal turnovers than rerank and than cosine on every kind",
                 "verdict": verdict, "why": why, "runs": counts}
    result = overall_verdict({name: h["verdict"] for name, h in out.items()})
    won = {kind: (lambda runs: beats(runs[K], runs[R]) and beats(runs[K], runs[C]))(arms_of(recall, kind))
           for kind in ("what_changed", "multi_step")}
    pair = {"what_changed": "H2", "multi_step": "H1"}
    kinds = [kind for kind, wins in won.items() if wins and out[pair[kind]]["verdict"] != "confirmed"]
    literal = any(won.values()) and any(out[h]["verdict"] != "confirmed" for h in ("H1", "H2"))
    bottleneck = {"recall_beats_both_baselines": won, "kinds": kinds, "applies": bool(kinds),
                  "recorded": BOTTLENECK if kinds else None, "literal_reading": literal,
                  "recall_runs": {kind: arms_of(recall, kind) for kind in ("what_changed", "multi_step")}}
    return out, {"verdict": result, "by_hypothesis": {n: h["verdict"] for n, h in out.items()}}, bottleneck


# ---- the statistics ----

def right_in_most_runs(scores, passes):
    """Questions graded right (1) in more than half of their runs."""
    return {q for q, runs in scores.items() if sum(s == 1 for s in runs) * 2 > passes}


def contrast(study, a, b, kind, seed):
    """Bootstrap and McNemar of arm `a` against arm `b` on right answers for one kind (None: every kind pooled)."""
    sa, sb = study.per_question(a, kind, "answer_graded"), study.per_question(b, kind, "answer_graded")
    ids = sorted(sa)
    mean_a, mean_b = [float(mean_of(sa[q])) for q in ids], [float(mean_of(sb[q])) for q in ids]
    point, (low, high) = stats.paired_bootstrap(mean_a, mean_b, resamples=stats.RESAMPLES, seed=seed)
    ra, rb = right_in_most_runs(sa, len(study.passes)), right_in_most_runs(sb, len(study.passes))
    a_only, b_only = len(ra - rb), len(rb - ra)
    return {"n": len(ids), "difference": point, "interval": [low, high], "a_right": len(ra), "b_right": len(rb),
            "a_only": a_only, "b_only": b_only, "p": stats.mcnemar_exact(a_only, b_only)}


def turnover_contrast(study, a, b):
    """McNemar on "a turnover in more than half of the question's runs", every kind pooled, `a` against `b`."""
    sa, sb = study.per_question(a, None, "turnover"), study.per_question(b, None, "turnover")
    ra, rb = right_in_most_runs(sa, len(study.passes)), right_in_most_runs(sb, len(study.passes))
    a_only, b_only = len(ra - rb), len(rb - ra)
    return {"n": len(sa), "a_with_turnover": len(ra), "b_with_turnover": len(rb), "a_only": a_only, "b_only": b_only,
            "p": stats.mcnemar_exact(a_only, b_only)}


def statistics_of(study, hypotheses):
    seed = (study.spec["freeze"].get("seeds") or {}).get("bootstrap") or 20261208
    kinds = [*study.kinds, None]
    contrasts = {f"{a} - {b}": {"role": role, "by_kind": {kind or "pooled": contrast(study, a, b, kind, seed) for kind in kinds}}
                 for a, b, role in BY_BASELINE}
    family = [("H1", "multi_step answers", contrasts[f"{K} - {R}"]["by_kind"]["multi_step"]["p"]),
              ("H2", "what_changed answers", contrasts[f"{K} - {R}"]["by_kind"]["what_changed"]["p"]),
              ("H3", "single_fact answers", contrasts[f"{K} - {R}"]["by_kind"]["single_fact"]["p"])]
    turnovers = turnover_contrast(study, K, R)
    family.append(("H4", "turnover in more than half the runs, every kind pooled", turnovers["p"]))
    adjusted = stats.holm([p for *_, p in family])
    holm = {name: {"contrast": what, "p": p, "holm_p": adj, "below_alpha": adj < ALPHA}
            for (name, what, p), adj in zip(family, adjusted, strict=True)}
    for name, entry in holm.items():
        verdict = hypotheses[name]["verdict"]
        entry["reading"] = (NOT_BY_TEST if not entry["below_alpha"] else "confirmed by range and by test") if verdict == "confirmed" else "-"
        entry["note"] = ("a test of difference: a p over 0.05 is what 'no worse' looks like" if name == "H3" else None)
    return {"seed": seed, "resamples": stats.RESAMPLES, "alpha": ALPHA, "contrasts": contrasts, "turnover_contrast": turnovers,
            "holm": holm, "mapping": {"H1": "euler_frenet vs rerank, McNemar, multi_step right answers",
                                      "H2": "euler_frenet vs rerank, McNemar, what_changed right answers",
                                      "H3": "euler_frenet vs rerank, McNemar, single_fact right answers",
                                      "H4": "euler_frenet vs rerank, McNemar, a turnover in more than half of the runs, every kind pooled"},
            "right_in_most_runs": f"graded 1 in more than half of the {len(study.passes)} runs"}


# ---- judges, resources ----

def judges_of(study):
    """The judges' scores beside the measures: unaudited, never used by a verdict."""
    found = {}
    for name in JUDGES:
        if not any(score_of(e, name) is not None for arm in study.arms for p in study.passes for e in study.examples(arm, p)):
            continue

        def measure(examples, name=name):
            scored = [e for e in examples if score_of(e, name) is not None]
            return Fraction(sum(Fraction(score_of(e, name)) for e in scored), len(scored)) if scored else None

        found[name] = {kind: {arm: study.runs(arm, None if kind == "pooled" else kind, measure) for arm in study.arms}
                       for kind in [*study.kinds, "pooled"]}
    return {"audited": False, "reading": "unaudited: printed beside the measures, and no verdict reads it", "judges": found}


def resources_of(study):
    """Latency, tokens, cost and the model's own searches, per arm over every run: reported, not used."""
    out = {}
    for arm in study.arms:
        every = [e for p in study.passes for e in study.examples(arm, p)]
        costs = [e["cost"] for e in every if isinstance(e.get("cost"), int | float)]
        searches = [sum(c.get("name") == "search_knowledge" for c in e.get("tool_calls") or []) for e in every]
        per_run = [{"pass": p, **{name: ((study.results[arm][p].get("summary") or {}).get(name) or {}) for name in
                                  ("latency_s", "retrieval_s", "input_tokens", "output_tokens")}} for p in study.passes]
        out[arm] = {"per_run_summaries": per_run, "trials": len(every), "latency_s": evalkit.latency([e["latency_s"] for e in every if e.get("latency_s") is not None]),
                    "retrieval_s": evalkit.latency([e["retrieval_s"] for e in every if e.get("retrieval_s") is not None]),
                    "input_tokens": evalkit.distribution([e["input_tokens"] for e in every if e.get("input_tokens") is not None]),
                    "output_tokens": evalkit.distribution([e["output_tokens"] for e in every if e.get("output_tokens") is not None]),
                    "input_tokens_total": sum(e["input_tokens"] for e in every if e.get("input_tokens") is not None),
                    "output_tokens_total": sum(e["output_tokens"] for e in every if e.get("output_tokens") is not None),
                    "cost_usd_total": round(sum(costs), 6) if costs else None, "cost_recorded_for": len(costs),
                    "search_knowledge_calls_per_trial": Fraction(sum(searches), len(searches)) if searches else None,
                    "retrieval_errors": sum(bool(e.get("retrieval_error")) for e in every),
                    "answered_by": sorted({m for e in every for m in e.get("models") or []}),
                    "statuses": {s: sum((e.get("status") or "none") == s for e in every) for s in sorted({e.get("status") or "none" for e in every})}}
    return out


# ---- the report ----

def ledger_lines(session, path=None):
    """The held-out ledger's lines for this session (`[]` for a dev session or a ledger that has none; None when the ledger file
    is not there)."""
    if session.get("split") != "heldout":
        return []
    path = Path(path or evalkit.heldout_ledger())
    if not path.is_file():
        return None
    found = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    return [entry for entry in found if entry.get("session") == session.get("session")]


def build(spec, session, results, spec_matches=True, ledger=None):
    """The report as a dict (Fractions in it; `jsonable` makes them numbers)."""
    problems = problems_with(spec, session, results)
    head = {"study": spec["id"], "session": session["session"], "split": session["split"], "status": session["status"],
            "seed": session["seed"], "passes": session["passes"], "arms": list(spec["arms"]),
            "spec": {**session["spec"], "matches_session": spec_matches}, "revision": session.get("checkout_revision"),
            "server_revision": (session.get("server") or {}).get("revision"), "eval_record_hash": session.get("eval_record_hash"),
            "answered_models": session.get("answered_models"), "dataset": session.get("dataset"),
            "agents": {a["name"]: a["agent"] for a in session.get("arms") or []}, "served_corpus": session.get("served_corpus"),
            "ledger": ledger}
    if problems:
        return {**head, "verdict": None, "problems": problems,
                "reading": "no number and no verdict: a session that did not finish is repeated whole, not patched"}
    missing = sorted({K, R, C} - set(spec["arms"]))
    if missing:
        raise SystemExit(f"the hypotheses compare euler_frenet, rerank and cosine: the spec has no arm {', '.join(missing)}")
    study = Study(spec, session, results)
    tables = {"n": {kind: len(study.ids[kind]) for kind in study.kinds},
              "right_answer": table_of(study, lambda ex: mean_score(ex, "answer_graded")),
              "strict": table_of(study, strict_share),
              "evidence_recall": table_of(study, lambda ex: mean_score(ex, "complete_retrieval")),
              "evidence_share": shares(study, "complete_retrieval", "share"),
              "evidence_quote_share": shares(study, "complete_retrieval", "quote_share"),
              "turnover": turnover_table(study)}
    tables["n"]["pooled"] = sum(tables["n"].values())
    hypotheses, overall, bottleneck = hypotheses_of(study, tables)
    return {**head, "verdict": overall["verdict"], "overall": overall, "problems": [], "tables": tables, "hypotheses": hypotheses,
            "bottleneck": bottleneck, "statistics": statistics_of(study, hypotheses), "judges": judges_of(study),
            "resources": resources_of(study)}


def jsonable(value):
    if isinstance(value, Fraction):
        return round(float(value), 6)
    if isinstance(value, dict):
        return {k: jsonable(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [jsonable(v) for v in value]
    return value


# ---- markdown ----

def pct(x):
    return "-" if x is None else format(float(x) * 100, ".1f")


def cell(s, scale=100):
    lo, hi, mean = (float(s["min"]) * scale, float(s["max"]) * scale, float(s["mean"]) * scale)
    return f"{lo:.1f} - {hi:.1f} (mean {mean:.1f})" if scale == 100 else f"{lo:g} - {hi:g} (mean {mean:.2f})"


def markdown_table(report, table, ns, scale=100):
    arms = report["arms"]
    lines = ["| kind | n | " + " | ".join(arms) + " |", "|---|---:|" + "---|" * len(arms)]
    for kind, row in table.items():
        label = kind if kind != "pooled" else "pooled, decides nothing"
        lines.append(f"| {label} | {ns[kind]} | " + " | ".join(cell(row[arm], scale) for arm in arms) + " |")
    return lines


def ledger_markdown(report):
    """The session's ledger lines for `report.md`: what the commit of a held-out report records."""
    if report["split"] != "heldout":
        return []
    found = report.get("ledger")
    if not found:
        return ["The held-out ledger has no line for this session: " + ("its file was not found." if found is None else "it holds none."), ""]
    return ["The session's lines of the held-out ledger (this report's commit is what records them in the repository):", "",
            *[f"    {json.dumps(entry, sort_keys=True)}" for entry in found], ""]


def markdown(report):
    """`report.md`: the verdict first, then every table with each kind on its own line."""
    lines = [f"# {report['study']}: {report['split']} session {report['session']}", "",
             f"Status **{report['status']}**, {report['passes']} passes, seed {report['seed']}, arms {', '.join(report['arms'])}; "
             f"harness {report.get('revision')}, server {report.get('server_revision')}, spec sha256 {report['spec']['sha256'][:12]}"
             f", agents' record {str(report.get('eval_record_hash'))[:12]}, answered by {', '.join(report.get('answered_models') or []) or 'no model id recorded'}.", ""]
    if not report["spec"]["matches_session"]:
        lines += ["The spec file read is not the file the session ran under (its SHA-256 differs): the arms and kinds are read from it.", ""]
    if report["split"] == "dev":
        lines += ["This is the dev split, the tuning split: its numbers size the run-to-run range and guide the kernel; the registered "
                  "verdict is the held-out session's.", ""]
    if report["verdict"] is None:
        return "\n".join(lines + ["## No verdict", "", *[f"- {p}" for p in report["problems"]], "", report["reading"], "", *ledger_markdown(report)])
    tables, ns = report["tables"], report["tables"]["n"]
    lines += [*ledger_markdown(report), f"## Verdict: {report['overall']['verdict']}", ""]
    holm = report["statistics"]["holm"]
    lines += ["| hypothesis | kind | verdict | by the range rule | Holm reading |", "|---|---|---|---|---|"]
    for name, h in report["hypotheses"].items():
        lines.append(f"| {name} | {h['kind']} | **{h['verdict']}** | {h['why']} | {holm[name]['reading']} |")
    lines += ["", f"Overall: {report['overall']['verdict']} ("
              + ", ".join(f"{n} {v}" for n, v in report["overall"]["by_hypothesis"].items()) + ").", ""]
    bn = report["bottleneck"]
    lines += ["### Bottleneck rule", "",
              (f"Recorded: **{bn['recorded']}** (on {', '.join(bn['kinds'])}). It is a finding about the answer step, not support for "
               f"the hypothesis; H1 and H2 keep the verdicts the right-answer rule gave." if bn["applies"]
               else "Not triggered: no kind on which euler_frenet beats both baselines on evidence recall has its hypothesis unconfirmed."
               + (" Read as one sentence, without pairing each kind with its own hypothesis, the rule would apply."
                  if bn["literal_reading"] else "")), ""]
    lines += ["## Right answers (`answer_graded`, mean score of the kind's questions, %)", "",
              "Each cell is the lowest - highest of the runs' rates, and their mean.", "", *markdown_table(report, tables["right_answer"], ns), "",
              "### Strict (share of answers graded right, `answer_correct`)", "", *markdown_table(report, tables["strict"], ns), "",
              "## Evidence recall (`complete_retrieval`: every required document in the context, %)", "",
              *markdown_table(report, tables["evidence_recall"], ns), "",
              "Share of required documents that reached the context (`extra.share`) and of the quoted lines (`extra.quote_share`), mean over runs, %:", "",
              "| kind | n | " + " | ".join(f"{a} doc / quote" for a in report["arms"]) + " |", "|---|---:|" + "---|" * len(report["arms"])]
    for kind in tables["evidence_share"]:
        lines.append(f"| {kind if kind != 'pooled' else 'pooled, decides nothing'} | {ns[kind]} | " + " | ".join(
            f"{pct(tables['evidence_share'][kind][a])} / {pct(tables['evidence_quote_share'][kind][a])}" for a in report["arms"]) + " |")
    lines += ["", "## Turnovers (`turnover`: lower is better; questions per run whose answer states a forbidden claim as current)", "",
              "| kind | n | " + " | ".join(f"{a}: count per run (min - max, mean); rate" for a in report["arms"]) + " |",
              "|---|---:|" + "---|" * len(report["arms"])]
    for kind, row in tables["turnover"].items():
        label = kind if kind != "pooled" else "pooled, decides nothing"
        lines.append(f"| {label} | {ns[kind]} | " + " | ".join(
            f"{'/'.join(str(r) for r in row[a]['runs'])} ({row[a]['min']} - {row[a]['max']}, mean {float(row[a]['mean']):.2f}); "
            f"{pct(mean_of([r for r in row[a]['rates'] if r is not None])) if any(r is not None for r in row[a]['rates']) else '-'}% of "
            f"{row[a]['rows_with_a_forbidden_claim']} rows" for a in report["arms"]) + " |")
    lines += ["", "## Hypotheses, with the runs they were decided on", ""]
    for name, h in report["hypotheses"].items():
        lines.append(f"- **{name}** ({h['kind']}): {h['claim']}. **{h['verdict']}**: {h['why']}.")
        if name == "H4":
            for kind, runs in h["runs"].items():
                lines.append(f"  - {kind}: " + "; ".join(f"{arm} {runs[arm]}" for arm in (K, R, C)))
        else:
            lines.append("  - runs (%): " + "; ".join(f"{arm} " + ", ".join(pct(x) for x in h["runs"][arm]) for arm in (K, R, C)))
    st = report["statistics"]
    lines += ["", "## Statistics (secondary; the verdicts above come from the range rule)", "",
              f"Paired bootstrap of the difference in mean right-answer score, {st['resamples']} resamples of questions, seed {st['seed']}, "
              f"95% percentile interval, in points. McNemar: exact, two-sided, on the questions {st['right_in_most_runs']}.", ""]
    for name, c in st["contrasts"].items():
        a, b = name.split(" - ")
        lines += [f"### {name} ({c['role']}{'' if c['role'] == 'primary' else ', exploratory'})", "",
                  f"| kind | n | difference (95% interval) | {a} only right | {b} only right | McNemar p |", "|---|---:|---|---:|---:|---:|"]
        for kind, v in c["by_kind"].items():
            lines.append(f"| {kind if kind != 'pooled' else 'pooled, decides nothing'} | {v['n']} | {v['difference'] * 100:+.1f} "
                         f"({v['interval'][0] * 100:+.1f} to {v['interval'][1] * 100:+.1f}) | {v['a_only']} | {v['b_only']} | {v['p']:.4f} |")
        lines.append("")
    lines += ["### Holm over the four euler_frenet vs rerank contrasts that back H1 to H4", "",
              "| hypothesis | contrast | p | Holm-adjusted p | reading |", "|---|---|---:|---:|---|"]
    for name, h in st["holm"].items():
        lines.append(f"| {name} | {h['contrast']} | {h['p']:.4f} | {h['holm_p']:.4f} | {h['reading']}{' (' + h['note'] + ')' if h['note'] else ''} |")
    lines += ["", "## Judges (unaudited: beside the measures, in no verdict)", ""]
    judged = report["judges"]["judges"]
    if not judged:
        lines.append("No judge scored this session.")
    for name, table in judged.items():
        lines += [f"**{name}** (run-level mean score, one per pass; unaudited)", "", "| kind | " + " | ".join(report["arms"]) + " |",
                  "|---|" + "---|" * len(report["arms"])]
        for kind, row in table.items():
            lines.append(f"| {kind if kind != 'pooled' else 'pooled, decides nothing'} | " + " | ".join(
                ", ".join(pct(x) for x in row[a]) for a in report["arms"]) + " |")
        lines.append("")
    lines += ["## Latency, tokens and cost (reported, not used)", "",
              "| arm | trials | latency p50 / p95 s | retrieval p50 / p95 s | input tokens mean | output tokens mean | cost USD | searches by the model per trial | statuses |",
              "|---|---:|---|---|---:|---:|---:|---:|---|"]
    for arm, r in report["resources"].items():
        lines.append(f"| {arm} | {r['trials']} | {r['latency_s']['p50']} / {r['latency_s']['p95']} | {r['retrieval_s']['p50']} / "
                     f"{r['retrieval_s']['p95']} | {r['input_tokens']['mean']} | {r['output_tokens']['mean']} | "
                     f"{r['cost_usd_total'] if r['cost_usd_total'] is not None else 'not recorded'} | "
                     f"{'-' if r['search_knowledge_calls_per_trial'] is None else format(float(r['search_knowledge_calls_per_trial']), '.2f')} | {r['statuses']} |")
    return "\n".join(lines) + "\n"


# ---- reading a session, and the command line ----

def spec_path_of(session, override=None):
    path = Path(override or session["spec"]["path"])
    return path if path.is_absolute() else ROOT / path


def read_results(session, root):
    return {arm: {int(p): evalkit.read_result(Path(root) / rel) for p, rel in passes.items()} for arm, passes in session["results"].items()}


def report_session(session_path, *, out=None, results=None, spec=None):
    """Write `report.json` and `report.md` for a session record; returns `(report, json path, markdown path)`."""
    session_path = Path(session_path)
    try:
        session = json.loads(session_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise SystemExit(f"{session_path} is not a session record: {error}") from None
    path = spec_path_of(session, spec)
    try:
        raw = path.read_bytes()
    except OSError as error:
        raise SystemExit(f"the spec the session ran under ({path}) cannot be read: {error}; give --spec FILE") from None
    document = yaml.safe_load(raw)
    recorded = Path(session.get("results_root") or "")
    root = Path(results) if results else recorded if recorded.is_dir() else session_path.parents[3] if len(session_path.parents) > 3 else session_path.parent
    try:
        found = read_results(session, root)
    except (OSError, ValueError) as error:
        raise SystemExit(f"a result file the session names cannot be read from {root} ({error}): give --results DIR") from None
    report = build(document, session, found, hashlib.sha256(raw).hexdigest() == session["spec"]["sha256"], ledger_lines(session))
    folder = Path(out) if out else session_path.parent
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "report.json").write_text(json.dumps(jsonable(report), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (folder / "report.md").write_text(markdown(report), encoding="utf-8")
    return report, folder / "report.json", folder / "report.md"


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("session", help="a session record (var/evals/studies/<id>/<split>-<stamp>/session.json)")
    p.add_argument("--out", help="where report.json and report.md go (default: beside the session)")
    p.add_argument("--results", help="the results folder the session's file names are under (default: the session's own)")
    p.add_argument("--spec", help="the spec file to read (default: the path the session records)")
    args = p.parse_args(argv)
    try:
        report, json_path, md_path = report_session(args.session, out=args.out, results=args.results, spec=args.spec)
    except SystemExit as stop:
        if stop.code not in (None, 0):
            print(stop.code, file=sys.stderr)
            return 2
        return 0
    print(f"{json_path}\n{md_path}")
    if report["verdict"] is None:
        print("no verdict: " + "; ".join(report["problems"]), file=sys.stderr)
        return 1
    print(f"verdict: {report['verdict']} ({', '.join(f'{n} {v}' for n, v in report['overall']['by_hypothesis'].items())})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
