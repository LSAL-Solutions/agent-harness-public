"""scripts/evidence.py v2: intervals and counts by the minimum n, what is publishable and why, the comparison of two arms,
dollars per answered question, what is not there yet, the publication view, and the shape of evidence.json."""

import argparse
import hashlib
import json
import re

from evals_support import load

evidence = load("scripts/evidence.py", "evidence_v2")
kit = load("scripts/evalkit.py", "evalkit_v2")
SHA = "a" * 64
QUESTION_TEXT = "WHAT IS THE SECRET QUESTION TEXT"      # a question's words never reach the evidence


def example(i, kind, passes, *, latency=2.0, tokens=(1000, 100), status="success", answer="an answer", grounding=None, judge=None,
            served=None):
    scores = {"answer_correct": {"score": float(passes)}}
    if grounding is not None:
        scores["number_grounding"] = {"score": grounding}
    if judge is not None:
        scores["groundedness"] = {"score": float(judge), "extra": {"judge": "groundedness", "model": "claude-sonnet-5-5", "prompt": "v1", "fewshot": 0}}
    if served is not None:
        scores["served_retrieval"] = {"score": served, "extra": {"k": 5, "recall_at_5": served, "hit_at_k": 1.0 if served else 0.0}}
    return {"id": f"d.q{i}", "kind": kind, "question": QUESTION_TEXT, "answer": answer, "status": status, "latency_s": latency,
            "input_tokens": tokens[0], "output_tokens": tokens[1], "model_s": latency / 2, "ttft_s": 0.5, "scores": scores,
            "started_at": "2026-12-08T10:00:00Z"}


def write(root, stamp, examples, *, arm="haiku", model="claude-haiku-5-5", split="dev", revision="rev000000000", code="code00000000",
          sha=SHA, version="1", partial=False, dataset="d"):
    names = sorted({n for e in examples for n in e["scores"]})
    summary = {"n": len(examples), "evaluators": kit.summarize(examples, names),
               **{m: kit.distribution([e[m] for e in examples if e.get(m) is not None]) for m in kit.MEASURES
                  if m not in ("retrieval_s", "server_duration_s")},
               "revision": revision, "models": {"agent": None, "answered": [model], "judge": ["claude-sonnet-5-5"]}, "date": "x"}
    path = root / f"{dataset}@{version}" / split / f"{stamp}-{revision}-{arm}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "dataset": dataset, "dataset_version": version, "dataset_sha256": sha, "split": split, "date": f"2026-12-{stamp[6:8]}T10:00:00Z",
        "revision": revision, "arm": arm, "agent": f"resume-ask-eval-{arm}", "eval_record_hash": "h" * 64, "mode": "server",
        "partial": partial, "retrieval": {"code_revision": code, "corpus_commit": "c" * 40}, "summary": summary, "examples": examples}))
    return path


def build(root, **more):
    return evidence.build(argparse.Namespace(**{"results": str(root), "import_ask_p1": False, "live_resume": "", "commit": "x",
                                                "audit": str(root / "no-audit"), **more}))


def by_id(document):
    return {n["id"]: n for n in document["numbers"]}


# ---- the minimum n: a count under it, a Wilson interval over it ----

def test_a_rate_over_fewer_than_min_n_questions_prints_as_a_count_and_one_over_it_carries_a_wilson_interval(tmp_path):
    small = [example(i, "number", i < 7) for i in range(12)]
    write(tmp_path / "small", "20261208T100000Z", small)
    big = [example(i, "number", i < 21) for i in range(40)]
    write(tmp_path / "big", "20261208T100000Z", big)
    few = by_id(build(tmp_path / "small"))["d@1.dev.arm-haiku.answer_correct.pass_rate"]
    assert few["display"] == "count" and few["count"] == {"passed": 7, "of": 12} and few["ci"] is None and few["publishable"]
    assert "7 of 12" in few["reason"] and "count_only" in few["flags"]
    many = by_id(build(tmp_path / "big"))["d@1.dev.arm-haiku.answer_correct.pass_rate"]
    low, high = evidence.stats.wilson(21, 40)
    assert many["display"] == "rate" and many["count"] == {"passed": 21, "of": 40} and many["value"] == 0.525
    assert many["ci"]["method"] == "Wilson score" and many["ci"]["low"] == round(low, 4) and many["ci"]["high"] == round(high, 4)
    assert many["n"] == 40 and many["n_trials"] == 40 and many["k"] == 1


