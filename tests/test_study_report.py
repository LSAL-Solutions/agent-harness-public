"""scripts/study_report.py: the spec's range rule coded literally (H1 to H4, the overall verdict, the bottleneck rule), the
secondary statistics (the paired bootstrap's seed, exact McNemar, Holm), every kind on its own line in every table, and what the
report refuses to say about a session that did not finish. Synthetic sessions: no server, no model, no held-out row."""

import asyncio
import hashlib
import json
from fractions import Fraction

import pytest

from evals_support import load

yaml = pytest.importorskip("yaml")
pytest.importorskip("langchain_core")
import test_run_study  # noqa: E402 - its fake server and synthetic dataset, for the tests that go through a whole session
from test_run_study import world  # noqa: E402, F401 - its autouse fixture (the synthetic dataset), imported to apply here

report = load("scripts/study_report.py", "study_report_under_test")
stats = report.stats
KINDS = ("single_fact", "what_changed", "multi_step", "turnover_trap")
ARMS = ("cosine", "rerank", "euler_frenet")
K, R, C = "euler_frenet", "rerank", "cosine"


@pytest.fixture
def full_resamples():
    """Asked for by the test that is about the bootstrap's own 10,000 resamples."""


@pytest.fixture(autouse=True)
def fewer_resamples(monkeypatch, request):
    """The bootstrap's 10,000 resamples take seconds: a test that is not about them uses 300."""
    if "full_resamples" not in request.fixturenames:
        monkeypatch.setattr(stats, "RESAMPLES", 300)


def spec_of(seed=20261208, arms=ARMS):
    return {"id": "ask-trajectory-rankers", "dataset": {"name": "syn", "kinds": list(KINDS)},
            "arms": {arm: {} for arm in arms}, "freeze": {"seeds": {"question_order": 1, "bootstrap": seed}}}


def fill(value, n, default):
    """A per-question list for a pass: an int is that many 1s first, then 0s; a list is as it is."""
    if value is None:
        value = default
    return list(value) if isinstance(value, list | tuple) else [1.0] * value + [0.0] * (n - value)


def results_of(*, n=4, passes=3, answers=None, recall=None, turnover=None, judge=None, ns=None):
    """`{arm: {pass: result}}`. `answers`, `recall` and `turnover` map `(arm, kind)` to one entry per pass: an int (that many
    questions first, scored 1; the rest 0) or the list of the n questions' scores (`None` for no data). Unlisted: every question
    right and retrieved, and no turnover. `ns` gives a kind its own n."""
    answers, recall, turnover, judge = answers or {}, recall or {}, turnover or {}, judge or {}
    out = {}
    for arm in ARMS:
        out[arm] = {}
        for p in range(1, passes + 1):
            examples = []
            for kind in KINDS:
                size = (ns or {}).get(kind, n)
                a = fill((answers.get((arm, kind)) or [None] * passes)[p - 1], size, size)
                r = fill((recall.get((arm, kind)) or [None] * passes)[p - 1], size, size)
                t = fill((turnover.get((arm, kind)) or [None] * passes)[p - 1], size, 0) if (arm, kind) in turnover else [0.0] * size
                j = fill((judge.get((arm, kind)) or [None] * passes)[p - 1], size, size) if judge else None
                for i in range(size):
                    scores = {"answer_graded": {"score": a[i]}, "answer_correct": {"score": float(a[i] == 1)},
                              "complete_retrieval": {"score": r[i], "extra": {"share": r[i], "quote_share": r[i] / 2}},
                              "turnover": {"score": t[i]}}
                    if j:
                        scores["answer_key"], scores["turnover_judge"] = {"score": j[i]}, {"score": 0.0}
                    examples.append({"id": f"syn.{kind}-{i}", "kind": kind, "status": "success", "scores": scores, "latency_s": 2.0 + p,
                                     "retrieval_s": 0.1, "input_tokens": 1000, "output_tokens": 50, "models": ["claude-haiku-5-5"],
                                     "tool_calls": [{"name": "search_knowledge"}] if i == 0 else []})
            out[arm][p] = {"partial": False, "examples_run": len(examples), "examples_in_split": len(examples), "examples": examples}
    return out


def session_of(passes=3, status="finished", split="dev", spec_sha="0" * 64):
    return {"study": "ask-trajectory-rankers", "session": f"{split}-20261208T100000Z", "split": split, "status": status, "seed": 7,
            "passes": passes, "spec": {"path": "spec.yaml", "sha256": spec_sha}, "checkout_revision": "abc123def456",
            "server": {"revision": "abc123def456"}, "eval_record_hash": "ab" * 32, "answered_models": ["claude-haiku-5-5"],
            "dataset": {"name": "syn", "version": "1"}, "arms": [{"name": a, "agent": f"agent-{a}"} for a in ARMS]}


