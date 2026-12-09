"""The statistics the published numbers use (docs/plans/0002-model-evals.md, "Statistics"), standard library only.

    wilson(k, n)                         95% Wilson interval of a pass rate: k of n
    bootstrap(values, statistic)         percentile bootstrap interval of a statistic of one sample (a mean, a percentile)
    paired_bootstrap(a, b, statistic)    the same for the difference of two arms' statistics, resampling the questions
    mcnemar_exact(a_only, b_only)        exact two-sided McNemar test on the questions only one of two arms got right
    holm(pvalues)                        Holm's step-down adjustment of a family of p-values

The unit is the question: a bootstrap resamples whole questions, so a question's two arms stay together. Every resample
is drawn from a generator seeded with the caller's `seed` (a string or a number), so the same inputs give the same interval
and a number's interval does not move when another number is added. `RESAMPLES` is the plan's 10,000.
"""

import math
import random
import statistics

RESAMPLES = 10_000
Z95 = 1.959963984540054        # the 97.5th percentile of the standard normal


def wilson(k, n, z=Z95):
    """`(low, high)`, the Wilson score interval of `k` successes in `n` trials; `(None, None)` for no trials. Unlike the
    normal approximation it stays inside 0 and 1 and is not zero-width at 0 of n or n of n."""
    if not n:
        return None, None
    p = k / n
    denominator = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denominator
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denominator
    return max(0.0, centre - half), min(1.0, centre + half)


def mean(values):
    return statistics.fmean(values)


def _interval(draws, level):
    draws.sort()
    tail = (1 - level) / 2
    last = len(draws) - 1
    return draws[max(0, math.floor(tail * last))], draws[min(last, math.ceil((1 - tail) * last))]


def bootstrap(values, statistic=mean, *, resamples=RESAMPLES, seed=0, level=0.95):
    """`(low, high)`, the percentile bootstrap interval of `statistic(values)` over resamples of the values with
    replacement; `(None, None)` for no values. A sample of one value (or of equal values) has a zero-width interval."""
    values = list(values)
    if not values:
        return None, None
    if len(set(values)) == 1:
        point = statistic(values)
        return point, point
    rng = random.Random(f"bootstrap:{seed}")
    n = len(values)
    return _interval([statistic(rng.choices(values, k=n)) for _ in range(resamples)], level)


def paired_bootstrap(a, b, statistic=mean, *, resamples=RESAMPLES, seed=0, level=0.95):
    """`(difference, (low, high))`: `statistic(a) - statistic(b)` for two arms' values on the same questions (`a[i]` and
    `b[i]` are question i's), and the percentile interval of it over resamples of the questions. The interval is None for
    no questions."""
    a, b = list(a), list(b)
    if len(a) != len(b):
        raise ValueError(f"a paired comparison needs one value per question in each arm: {len(a)} and {len(b)}")
    if not a:
        return None, (None, None)
    point = statistic(a) - statistic(b)
    if len(set(a)) == 1 and len(set(b)) == 1:
        return point, (point, point)
    rng = random.Random(f"paired:{seed}")
    n = len(a)
    draws = []
    for _ in range(resamples):
        picked = rng.choices(range(n), k=n)
        draws.append(statistic([a[i] for i in picked]) - statistic([b[i] for i in picked]))
    return point, _interval(draws, level)


def mcnemar_exact(a_only, b_only):
    """The exact two-sided p-value of McNemar's test: of the `a_only + b_only` questions on which the arms differ, `a_only`
    went to one arm, and under no difference each is a fair coin. Twice the smaller binomial tail, at most 1; 1 for no
    differing question."""
    n = a_only + b_only
    if not n:
        return 1.0
    tail = sum(math.comb(n, i) for i in range(min(a_only, b_only) + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def holm(pvalues):
    """Holm's adjusted p-values for a family, in the order given: the i-th smallest times (m - i), made non-decreasing and
    capped at 1."""
    m = len(pvalues)
    order = sorted(range(m), key=lambda i: pvalues[i])
    adjusted, running = [0.0] * m, 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (m - rank) * pvalues[i]))
        adjusted[i] = running
    return adjusted