def test_a_mean_of_shares_under_the_minimum_n_is_withheld_because_it_has_no_count_to_print(tmp_path):
    examples = [example(i, "number", True, grounding=0.5 if i % 2 else 1.0) for i in range(12)]
    write(tmp_path, "20261208T100000Z", examples)
    numbers = by_id(build(tmp_path))
    mean = numbers["d@1.dev.arm-haiku.number_grounding.mean"]
    assert mean["publishable"] is False and "under 30" in mean["reason"] and mean["display"] == "value"
    assert numbers["d@1.dev.arm-haiku.number_grounding.pass_rate"]["count"] == {"passed": 6, "of": 12}      # the count stands in


def test_a_share_over_the_minimum_n_that_is_not_binary_gets_a_seeded_bootstrap_interval_that_does_not_move(tmp_path):
    examples = [example(i, "number", True, grounding=[1.0, 0.5, 0.0, 1.0][i % 4]) for i in range(40)]
    write(tmp_path, "20261208T100000Z", examples)
    first = by_id(build(tmp_path))["d@1.dev.arm-haiku.number_grounding.mean"]
    assert first["display"] == "rate" and first["value"] == 0.625
    assert first["ci"]["low"] < 0.625 < first["ci"]["high"] and "bootstrap" in first["ci"]["method"]
    assert by_id(build(tmp_path))["d@1.dev.arm-haiku.number_grounding.mean"]["ci"] == first["ci"]
    other = [example(i, "number", True, grounding=[1.0, 0.5, 0.0, 1.0][i % 4]) for i in range(40)]
    write(tmp_path / "x", "20261208T100000Z", other + [example(99, "number", True)])
    assert by_id(build(tmp_path / "x"))["d@1.dev.arm-haiku.answer_correct.pass_rate"]["ci"]["method"] == "Wilson score"


# ---- percentiles, tokens and dollars ----

def test_latency_percentiles_carry_a_bootstrap_interval_and_a_tail_that_is_the_slowest_answer_says_so(tmp_path):
    examples = [example(i, "number", True, latency=1.0 + i) for i in range(20)]
    write(tmp_path, "20261208T100000Z", examples)
    numbers = by_id(build(tmp_path))
    p50, p99 = numbers["d@1.dev.arm-haiku.latency.latency_median"], numbers["d@1.dev.arm-haiku.latency.latency_p99"]
    assert p50["value"] == 10.0 and p50["ci"]["low"] <= 10.0 <= p50["ci"]["high"] and p50["direction"] == "lower"
    assert p99["value"] == 20.0 and "tail_is_max" in p99["flags"] and "slowest answer" in p99["reason"]
    assert "tail_is_max" not in p50["flags"]


def test_dollars_per_answered_question_price_every_trial_and_divide_by_the_answered_ones(tmp_path):
    answered = [example(i, "number", True, tokens=(10_000, 1_000)) for i in range(4)]
    refused = [example(4, "number", False, tokens=(10_000, 0), status="refused", answer="")]
    write(tmp_path, "20261208T100000Z", [*answered, *refused])
    cost = by_id(build(tmp_path))["d@1.dev.arm-haiku.cost.usd_per_answered"]
    spent = 5 * (10_000 * 0.10 / 1e6) + 4 * (1_000 * 0.50 / 1e6)                   # the refused run's tokens stay in the numerator
    assert cost["value"] == round(spent / 4, 6) and cost["answered"] == 4 and cost["trials"] == 5
    assert "$0.10" in cost["basis"] and "upper bound" in cost["basis"] and cost["publishable"]
    sonnet = tmp_path / "s"
    write(sonnet, "20261208T100000Z", answered, model="claude-sonnet-5-5", arm="sonnet")
    assert by_id(build(sonnet))["d@1.dev.arm-sonnet.cost.usd_per_answered"]["value"] == round(4 * (10_000 * 2 + 1_000 * 10) / 1e6 / 4, 6)