def build(*, spec=None, session=None, **kw):
    return report.build(spec or spec_of(), session or session_of(), results_of(**kw))


def verdicts(built):
    return {name: h["verdict"] for name, h in built["hypotheses"].items()}


def win(kind, k, r, c):
    """Answers for one kind where each arm's runs get `k`, `r`, `c` questions right (the rest of the answers: every question right)."""
    return {(K, kind): k, (R, kind): r, (C, kind): c}


# ---- H1 and H2: the range rule ----

@pytest.mark.parametrize("kind, hypothesis", [("multi_step", "H1"), ("what_changed", "H2")])
@pytest.mark.parametrize("k, r, c, verdict, why", [
    ([4, 3, 3], [2, 2, 1], [1, 2, 2], "confirmed", "min(K) is above max(R) and above max(C)"),
    ([3, 3, 3], [2, 2, 2], [2, 2, 2], "confirmed", "min(K) is above"),                                  # no spread: 0.75 over 0.5
    ([3, 3, 3], [3, 2, 2], [1, 1, 1], "inconclusive", "not past the run-to-run range"),                    # min(K) = max(R): a tie is not a win
    ([3, 3, 3], [2, 2, 2], [3, 2, 2], "inconclusive", "not past the run-to-run range"),                    # a tie with C's best run
    ([3, 3, 2], [2, 3, 2], [1, 1, 1], "inconclusive", "not past"),                                        # ahead on average, within R's range
    ([2, 2, 2], [2, 2, 2], [1, 1, 1], "killed", "mean(K) <= mean(R)"),                                    # equal means: killed, not inconclusive
    ([2, 3, 2], [3, 2, 2], [1, 1, 1], "killed", "mean(K) <= mean(R)"),                                    # equal means, ranges overlap
    ([1, 1, 0], [3, 3, 2], [0, 0, 0], "killed", "K is worse than R"),
    ([2, 2, 2], [1, 1, 1], [4, 4, 3], "killed", "K is worse than C"),                                     # ahead of R, behind C
    ([2, 2, 2], [3, 3, 3], [4, 4, 4], "killed", "mean(K) <= mean(R) and K is worse than R and K is worse than C"),
    ([2, 3, 2], [2, 2, 2], [4, 4, 4], "killed", "K is worse than C"),                                     # 0.75 at best under C's worst, 1.0
    ([2, 3, 2], [2, 2, 2], [4, 4, 3], "inconclusive", "not past"),                                        # C's worst run ties K's best: not worse
])
def test_h1_and_h2_by_the_range_rule(kind, hypothesis, k, r, c, verdict, why):
    found = build(answers=win(kind, k, r, c))
    assert found["hypotheses"][hypothesis]["verdict"] == verdict, found["hypotheses"][hypothesis]
    assert why in found["hypotheses"][hypothesis]["why"]
    assert found["hypotheses"][hypothesis]["kind"] == kind
    other = "H2" if hypothesis == "H1" else "H1"
    assert found["hypotheses"][other]["verdict"] == "killed"                                    # arms alike there: mean(K) <= mean(R) kills


def test_the_range_rule_is_exact_where_float_means_of_equal_totals_differ():
    # K's runs 0.0, 0.1, 0.2 and R's 0.0, 0.0, 0.3 have one mean, 0.1; in floats (0.1 + 0.2) / 3 is not (0.3 + 0.0) / 3
    assert sum([0.0, 0.1, 0.2]) / 3 != sum([0.0, 0.0, 0.3]) / 3
    runs = results_of(n=10, answers={(K, "multi_step"): [0, 1, 2], (R, "multi_step"): [0, 0, 3], (C, "multi_step"): [0, 0, 0]})
    built = report.build(spec_of(), session_of(), runs)
    assert built["hypotheses"]["H1"]["verdict"] == "killed" and built["hypotheses"]["H1"]["why"] == "mean(K) <= mean(R)"
    assert built["tables"]["right_answer"]["multi_step"][K]["mean"] == built["tables"]["right_answer"]["multi_step"][R]["mean"] == Fraction(1, 10)


def test_a_run_with_a_missing_score_counts_as_a_question_with_no_answer():
    runs = results_of(answers={(K, "multi_step"): [[1.0, 1.0, 1.0, None]] * 3})
    built = report.build(spec_of(), session_of(), runs)
    assert built["tables"]["right_answer"]["multi_step"][K]["runs"] == [Fraction(3, 4)] * 3


# ---- H3 ----

