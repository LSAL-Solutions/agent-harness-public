"""scripts/stats.py: each statistic against a value worked out by hand or published, and the properties the evidence relies
on: a reproducible seed, intervals that contain the truth about as often as they say, and a refusal of unpaired input."""

import random

import pytest

from evals_support import load

stats = load("scripts/stats.py", "stats_under_test")


def test_wilson_matches_published_values():
    low, high = stats.wilson(81, 263)                      # Newcombe 1998, method 3: 0.2553 to 0.3662
    assert (round(low, 4), round(high, 4)) == (0.2553, 0.3662)
    low, high = stats.wilson(15, 148)                      # 0.0624 to 0.1605
    assert (round(low, 4), round(high, 4)) == (0.0624, 0.1605)


def test_wilson_stays_inside_zero_and_one_and_is_not_zero_width_at_the_ends():
    low, high = stats.wilson(0, 20)                        # high = z^2 / (n + z^2) = 3.8415 / 23.8415
    assert low == 0.0 and high == pytest.approx(3.841459 / 23.841459, abs=1e-5)
    low, high = stats.wilson(20, 20)
    assert high == 1.0 and low == pytest.approx(1 - 3.841459 / 23.841459, abs=1e-5)
    assert stats.wilson(0, 0) == (None, None)


def test_wilson_covers_the_true_rate_about_as_often_as_it_says():
    rng = random.Random(7)
    for truth, n in ((0.3, 40), (0.9, 30), (0.5, 100)):
        hits = 0
        for _ in range(1000):
            k = sum(rng.random() < truth for _ in range(n))
            low, high = stats.wilson(k, n)
            hits += low <= truth <= high
        assert hits >= 930, (truth, n, hits)                # nominal 950; 930 leaves room for the discreteness of small n


def test_mcnemar_exact_is_twice_the_smaller_binomial_tail():
    assert stats.mcnemar_exact(5, 1) == pytest.approx(14 / 64)          # 2 * (1 + 6) / 2^6
    assert stats.mcnemar_exact(0, 5) == pytest.approx(2 / 32)
    assert stats.mcnemar_exact(10, 2) == pytest.approx(158 / 4096)       # 2 * (1 + 12 + 66) / 2^12
    assert stats.mcnemar_exact(3, 3) == 1.0                             # equal splits cap at 1
    assert stats.mcnemar_exact(0, 0) == 1.0                             # no question differs: nothing to test
    assert stats.mcnemar_exact(4, 1) == stats.mcnemar_exact(1, 4)


def test_holm_steps_the_smallest_p_up_by_the_family_size_and_never_decreases():
    assert stats.holm([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.06, 0.06])   # 0.01*3, 0.03*2, then max(0.06, 0.04*1)
    assert stats.holm([0.5]) == [0.5]
    assert stats.holm([0.4, 0.9]) == pytest.approx([0.8, 0.9])
    assert stats.holm([0.6, 0.7]) == [1.0, 1.0]                          # capped at 1
    assert stats.holm([]) == []


def test_bootstrap_is_reproducible_and_depends_on_its_seed_only():
    values = [0.2, 1.1, 0.9, 0.0, 1.4, 0.8, 1.0, 0.1, 1.3, 0.7, 0.55, 0.95]
    assert stats.bootstrap(values, seed="a") == stats.bootstrap(values, seed="a")
    assert stats.bootstrap(values, resamples=300, seed="a") != stats.bootstrap(values, resamples=300, seed="b")
    low, high = stats.bootstrap(values, seed="a")
    assert 0.4 <= low <= sum(values) / len(values) <= high <= 1.1


def test_bootstrap_of_equal_values_or_none_is_degenerate_and_a_statistic_can_be_a_percentile():
    assert stats.bootstrap([2.0, 2.0, 2.0]) == (2.0, 2.0)
    assert stats.bootstrap([]) == (None, None)
    values = [float(i) for i in range(1, 101)]
    low, high = stats.bootstrap(values, lambda v: sorted(v)[len(v) // 2], resamples=2000, seed=1)
    assert 40 <= low < 51 < high <= 62                                   # the median of 1..100 is about 50


def test_a_bootstrap_interval_of_a_mean_covers_the_truth_about_as_often_as_it_says():
    rng = random.Random(11)
    hits = 0
    for trial in range(300):
        sample = [rng.gauss(10, 3) for _ in range(40)]
        low, high = stats.bootstrap(sample, resamples=500, seed=trial)
        hits += low <= 10 <= high
    assert hits >= 270                                                    # nominal 285 of 300


def test_paired_bootstrap_gives_the_difference_and_resamples_the_questions_together():
    diff, (low, high) = stats.paired_bootstrap([1, 1, 1, 1], [0, 0, 0, 0])
    assert (diff, low, high) == (1.0, 1.0, 1.0)
    a, b = [1, 1, 1, 0, 1, 1, 0, 1], [1, 0, 1, 0, 0, 1, 0, 1]
    diff, (low, high) = stats.paired_bootstrap(a, b, seed="x")
    assert diff == pytest.approx(0.25) and low < diff < high
    assert stats.paired_bootstrap(a, b, seed="x") == (diff, (low, high))
    flat, (low_flat, high_flat) = stats.paired_bootstrap(a, a, seed="x")
    assert flat == 0 and low_flat == high_flat == 0                       # an arm against itself differs by exactly nothing
    assert stats.paired_bootstrap([], []) == (None, (None, None))


def test_paired_bootstrap_refuses_arms_that_are_not_on_the_same_questions():
    with pytest.raises(ValueError, match="one value per question"):
        stats.paired_bootstrap([1, 0, 1], [1, 0])