def test_a_local_model_costs_no_cash_and_a_run_that_did_not_say_its_tokens_is_not_priced(tmp_path):
    write(tmp_path / "local", "20261208T100000Z", [example(i, "number", True) for i in range(3)], arm="super", model="nemotron-3-super")
    local = by_id(build(tmp_path / "local"))["d@1.dev.arm-super.cost.usd_per_answered"]
    assert local["value"] == 0.0 and "no cash price" in local["basis"]
    silent = [example(0, "number", True), {**example(1, "number", True), "input_tokens": None}]
    write(tmp_path / "silent", "20261208T100000Z", silent)
    assert "d@1.dev.arm-haiku.cost.usd_per_answered" not in by_id(build(tmp_path / "silent"))        # None is not 0
    write(tmp_path / "unknown", "20261208T100000Z", [example(0, "number", True)], model="claude-future-9")
    assert "d@1.dev.arm-haiku.cost.usd_per_answered" not in by_id(build(tmp_path / "unknown"))     # no price is guessed


# ---- publishable, and why ----

def test_a_dev_number_is_publishable_with_its_label_and_a_held_out_one_has_nothing_to_qualify(tmp_path):
    write(tmp_path, "20261208T100000Z", [example(i, "number", True) for i in range(40)], split="dev")
    write(tmp_path, "20261209T100000Z", [example(i, "number", True) for i in range(40)], split="heldout")
    numbers = by_id(build(tmp_path))
    dev, held = numbers["d@1.dev.arm-haiku.answer_correct.pass_rate"], numbers["d@1.heldout.arm-haiku.answer_correct.pass_rate"]
    assert dev["publishable"] and "dev_seen_in_tuning" in dev["flags"] and "seen in tuning" in dev["reason"]
    assert held["publishable"] and "dev_seen_in_tuning" not in held["flags"] and "seen in tuning" not in held["reason"]
    assert held["seen_in_tuning"] is False and "k1" in held["flags"]


def test_a_judge_number_is_internal_without_an_audit_record_that_matches_the_judge(tmp_path):
    examples = [example(i, "number", True, judge=i % 3 != 0) for i in range(40)]
    write(tmp_path, "20261208T100000Z", examples)
    judged = by_id(build(tmp_path))["d@1.dev.arm-haiku.groundedness.pass_rate"]
    assert judged["publishable"] is False and "no audit record" in judged["reason"] and "unaudited_judge" in judged["flags"]
    audit = tmp_path / "audit"
    audit.mkdir()
    record = {"rubric": "groundedness", "model_ids": ["claude-sonnet-5-5"], "prompt": "v1", "fewshot": 0, "n_audit": 30, "audit_id": "audit-1"}
    (audit / "groundedness.json").write_text(json.dumps(record))
    audited = by_id(build(tmp_path, audit=str(audit)))["d@1.dev.arm-haiku.groundedness.pass_rate"]
    assert audited["publishable"] and audited["judge"]["audit_id"] == "audit-1" and audited["judge"]["n_audit"] == 30
    (audit / "groundedness.json").write_text(json.dumps({**record, "prompt": "v2"}))             # another prompt: another judge
    assert by_id(build(tmp_path, audit=str(audit)))["d@1.dev.arm-haiku.groundedness.pass_rate"]["publishable"] is False


def test_a_result_with_no_harness_revision_is_left_out_and_check_fails_on_it(tmp_path, capsys):
    write(tmp_path, "20261208T100000Z", [example(0, "number", True)], revision="unknown")
    document = build(tmp_path)
    assert not document["numbers"] and "no single harness revision" in document["excluded"][0]["reason"]
    assert evidence.main(["--results", str(tmp_path), "--check"]) == 1
    assert "harness revision" in capsys.readouterr().err


def test_a_read_back_that_failed_is_said_beside_the_served_retrieval_number(tmp_path):
    examples = [example(i, "number", True, served=1.0) for i in range(3)]
    examples[1]["served_error"] = "no retrieve-first block"
    write(tmp_path, "20261208T100000Z", examples)
    served = by_id(build(tmp_path))["d@1.dev.arm-haiku.served_retrieval.recall_at_5"]
    assert "served_read_failed" in served["flags"] and "failed for 1 of 3" in served["reason"] and served["served_failed"] == 1


# ---- the run before ----