@pytest.mark.parametrize("k, r, c, verdict", [
    ([4, 4, 4], [4, 4, 4], [4, 4, 4], "confirmed"),
    ([2, 3, 3], [3, 3, 3], [3, 3, 3], "confirmed"),            # one run below: its best run (3) is not under their worst (3)
    ([3, 3, 3], [2, 2, 2], [1, 1, 1], "confirmed"),            # ahead is no worse
    ([2, 2, 1], [3, 3, 3], [1, 1, 1], "killed"),               # best run 2 under R's worst 3
    ([2, 2, 2], [1, 1, 1], [3, 3, 3], "killed"),               # under C only
])
def test_h3_the_control_is_two_sided_and_never_inconclusive(k, r, c, verdict):
    found = build(answers=win("single_fact", k, r, c))
    assert found["hypotheses"]["H3"]["verdict"] == verdict and found["hypotheses"]["H3"]["kind"] == "single_fact"
    assert report.control_verdict([Fraction(1)], [Fraction(1)], [Fraction(1)])[0] in ("confirmed", "killed")


# ---- H4 ----

def counts(**by_kind):
    """Turnover counts per run for K, R, C on a kind: (k, r, c) lists of counts (the first n questions have a turnover)."""
    out = {}
    for kind, (k, r, c) in by_kind.items():
        out.update({(K, kind): k, (R, kind): r, (C, kind): c})
    return out


@pytest.mark.parametrize("by_kind, verdict, why", [
    ({}, "inconclusive", "under both baselines on no kind"),                                          # nothing anywhere: no kind is lower
    ({"what_changed": ([1, 1, 1], [2, 2, 2], [2, 2, 2])}, "confirmed", "lower than both on what_changed"),
    ({"what_changed": ([1, 1, 1], [2, 2, 2], [1, 1, 1])}, "inconclusive", "under both baselines on no kind"),   # equal to C: not lower than both
    ({"single_fact": ([0, 0, 0], [1, 1, 1], [1, 1, 1]), "multi_step": ([2, 2, 2], [2, 2, 2], [2, 2, 2])}, "confirmed", "single_fact"),
    ({"turnover_trap": ([3, 3, 3], [1, 1, 1], [2, 2, 2])}, "killed", "on turnover_trap"),          # higher than both by 2 and by 1
    ({"turnover_trap": ([2, 2, 2], [1, 1, 1], [1, 1, 1])}, "killed", "on turnover_trap"),          # by exactly one question: killed
    ({"turnover_trap": ([2, 2, 1], [1, 1, 1], [1, 1, 1])}, "inconclusive", "over a baseline on turnover_trap"),   # 0.67 higher: not by one
    ({"turnover_trap": ([2, 2, 2], [1, 1, 1], [3, 3, 3])}, "inconclusive", "over a baseline on turnover_trap"),   # over R, under C
    ({"what_changed": ([0, 0, 0], [3, 3, 3], [3, 3, 3]), "turnover_trap": ([3, 3, 3], [1, 1, 1], [1, 1, 1])}, "killed", "turnover_trap"),
    ({"what_changed": ([0, 0, 0], [3, 3, 3], [3, 3, 3]), "multi_step": ([2, 2, 1], [1, 1, 1], [2, 2, 2])}, "inconclusive", "multi_step"),
])
def test_h4_by_the_mean_turnover_count_per_run_on_every_kind(by_kind, verdict, why):
    found = build(turnover={key: value for key, value in counts(**by_kind).items()})
    assert found["hypotheses"]["H4"]["verdict"] == verdict and why in found["hypotheses"]["H4"]["why"], found["hypotheses"]["H4"]
    for kind in by_kind:
        assert found["tables"]["turnover"][kind][K]["runs"] == by_kind[kind][0]


def test_a_turnover_counts_where_a_question_has_a_forbidden_claim_and_a_rate_is_over_those_rows():
    runs = results_of(turnover={(K, "single_fact"): [[1.0, None, 0.0, None]] * 3, (R, "single_fact"): [[1.0, 1.0, 0.0, None]] * 3})
    row = report.build(spec_of(), session_of(), runs)["tables"]["turnover"]["single_fact"]
    assert row[K]["runs"] == [1, 1, 1] and row[K]["rows_with_a_forbidden_claim"] == 2 and row[K]["rates"] == [Fraction(1, 2)] * 3
    assert row[R]["runs"] == [2, 2, 2] and row[R]["rows_with_a_forbidden_claim"] == 3


# ---- the overall verdict and the bottleneck rule ----

@pytest.mark.parametrize("by, overall", [
    ({"H1": "confirmed", "H2": "confirmed", "H3": "confirmed", "H4": "confirmed"}, "confirmed"),
    ({"H1": "killed", "H2": "confirmed", "H3": "confirmed", "H4": "confirmed"}, "killed"),
    ({"H1": "confirmed", "H2": "killed", "H3": "confirmed", "H4": "confirmed"}, "killed"),
    ({"H1": "confirmed", "H2": "confirmed", "H3": "killed", "H4": "confirmed"}, "killed"),
    ({"H1": "confirmed", "H2": "confirmed", "H3": "confirmed", "H4": "killed"}, "killed"),
    ({"H1": "confirmed", "H2": "inconclusive", "H3": "confirmed", "H4": "confirmed"}, "inconclusive"),
    ({"H1": "inconclusive", "H2": "inconclusive", "H3": "confirmed", "H4": "inconclusive"}, "inconclusive"),
    ({"H1": "inconclusive", "H2": "killed", "H3": "confirmed", "H4": "inconclusive"}, "killed"),
])
def test_the_overall_verdict_is_confirmed_only_when_all_four_are_and_killed_when_any_is(by, overall):
    assert report.overall_verdict(by) == overall