def test_a_run_before_that_another_runner_revision_scored_is_shown_and_not_compared(tmp_path):
    older = [example(i, "number", i < 10) for i in range(40)]
    newer = [example(i, "number", i < 30) for i in range(40)]
    write(tmp_path, "20261208T100000Z", older, code="old000000000")
    write(tmp_path, "20261208T110000Z", newer, code="new000000000")
    previous = by_id(build(tmp_path))["d@1.dev.arm-haiku.answer_correct.pass_rate"]["previous"]
    assert previous["value"] == 0.25 and previous["comparable"] is False and previous["regressed"] is None
    assert "old000000000" in previous["why"] and "new000000000" in previous["why"]
    write(tmp_path / "same", "20261208T100000Z", older, code="same00000000")
    write(tmp_path / "same", "20261208T110000Z", newer, code="same00000000")
    same = by_id(build(tmp_path / "same"))["d@1.dev.arm-haiku.answer_correct.pass_rate"]["previous"]
    assert same["regressed"] is False and "comparable" not in same and same["change"] == 0.5
    write(tmp_path / "worse", "20261208T100000Z", newer, code="same00000000")
    write(tmp_path / "worse", "20261208T110000Z", older, code="same00000000")
    assert by_id(build(tmp_path / "worse"))["d@1.dev.arm-haiku.answer_correct.pass_rate"]["previous"]["regressed"] is True


# ---- two arms ----

def pair(root, a_passes, b_passes, *, kind_of=lambda i: "number", **b_more):
    write(root, "20261208T100000Z", [example(i, kind_of(i), p, latency=2.0 + i % 3, tokens=(20_000, 500)) for i, p in enumerate(a_passes)], arm="a1")
    write(root, "20261208T100100Z", [example(i, kind_of(i), p, latency=60.0 + i, tokens=(18_000, 900)) for i, p in enumerate(b_passes)],
          arm="b1", model="nemotron-3-super", **b_more)


def test_two_arms_are_compared_by_question_with_mcnemar_a_paired_interval_and_where_each_lost(tmp_path):
    a = [True] * 8 + [True, True, True, True, True, False, False, False, False, False] + [False] * 22      # 40 questions
    b = [True] * 8 + [False, False, False, False, False, True, True, True, True, True] + [False] * 22
    b[18], b[19] = True, True
    pair(tmp_path, a, b, kind_of=lambda i: "number" if i % 2 else "decline")
    (comparison,) = build(tmp_path)["comparisons"]
    metric = comparison["metrics"][0]
    assert comparison["id"] == "d@1.dev.a1-vs-b1" and comparison["comparable"] and comparison["n"] == 40 and comparison["k"] == 1
    assert (metric["a"]["passed"], metric["b"]["passed"]) == (13, 15)
    assert (metric["a_only"], metric["b_only"], metric["both"], metric["neither"]) == (5, 7, 8, 20)
    assert metric["p"] == round(evidence.stats.mcnemar_exact(5, 7), 4) and metric["leader"] is None
    assert metric["pass_diff"] == -0.05 and metric["pass_diff_ci"]["low"] < -0.05 < metric["pass_diff_ci"]["high"]
    assert metric["display"] == "rate" and sum(metric["lost"]["a"].values()) == 7 and sum(metric["lost"]["b"].values()) == 5
    assert set(metric["lost"]["a"]) <= {"number", "decline"} and metric["holm_p"] == metric["p"]
    assert comparison["latency"]["latency_p50"]["leader"] == "a" and comparison["latency"]["latency_p50"]["diff"] < 0
    assert comparison["arms"]["a"]["cost"]["usd_per_answered"] == 0.00225 and comparison["arms"]["b"]["cost"]["usd_per_answered"] == 0.0
    assert comparison["arms"]["b"]["provider"] == "local, served by vLLM" and comparison["arms"]["a"]["input_tokens_mean"] == 20_000


def test_a_clear_difference_between_arms_is_named_and_holm_adjusts_the_primary_family(tmp_path):
    pair(tmp_path, [True] * 40, [True] * 25 + [False] * 15)
    (comparison,) = build(tmp_path)["comparisons"]
    metric = comparison["metrics"][0]
    assert metric["a_only"] == 15 and metric["b_only"] == 0 and metric["leader"] == "a" and metric["p"] < 0.001
    assert metric["holm_p"] == metric["p"]                       # a family of one: nothing to adjust