def test_all_four_hypotheses_confirmed_gives_an_overall_confirmed_end_to_end():
    answers = {**win("multi_step", [4, 4, 4], [2, 2, 2], [1, 1, 1]), **win("what_changed", [4, 4, 4], [2, 2, 2], [2, 2, 2])}
    found = build(answers=answers, turnover=counts(what_changed=([0, 0, 0], [1, 1, 1], [1, 1, 1])))
    assert verdicts(found) == {"H1": "confirmed", "H2": "confirmed", "H3": "confirmed", "H4": "confirmed"}
    assert found["overall"]["verdict"] == found["verdict"] == "confirmed"
    killed = build(answers={**answers, **win("single_fact", [1, 1, 1], [4, 4, 4], [4, 4, 4])})
    assert verdicts(killed)["H3"] == "killed" and killed["verdict"] == "killed"


def test_the_bottleneck_rule_names_a_kind_whose_recall_wins_while_its_own_hypothesis_is_not_confirmed():
    recall = {(K, "multi_step"): [4, 4, 4], (R, "multi_step"): [2, 2, 2], (C, "multi_step"): [2, 2, 2]}
    found = build(recall=recall, answers=win("multi_step", [2, 2, 2], [2, 2, 2], [2, 2, 2]))
    bn = found["bottleneck"]
    assert verdicts(found)["H1"] == "killed" and bn["applies"] and bn["kinds"] == ["multi_step"]
    assert bn["recorded"] == "the kernel retrieves more of the trail and the answer step is the bottleneck"
    assert verdicts(found)["H1"] == "killed"                                                    # H1 keeps the verdict the answers gave
    assert report.markdown(found).count("the answer step is the bottleneck") >= 1
    assert "Recorded: **the kernel retrieves more of the trail" in report.markdown(found)


def test_the_bottleneck_rule_does_not_apply_when_the_hypothesis_of_the_kind_holds_or_recall_does_not_win():
    recall = {(K, "multi_step"): [4, 4, 4], (R, "multi_step"): [2, 2, 2], (C, "multi_step"): [2, 2, 2]}
    answers = win("multi_step", [4, 4, 4], [2, 2, 2], [2, 2, 2])
    held = build(recall=recall, answers=answers)
    assert verdicts(held)["H1"] == "confirmed" and not held["bottleneck"]["applies"] and held["bottleneck"]["recorded"] is None
    tied = build(recall={(K, "multi_step"): [4, 3, 3], (R, "multi_step"): [3, 3, 3], (C, "multi_step"): [2, 2, 2]},
                 answers=win("multi_step", [2, 2, 2], [2, 2, 2], [2, 2, 2]))                    # min(K) = max(R): no win on recall
    assert not tied["bottleneck"]["applies"] and tied["bottleneck"]["recall_beats_both_baselines"]["multi_step"] is False
    other_kind = build(recall={(K, "single_fact"): [0, 0, 0], (R, "single_fact"): [4, 4, 4]}, answers=win("multi_step", [2] * 3, [2] * 3, [2] * 3))
    assert not other_kind["bottleneck"]["applies"]                                              # only what_changed and multi_step count


def test_the_bottleneck_rule_pairs_each_kind_with_its_own_hypothesis_and_says_what_the_literal_reading_would_do():
    recall = {(K, "multi_step"): [4, 4, 4], (R, "multi_step"): [2, 2, 2], (C, "multi_step"): [2, 2, 2]}
    answers = {**win("multi_step", [4, 4, 4], [2, 2, 2], [2, 2, 2]), **win("what_changed", [2, 2, 2], [2, 2, 2], [2, 2, 2])}
    found = build(recall=recall, answers=answers)
    assert verdicts(found)["H1"] == "confirmed" and verdicts(found)["H2"] == "killed"
    assert found["bottleneck"]["applies"] is False and found["bottleneck"]["literal_reading"] is True
    assert "the rule would apply" in report.markdown(found)


# ---- statistics ----