def test_under_the_minimum_n_a_comparison_is_counts_and_the_site_gets_no_percent_difference(tmp_path):
    pair(tmp_path, [True, True, True, False, True, True, True, True], [True, False, True, False, False, True, True, True])
    document = build(tmp_path)
    metric = document["comparisons"][0]["metrics"][0]
    assert metric["display"] == "count" and metric["a_only"] == 2 and metric["b_only"] == 0 and metric["p"] == 0.5 and metric["pass_diff"] == 0.25
    site = evidence.publication(document)["comparisons"][0]["metrics"][0]
    assert site["pass_diff"] is None and site["pass_diff_ci"] is None and site["a"] == {"passed": 7} and site["a_only"] == 2


def test_arms_are_not_compared_across_revisions_runner_versions_or_questions(tmp_path):
    pair(tmp_path / "r", [True] * 5, [True] * 5, revision="other0000000")
    pair(tmp_path / "c", [True] * 5, [True] * 5, code="other0000000")
    pair(tmp_path / "q", [True] * 5, [True] * 4)
    pair(tmp_path / "s", [True] * 5, [True] * 5, sha="b" * 64)
    reasons = {name: build(tmp_path / name)["comparisons"][0] for name in "rcqs"}
    assert all(c["comparable"] is False and c["publishable"] is False for c in reasons.values())
    assert "harness revisions" in reasons["r"]["why_not"] or "different" in reasons["r"]["why_not"]
    assert "runner revisions" in reasons["c"]["why_not"] and "questions are not the same" in reasons["q"]["why_not"]
    assert "different dataset files" in reasons["s"]["why_not"]


def test_a_judge_comparison_is_internal_until_the_judge_is_audited_and_only_audited_code_scorers_join_holms_family(tmp_path):
    examples = lambda passes, judge: [example(i, "number", p, grounding=1.0 if p else 0.0, judge=judge) for i, p in enumerate(passes)]
    write(tmp_path, "20261208T100000Z", examples([True] * 6, True), arm="a1")
    write(tmp_path, "20261208T100100Z", examples([True, True, True, False, False, False], True), arm="b1")
    (comparison,) = build(tmp_path)["comparisons"]
    metrics = {m["evaluator"]: m for m in comparison["metrics"]}
    assert metrics["groundedness"]["publishable"] is False and "unaudited_judge" in metrics["groundedness"]["flags"]
    assert metrics["groundedness"]["holm_p"] is None
    assert metrics["answer_correct"]["holm_p"] is not None and metrics["number_grounding"]["holm_p"] is not None
    assert metrics["answer_correct"]["holm_p"] >= metrics["answer_correct"]["p"]


def test_an_in_process_retrieval_is_not_compared_between_arms_since_the_model_does_not_change_it(tmp_path):
    ex = lambda passes: [{**example(i, "number", p), "scores": {"retrieval": {"score": 1.0}, "answer_correct": {"score": float(p)}}}
                         for i, p in enumerate(passes)]
    write(tmp_path, "20261208T100000Z", ex([True] * 4), arm="a1")
    write(tmp_path, "20261208T100100Z", ex([True] * 4), arm="b1", model="nemotron-3-super")
    assert [m["evaluator"] for m in build(tmp_path)["comparisons"][0]["metrics"]] == ["answer_correct"]


# ---- what is not there yet ----

def test_an_arm_that_one_dataset_has_and_another_lacks_is_listed_as_missing_and_a_study_runs_until_every_arm_reports(tmp_path):
    for stamp, arm, dataset in (("20261208T100000Z", "a1", "g"), ("20261208T100100Z", "b1", "g"), ("20261208T100200Z", "a1", "h")):
        write(tmp_path, stamp, [example(i, "number", True) for i in range(3)], arm=arm, dataset=dataset)
    document = build(tmp_path)
    assert document["missing_arms"] == [{"dataset": "h", "dataset_version": "1", "split": "dev", "arm": "b1",
                                         "reason": "no complete run of this arm on this split yet"}]
    series = {("ask-retrieval", "1", "dev", "server", "cosine", "live"): []}
    (study,) = evidence.studies_of(series)
    assert study["status"] == "running" and study["rankers"] == {"cosine": ["dev"], "rerank": [], "euler_frenet": []}
    assert "Pre-registered" in study["what"]
    assert "no complete heldout run" in study["reason"]
    series = {("ask-retrieval", "1", "heldout", "server", r, "live"): [] for r in ("cosine", "rerank", "euler_frenet")}
    assert evidence.studies_of(series)[0]["status"] == "reported"