def test_mcnemar_is_exact_on_the_discordant_questions_of_a_hand_checked_case():
    # ten single_fact questions: K is right in most runs on 0-4 and not on 5, R the other way round, both right on 6-9
    k = [[1.0, 1.0, 0.0] if i < 5 else [0.0, 0.0, 1.0] if i == 5 else [1.0, 1.0, 1.0] for i in range(10)]
    r = [[0.0, 0.0, 1.0] if i < 5 else [1.0, 1.0, 0.0] if i == 5 else [1.0, 1.0, 1.0] for i in range(10)]
    answers = {(K, "single_fact"): [[row[p] for row in k] for p in range(3)], (R, "single_fact"): [[row[p] for row in r] for p in range(3)]}
    found = build(answers=answers, ns={"single_fact": 10})
    c = found["statistics"]["contrasts"]["euler_frenet - rerank"]["by_kind"]["single_fact"]
    assert (c["a_only"], c["b_only"], c["n"]) == (5, 1, 10) and c["p"] == pytest.approx(14 / 64)      # 2 x (1 + 6) / 2^6
    assert stats.mcnemar_exact(6, 0) == pytest.approx(2 / 64) and stats.mcnemar_exact(0, 0) == 1.0
    assert stats.mcnemar_exact(3, 3) == 1.0 and stats.mcnemar_exact(5, 0) == pytest.approx(2 / 32)
    other = found["statistics"]["contrasts"]["euler_frenet - cosine"]["by_kind"]["single_fact"]      # cosine is right on all ten
    assert (other["a_only"], other["b_only"], other["p"]) == (0, 1, 1.0)


def test_a_question_is_right_when_graded_one_in_more_than_half_of_its_runs_and_a_half_grade_is_not_one():
    assert report.right_in_most_runs({"a": [Fraction(1), Fraction(1), Fraction(0)], "b": [Fraction(1), Fraction(0), Fraction(0)],
                                      "c": [Fraction(1, 2)] * 3, "d": [Fraction(0), Fraction(1), Fraction(1)]}, 3) == {"a", "d"}
    assert report.right_in_most_runs({"a": [Fraction(1), Fraction(1)], "b": [Fraction(1), Fraction(0)]}, 2) == {"a"}      # more than half of 2: both
    assert report.right_in_most_runs({"a": [Fraction(1)] * 5, "b": [Fraction(1)] * 3 + [Fraction(0)] * 2, "c": [Fraction(1)] * 2 + [Fraction(0)] * 3}, 5) == {"a", "b"}


def test_holm_orders_the_four_contrasts_by_p_and_adjusts_each_by_the_ones_still_standing():
    assert stats.holm([0.01, 0.04, 0.03, 0.2]) == pytest.approx([0.04, 0.09, 0.09, 0.2])       # 4 x .01, 3 x .03, 2 x .04 (raised to .09), .2
    assert stats.holm([0.5, 0.5, 0.5, 0.5]) == [1.0, 1.0, 1.0, 1.0]
    answers = {**win("multi_step", [10, 10, 10], [0, 0, 0], [0, 0, 0]), **win("what_changed", [10, 10, 10], [7, 7, 7], [7, 7, 7])}
    found = build(answers=answers, ns={"multi_step": 10, "what_changed": 10, "single_fact": 10})
    holm = found["statistics"]["holm"]
    assert list(holm) == ["H1", "H2", "H3", "H4"]
    assert [holm[h]["p"] for h in holm] == pytest.approx([2 / 2 ** 10, 2 / 2 ** 3, 1.0, 1.0])  # 10 discordant to K, 3, none, none
    assert [holm[h]["holm_p"] for h in holm] == pytest.approx([4 * 2 / 2 ** 10, 3 * 0.25, 1.0, 1.0])
    assert [holm[h]["below_alpha"] for h in holm] == [True, False, False, False]


def test_the_holm_family_is_the_four_euler_frenet_vs_rerank_contrasts_and_its_mapping_is_in_the_report():
    found = build()
    mapping = found["statistics"]["mapping"]
    assert set(mapping) == {"H1", "H2", "H3", "H4"} and all("euler_frenet vs rerank" in v for v in mapping.values())
    assert "multi_step" in mapping["H1"] and "what_changed" in mapping["H2"] and "single_fact" in mapping["H3"]
    assert "every kind pooled" in mapping["H4"] and "more than half" in mapping["H4"]
    assert found["statistics"]["alpha"] == 0.05 and set(found["statistics"]["contrasts"]) == {
        "euler_frenet - rerank", "euler_frenet - cosine", "rerank - cosine"}
    assert found["statistics"]["contrasts"]["euler_frenet - rerank"]["role"] == "primary"