def test_the_datasets_the_numbers_come_from_are_listed_with_their_size_by_split_when_the_checkout_has_that_version(tmp_path):
    sha = kit.dataset("ask-grounding")[0]["examples_sha256"]
    write(tmp_path, "20261208T100000Z", [example(i, "number", True) for i in range(3)], dataset="ask-grounding", sha=sha)
    write(tmp_path, "20261208T100100Z", [example(i, "number", True) for i in range(3)], dataset="ask-grounding", sha=sha, version="0", arm="x")
    (dataset,) = build(tmp_path)["datasets"]
    assert dataset["name"] == "ask-grounding" and dataset["version"] == "1" and dataset["n"] == {"dev": 27, "heldout": 27}
    assert dataset["n_by_kind"]["dev"] == {"number": 13, "name": 3, "decline": 11} and dataset["examples_sha256"] == sha


def test_note6_has_every_stage_and_a_stage_with_no_input_says_no_data_and_what_it_waits_on(tmp_path):
    write(tmp_path, "20261208T100000Z", [example(i, "number", True) for i in range(3)])
    rows = {r["stage"]: r for r in build(tmp_path)["note6"]}
    assert list(rows) == ["Offline evals", "Release gate", "Tuning ledger", "Online evals", "Human oversight", "Cost and context"]
    assert rows["Offline evals"]["state"] == "partial" and rows["Cost and context"]["state"] == "partial"
    assert all(rows[s]["state"] == "no_data" and rows[s]["has"] is None for s in ("Release gate", "Tuning ledger", "Online evals", "Human oversight"))
    assert "CI gate" in rows["Release gate"]["waiting_on"] and rows["Offline evals"]["metrics"] == ["M9", "M10", "M2"]
    assert build(tmp_path / "empty")["note6"][0]["state"] == "no_data"


def test_an_input_that_evidence_py_has_no_reader_for_is_not_silently_ignored(tmp_path, capsys):
    write(tmp_path, "20261208T100000Z", [example(i, "number", True) for i in range(3)])
    (tmp_path / "ledger.jsonl").write_text("{}\n")
    assert any("Tuning ledger" in e["reason"] for e in build(tmp_path)["excluded"])
    assert evidence.main(["--results", str(tmp_path), "--check"]) == 1 and "no reader" in capsys.readouterr().err


# ---- the publication view and the document ----

def test_the_publication_view_keeps_what_may_be_shown_and_withholds_the_rest_with_its_reason(tmp_path):
    examples = [example(i, "number", True, judge=True, grounding=0.5) for i in range(12)]
    write(tmp_path, "20261208T100000Z", examples)
    document = build(tmp_path)
    site = evidence.publication(document)
    assert site["view"] == "publication" and all(n["publishable"] for n in site["numbers"])
    ids = {n["id"] for n in site["numbers"]}
    assert "d@1.dev.arm-haiku.answer_correct.pass_rate" in ids and "d@1.dev.arm-haiku.groundedness.pass_rate" not in ids
    count = next(n for n in site["numbers"] if n["id"] == "d@1.dev.arm-haiku.answer_correct.pass_rate")
    assert count["value"] is None and count["count"] == {"passed": 12, "of": 12}              # a count, no percent
    held = {w["id"]: w for w in site["withheld"]}
    assert "value" not in held["d@1.dev.arm-haiku.groundedness.pass_rate"] and "no audit record" in held["d@1.dev.arm-haiku.groundedness.pass_rate"]["reason"]
    assert len(site["numbers"]) + len(site["withheld"]) == len(document["numbers"])


def test_no_question_text_and_no_example_id_is_in_the_evidence(tmp_path):
    write(tmp_path, "20261208T100000Z", [example(i, "number", i % 2 == 0, judge=True) for i in range(12)], arm="a1")
    write(tmp_path, "20261208T100100Z", [example(i, "number", i % 3 == 0, judge=True) for i in range(12)], arm="b1")
    assert evidence.main(["--results", str(tmp_path), "--site", str(tmp_path / "site.json")]) == 0
    for name in ("evidence.json", "evidence.md", "site.json"):
        text = (tmp_path / name).read_text()
        assert QUESTION_TEXT not in text and "d.q3" not in text and "an answer" not in text


def test_the_document_has_the_schema_every_number_carries_its_provenance_and_the_same_inputs_give_the_same_bytes(tmp_path):
    pair(tmp_path, [True] * 35 + [False] * 5, [True] * 30 + [False] * 10)
    document = build(tmp_path)
    assert document["schema"] == "evidence.v2" and evidence.validate(document) == []
    assert set(document) >= {"as_of", "generator", "min_n", "level", "prices", "excluded", "numbers", "datasets", "comparisons",
                             "missing_arms", "studies", "note6"}
    for n in document["numbers"]:
        assert {"id", "label", "value", "n", "n_trials", "k", "dataset", "dataset_version", "dataset_sha256", "split", "seen_in_tuning",
                "revision", "date", "models", "arm", "arm_detail", "source", "method", "ci", "count", "display", "direction", "previous",
                "publishable", "reason", "flags"} <= set(n), n["id"]
        assert n["display"] in ("rate", "count", "value") and isinstance(n["flags"], list) and re.fullmatch(r"[0-9a-f]{64}", n["dataset_sha256"])
        assert n["ci"] is None or {"level", "low", "high", "method"} == set(n["ci"])
    assert evidence.main(["--results", str(tmp_path)]) == 0
    first = (tmp_path / "evidence.json").read_bytes(), (tmp_path / "evidence.md").read_bytes()
    assert evidence.main(["--results", str(tmp_path)]) == 0
    assert ((tmp_path / "evidence.json").read_bytes(), (tmp_path / "evidence.md").read_bytes()) == first


def test_validate_names_what_a_number_lacks_and_a_publishable_rate_with_no_interval(tmp_path):
    write(tmp_path, "20261208T100000Z", [example(i, "number", True) for i in range(40)])
    document = build(tmp_path)
    broken = json.loads(json.dumps(document))
    target = next(n for n in broken["numbers"] if n["id"].endswith("answer_correct.pass_rate"))
    target["revision"], target["ci"] = None, None
    flat = next(n for n in broken["numbers"] if n["display"] == "rate" and n is not target)
    flat["ci"] = None
    problems = evidence.validate(broken)
    assert any(p.startswith(target["id"]) and "lacks revision" in p for p in problems)
    assert any(p.startswith(flat["id"]) and "no interval" in p for p in problems)
    shuffled = json.loads(json.dumps(document))
    shuffled["numbers"].reverse()
    assert any("unique and in order" in p for p in evidence.validate(shuffled))
    assert evidence.validate({**document, "schema": "v1"})[0] == "schema is not evidence.v2"


def test_check_passes_on_clean_results_and_site_writes_the_publication_view(tmp_path, capsys):
    write(tmp_path, "20261208T100000Z", [example(i, "number", True) for i in range(40)])
    site = tmp_path / "site" / "evidence.json"
    assert evidence.main(["--results", str(tmp_path), "--check", "--site", str(site)]) == 0
    assert json.loads(site.read_text())["view"] == "publication" and "check:" not in capsys.readouterr().err


def test_a_number_with_no_harness_revision_is_a_problem_however_it_got_there():
    """ask-p1's imported numbers carry none (they ran before runs were tied to a revision), so they are internal and a check says so."""
    document = {"schema": "evidence.v2", "excluded": [], "comparisons": [], "numbers": [
        {"id": "ask-p1@c9f88ce.dev.x.ok.all", "label": "l", "value": 0.5, "n": 4, "dataset": "ask-p1", "dataset_version": "c9f88ce",
         "split": "dev", "date": "2026-10-20", "revision": None, "source": "s", "publishable": False, "reason": "no harness revision"}]}
    assert evidence.validate(document) == ["ask-p1@c9f88ce.dev.x.ok.all: lacks revision"]


# ---- the questions of a dev comparison whose runs have public traces ----

def public(path, **record):
    data = json.loads(path.read_text())
    data["langfuse"] = {"public": True, "failed": {}, **record}
    path.write_text(json.dumps(data))


def traced(i, kind, passes, arm, **more):
    return {**example(i, kind, passes, **more), "run_id": f"{arm}-run-{i}"}