def test_the_turnover_contrast_counts_questions_with_a_turnover_in_more_than_half_of_their_runs_over_every_kind():
    turnover = {(K, "what_changed"): [[1.0, 1.0, 0.0, 0.0], [1.0, 0.0, 0.0, 0.0], [1.0, 0.0, 0.0, 0.0]],
                (R, "what_changed"): [[1.0, 1.0, 1.0, 0.0], [1.0, 1.0, 1.0, 0.0], [0.0, 1.0, 1.0, 0.0]],
                (R, "multi_step"): [[1.0, 0.0, 0.0, 0.0]] * 3}
    found = build(turnover=turnover)
    t = found["statistics"]["turnover_contrast"]
    assert (t["a_with_turnover"], t["b_with_turnover"], t["a_only"], t["b_only"], t["n"]) == (1, 4, 0, 3, 16)
    assert t["p"] == pytest.approx(2 * (1 / 8))                                                # 0 of 3 discordant to K: 2 x 1/8
    assert found["statistics"]["holm"]["H4"]["p"] == t["p"]


def test_the_paired_bootstrap_has_the_specs_resamples_and_seed_and_is_reproducible(full_resamples):
    answers = {**win("multi_step", [7, 8, 9], [5, 6, 6], [4, 5, 5]), **win("what_changed", [7, 9, 9], [5, 6, 6], [6, 6, 7])}
    first, again = build(answers=answers, ns={"multi_step": 12, "what_changed": 12}), build(answers=answers, ns={"multi_step": 12, "what_changed": 12})
    assert first["statistics"]["resamples"] == 10000 and first["statistics"]["seed"] == 20261208
    assert first["statistics"]["contrasts"] == again["statistics"]["contrasts"]
    c = first["statistics"]["contrasts"]["euler_frenet - rerank"]["by_kind"]["multi_step"]
    runs = results_of(answers=answers, ns={"multi_step": 12, "what_changed": 12})
    study = report.Study(spec_of(), session_of(), runs)
    mean = lambda arm: [float(report.mean_of(v)) for _, v in sorted(study.per_question(arm, "multi_step", "answer_graded").items())]
    point, (low, high) = stats.paired_bootstrap(mean(K), mean(R), resamples=10000, seed=20261208)
    assert c["difference"] == point and c["interval"] == [low, high] and low <= point <= high
    moved = report.build(spec_of(seed=1), session_of(), runs)["statistics"]["contrasts"]["euler_frenet - rerank"]["by_kind"]["multi_step"]
    assert moved["difference"] == point and moved["interval"] != c["interval"]                  # the seed is the spec's


def test_a_hypothesis_the_range_rule_confirms_is_reported_by_range_when_the_adjusted_test_is_not_under_alpha():
    # H1 confirmed by the range rule on four questions: the test cannot reach 0.05 with so few
    answers = win("multi_step", [4, 4, 4], [2, 2, 2], [1, 1, 1])
    found = build(answers=answers)
    assert verdicts(found)["H1"] == "confirmed" and found["statistics"]["holm"]["H1"]["reading"] == "confirmed by range, not by test"
    assert "confirmed by range, not by test" in report.markdown(found)
    big = build(answers=win("multi_step", [25, 25, 25], [10, 10, 10], [10, 10, 10]), ns={"multi_step": 25})
    holm = big["statistics"]["holm"]["H1"]
    assert verdicts(big)["H1"] == "confirmed" and holm["holm_p"] < 0.05 and holm["reading"] == "confirmed by range and by test"
    assert build(answers=win("multi_step", [2, 2, 2], [2, 2, 2], [2, 2, 2]))["statistics"]["holm"]["H1"]["reading"] == "-"
    assert build()["statistics"]["holm"]["H3"]["note"] and "no worse" in build()["statistics"]["holm"]["H3"]["note"]


# ---- the tables ----

def test_every_table_has_each_kind_on_its_own_line_with_n_and_a_pooled_line_that_decides_nothing():
    found = build(ns={"single_fact": 3, "what_changed": 5, "multi_step": 7, "turnover_trap": 2}, judge={(K, "multi_step"): [3, 3, 3]})
    ns = found["tables"]["n"]
    assert ns == {"single_fact": 3, "what_changed": 5, "multi_step": 7, "turnover_trap": 2, "pooled": 17}
    text = report.markdown(found)
    for table in ("right_answer", "strict", "evidence_recall", "turnover"):
        assert list(found["tables"][table]) == [*KINDS, "pooled"]
        for kind in KINDS:
            assert set(found["tables"][table][kind]) == set(ARMS)
    for kind, n in ns.items():
        assert f"| {kind if kind != 'pooled' else 'pooled, decides nothing'} | {n} |" in text
    assert text.count("pooled, decides nothing") >= 7                                          # right, strict, recall, shares, turnover, +
    sections = text.split("\n## ")
    for title in ("Right answers", "Evidence recall", "Turnovers"):
        section = next(s for s in sections if s.startswith(title))
        assert all(f"| {kind} |" in section for kind in KINDS)


def test_the_run_level_rates_have_a_min_a_max_and_a_mean_over_the_passes_and_print_as_a_range():
    found = build(answers=win("multi_step", [4, 3, 2], [1, 1, 2], [0, 0, 0]), recall={(K, "multi_step"): [4, 4, 2]})
    right = found["tables"]["right_answer"]["multi_step"][K]
    assert right["runs"] == [Fraction(1), Fraction(3, 4), Fraction(1, 2)] and right["min"] == Fraction(1, 2) and right["max"] == 1
    assert right["mean"] == Fraction(3, 4)
    strict = found["tables"]["strict"]["multi_step"][R]
    assert strict["runs"] == [Fraction(1, 4), Fraction(1, 4), Fraction(1, 2)]
    recall = found["tables"]["evidence_recall"]["multi_step"][K]
    assert (recall["min"], recall["max"], recall["mean"]) == (Fraction(1, 2), 1, Fraction(5, 6))
    assert found["tables"]["evidence_share"]["multi_step"][K] == Fraction(5, 6) and found["tables"]["evidence_quote_share"]["multi_step"][K] == Fraction(5, 12)
    assert "50.0 - 100.0 (mean 75.0)" in report.markdown(found)


def test_the_strict_share_is_answer_correct_when_the_run_has_it_and_the_share_graded_one_otherwise():
    half = [{"scores": {"answer_graded": {"score": s}}} for s in (1.0, 0.5, 0.0, 1.0)]
    assert report.strict_share(half) == Fraction(1, 2)
    with_correct = [{"scores": {"answer_graded": {"score": 1.0}, "answer_correct": {"score": 0.0}}}] * 2
    assert report.strict_share(with_correct) == 0


def test_judges_are_printed_beside_as_unaudited_and_decide_nothing():
    plain = build()
    assert plain["judges"]["judges"] == {} and "No judge scored this session." in report.markdown(plain)
    judged = build(judge={(K, "multi_step"): [4, 4, 4], (R, "multi_step"): [0, 0, 0], (C, "multi_step"): [0, 0, 0]})
    assert set(judged["judges"]["judges"]) == {"answer_key", "turnover_judge"} and judged["judges"]["audited"] is False
    text = report.markdown(judged)
    assert "unaudited" in text and "answer_key" in text
    assert verdicts(judged) == verdicts(plain) and judged["hypotheses"]["H1"]["why"] == plain["hypotheses"]["H1"]["why"]   # no verdict reads a judge


def test_latency_tokens_and_cost_are_reported_and_used_by_nothing():
    found = build()
    resources = found["resources"]["cosine"]
    assert resources["trials"] == 3 * 16 and resources["latency_s"]["p50"] == 4.0 and resources["input_tokens_total"] == 48000
    assert resources["cost_usd_total"] is None and resources["search_knowledge_calls_per_trial"] == Fraction(4, 16)
    assert resources["answered_by"] == ["claude-haiku-5-5"] and resources["statuses"] == {"success": 48}
    assert [r["pass"] for r in resources["per_run_summaries"]] == [1, 2, 3] and resources["per_run_summaries"][0]["latency_s"] == {}   # no summary in this fixture
    assert "not recorded" in report.markdown(found)


# ---- sessions that cannot be reported ----

def test_a_session_that_did_not_finish_or_whose_result_is_partial_gets_no_number_and_no_verdict():
    for status in ("stopped", "failed"):
        found = report.build(spec_of(), session_of(status=status), results_of())
        assert found["verdict"] is None and f"{status!r}, not 'finished'" in found["problems"][0] and "tables" not in found
        assert "## No verdict" in report.markdown(found) and "repeated whole, not patched" in report.markdown(found)
    runs = results_of()
    runs[K][2]["partial"], runs[K][2]["examples_run"] = True, 10
    found = report.build(spec_of(), session_of(), runs)
    assert found["verdict"] is None and any("euler_frenet pass 2 is partial (10 of 16)" in p for p in found["problems"])
    del runs[R][3]
    assert any("no result file for arm rerank, pass 3" in p for p in report.build(spec_of(), session_of(), runs)["problems"])


def test_the_hypotheses_need_the_three_arms_they_compare():
    with pytest.raises(SystemExit, match="no arm euler_frenet"):
        report.build(spec_of(arms=("cosine", "rerank")), session_of(), {a: r for a, r in results_of().items() if a != K})


def test_a_dev_report_says_it_is_the_tuning_split_and_the_spec_that_changed_is_flagged():
    text = report.markdown(report.build(spec_of(), session_of(split="dev"), results_of(), spec_matches=False))
    assert "the dev split, the tuning split" in text and "not the file the session ran under" in text
    assert "tuning split" not in report.markdown(report.build(spec_of(), session_of(split="heldout"), results_of()))


# ---- a whole session, through the files ----