def test_a_dev_comparison_of_two_runs_with_public_traces_lists_each_question_with_each_arms_scores_and_trace(tmp_path):
    a = write(tmp_path, "20261208T100000Z", [traced(i, "number", i % 2 == 0, "a1") for i in range(4)], arm="a1")
    b = write(tmp_path, "20261208T100100Z", [traced(i, "number", i % 3 == 0, "b1") for i in range(4)], arm="b1")
    assert build(tmp_path)["comparisons"][0]["questions"] is None             # pushed, but not public
    public(a)
    public(b)
    questions = build(tmp_path)["comparisons"][0]["questions"]
    assert [q["id"] for q in questions] == [f"d.q{i}" for i in range(4)]
    assert questions[1]["a"] == {"trace": hashlib.sha256(b"a1-run-1").digest()[:16].hex(), "status": "success",
                                 "scores": {"answer_correct": 0.0}}
    assert questions[0]["b"]["scores"] == {"answer_correct": 1.0} and questions[0]["b"]["trace"] == hashlib.sha256(b"b1-run-0").digest()[:16].hex()
    assert questions[0]["question"] == QUESTION_TEXT and questions[0]["kind"] == "number"


def test_questions_need_both_runs_public_and_every_run_item_linked_and_a_held_out_set_never_lists_them(tmp_path):
    rows_ = [traced(i, "number", True, "x") for i in range(3)]
    a = write(tmp_path, "20261208T100000Z", rows_, arm="a1")
    b = write(tmp_path, "20261208T100100Z", rows_, arm="b1")
    public(a)
    assert build(tmp_path)["comparisons"][0]["questions"] is None
    public(b, failed={"run_items": 1})
    assert build(tmp_path)["comparisons"][0]["questions"] is None
    held = tmp_path / "held"
    for stamp, arm in (("20261208T100000Z", "a1"), ("20261208T100100Z", "b1")):
        public(write(held, stamp, rows_, arm=arm, split="heldout"))
    assert build(held)["comparisons"][0]["questions"] is None
    assert evidence.main(["--results", str(held), "--site", str(held / "site.json")]) == 0
    for name in ("evidence.json", "evidence.md", "site.json"):
        text = (held / name).read_text()
        assert QUESTION_TEXT not in text and "d.q1" not in text


def test_the_site_gets_a_questions_scores_only_for_the_evaluators_it_shows(tmp_path):
    a = write(tmp_path, "20261208T100000Z", [traced(i, "number", True, "a1", judge=True) for i in range(3)], arm="a1")
    b = write(tmp_path, "20261208T100100Z", [traced(i, "number", i == 0, "b1", judge=True) for i in range(3)], arm="b1")
    public(a)
    public(b)
    document = build(tmp_path)
    assert set(document["comparisons"][0]["questions"][0]["a"]["scores"]) == {"answer_correct", "groundedness"}
    site = evidence.publication(document)["comparisons"][0]["questions"][0]
    assert set(site["a"]["scores"]) == {"answer_correct"} and set(site["b"]["scores"]) == {"answer_correct"} and site["a"]["trace"]


def test_a_dev_comparison_of_public_runs_gives_each_arms_session_and_none_without_one_or_on_held_out(tmp_path):
    rows_ = [traced(i, "number", True, "x") for i in range(3)]
    a = write(tmp_path, "20261208T100000Z", rows_, arm="a1")
    b = write(tmp_path, "20261208T100100Z", rows_, arm="b1")
    public(a, session="eval-dev-a")
    assert build(tmp_path)["comparisons"][0]["sessions"] is None             # b is not public
    public(b)
    assert build(tmp_path)["comparisons"][0]["sessions"] is None             # b was pushed before sessions
    public(b, session="eval-dev-b")
    document = build(tmp_path)
    assert document["comparisons"][0]["sessions"] == {"a": "eval-dev-a", "b": "eval-dev-b"}
    assert evidence.publication(document)["comparisons"][0]["sessions"] == {"a": "eval-dev-a", "b": "eval-dev-b"}
    held = tmp_path / "held"
    for stamp, arm in (("20261208T100000Z", "a1"), ("20261208T100100Z", "b1")):
        public(write(held, stamp, rows_, arm=arm, split="heldout"), session=f"eval-{arm}")
    assert build(held)["comparisons"][0]["sessions"] is None