def test_the_report_of_a_session_the_runner_wrote_reads_its_files_and_writes_json_and_markdown(tmp_path, monkeypatch):
    rs = test_run_study
    monkeypatch.setattr(stats, "RESAMPLES", 200)
    fake, (session, path) = rs.session_for(tmp_path, rs.spec_dict(), "--passes", "3")
    assert session["status"] == "finished"
    built, json_path, md_path = report.report_session(path)
    assert json_path == path.parent / "report.json" and md_path == path.parent / "report.md"
    assert built["verdict"] in ("confirmed", "killed", "inconclusive") and built["split"] == "dev"
    on_disk = json.loads(json_path.read_text())
    assert on_disk["tables"]["n"] == {"single_fact": 2, "what_changed": 2, "multi_step": 2, "turnover_trap": 2, "pooled": 8}
    assert on_disk["tables"]["right_answer"]["single_fact"]["cosine"]["runs"] == [1.0, 1.0, 1.0]       # the fake answers every fact
    assert on_disk["resources"]["cosine"]["per_run_summaries"][0]["latency_s"]["n"] == 8 and on_disk["resources"]["cosine"]["trials"] == 24
    assert on_disk["spec"]["matches_session"] is True and on_disk["agents"] == {
        "cosine": "resume-ask", "rerank": "resume-ask-eval-rerank", "euler_frenet": "resume-ask-eval-euler"}
    text = md_path.read_text()
    assert all(f"| {kind} |" in text for kind in KINDS) and "pooled, decides nothing" in text
    other = tmp_path / "elsewhere"
    again, json_again, _ = report.report_session(path, out=other)
    assert json_again == other / "report.json" and json.loads(json_again.read_text()) == on_disk
    assert report.main([str(path), "--out", str(tmp_path / "third")]) == 0
    (tmp_path / "spec.yaml").write_text((tmp_path / "spec.yaml").read_text() + "\n# edited after the session\n")
    assert report.report_session(path)[0]["spec"]["matches_session"] is False


def test_the_report_of_a_stopped_session_is_a_report_without_a_verdict_and_main_exits_one(tmp_path, monkeypatch, capsys):
    rs = test_run_study
    fake = rs.Fake(model=lambda agent, n: rs.MODEL if n <= 3 else "other-model")
    _, (session, path) = rs.session_for(tmp_path, rs.spec_dict(), "--passes", "1", "--concurrency", "1", fake=fake)
    assert session["status"] == "stopped"
    assert report.main([str(path)]) == 1 and "no verdict" in capsys.readouterr().err
    assert json.loads((path.parent / "report.json").read_text())["verdict"] is None
    assert report.main([str(tmp_path / "nothing.json")]) == 2


def test_a_session_whose_spec_or_results_cannot_be_found_says_what_to_give(tmp_path):
    session = {**session_of(), "results": {}, "results_root": str(tmp_path)}
    path = tmp_path / "studies" / "s" / "dev-x" / "session.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({**session, "spec": {"path": str(tmp_path / "missing.yaml"), "sha256": "0" * 64}}))
    with pytest.raises(SystemExit, match="give --spec FILE"):
        report.report_session(path)
    (tmp_path / "spec.yaml").write_text(yaml.safe_dump(spec_of()))
    path.write_text(json.dumps({**session, "spec": {"path": str(tmp_path / "spec.yaml"), "sha256": "0" * 64},
                                "results": {"cosine": {"1": "nowhere/x.json"}}}))
    with pytest.raises(SystemExit, match="give --results DIR"):
        report.report_session(path)


# ---- the held-out ledger in the report ----

def test_a_held_out_report_carries_the_sessions_ledger_lines_so_its_commit_records_them(tmp_path, monkeypatch):
    ledger = tmp_path / "ledger.jsonl"
    monkeypatch.setenv("EVAL_HELDOUT_LEDGER", str(ledger))
    session = session_of(split="heldout")
    lines = [{"session": session["session"], "status": "started", "spec": "s"}, {"session": "heldout-other", "status": "finished"},
             {"session": session["session"], "status": "finished", "spec": "s"}]
    ledger.write_text("".join(json.dumps(line) + "\n" for line in lines))
    found = report.ledger_lines(session)
    assert [line["status"] for line in found] == ["started", "finished"]
    built = report.build(spec_of(), session, results_of(), ledger=found)
    assert built["ledger"] == found and "lines of the held-out ledger" in report.markdown(built)
    assert '"status": "finished"' in report.markdown(built)
    ledger.unlink()
    assert report.ledger_lines(session) is None and "its file was not found" in report.markdown(report.build(spec_of(), session, results_of(), ledger=None))
    assert report.ledger_lines(session_of(split="dev")) == [] and "ledger" not in report.markdown(report.build(spec_of(), session_of(), results_of(), ledger=[]))
    stopped = report.build(spec_of(), session_of(status="stopped", split="heldout"), results_of(), ledger=found)
    assert stopped["verdict"] is None and "lines of the held-out ledger" in report.markdown(stopped)
