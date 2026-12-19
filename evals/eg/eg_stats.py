"""Small, dependency-free statistics for the E-G evaluation (RG3).

Bootstrap settings match evals/er/analyze.py: 10,000 resamples, seed 42, 2.5/97.5
percentiles, question-level resampling (paired when comparing two configurations).
"""

import random
from collections.abc import Sequence
from math import comb

BOOTSTRAP = 10_000
SEED = 42


def mean(values: Sequence[float]) -> float | None:
    return sum(values) / len(values) if values else None


def rounded(value: float | None, digits: int = 4) -> float | None:
    return None if value is None else round(value, digits)


def bootstrap_ci(values: Sequence[float], seed: int = SEED) -> list[float] | None:
    """95% percentile interval of the mean, resampling items with replacement."""
    if not values:
        return None
    rng = random.Random(seed)
    n = len(values)
    means = sorted(sum(rng.choice(values) for _ in range(n)) / n for _ in range(BOOTSTRAP))
    return [round(means[int(0.025 * BOOTSTRAP)], 4), round(means[int(0.975 * BOOTSTRAP) - 1], 4)]


def paired_diff(a: Sequence[float], b: Sequence[float], seed: int = SEED) -> dict:
    """Mean of a - b per item and its paired bootstrap interval."""
    if len(a) != len(b):
        raise ValueError("paired samples must have the same length")
    diffs = [x - y for x, y in zip(a, b, strict=True)]
    return {
        "a": rounded(mean(a)),
        "b": rounded(mean(b)),
        "diff": rounded(mean(diffs)),
        "diff_ci95": bootstrap_ci(diffs, seed),
    }


def mcnemar_exact(a: Sequence[bool], b: Sequence[bool]) -> dict:
    """Exact two-sided McNemar test on paired binary outcomes.

    only_a = items where a succeeds and b fails; only_b the reverse. Under H0 the
    discordant items split Binomial(n, 1/2); p = min(1, 2 * P(X <= min(only_a, only_b))).
    """
    if len(a) != len(b):
        raise ValueError("paired samples must have the same length")
    only_a = sum(x and not y for x, y in zip(a, b, strict=True))
    only_b = sum(y and not x for x, y in zip(a, b, strict=True))
    n = only_a + only_b
    if n == 0:
        p = 1.0
    else:
        tail = sum(comb(n, i) for i in range(min(only_a, only_b) + 1)) / 2**n
        p = min(1.0, 2 * tail)
    return {"only_a": only_a, "only_b": only_b, "discordant": n, "p_value": round(p, 6)}


def cohen_kappa(a: Sequence[object], b: Sequence[object]) -> float | None:
    """Unweighted Cohen's kappa for two raters over the same items."""
    if len(a) != len(b):
        raise ValueError("ratings must have the same length")
    if not a:
        return None
    labels = sorted(set(a) | set(b), key=str)
    n = len(a)
    observed = sum(x == y for x, y in zip(a, b, strict=True)) / n
    expected = sum((list(a).count(c) / n) * (list(b).count(c) / n) for c in labels)
    if expected == 1:
        return 1.0 if observed == 1 else None
    return round((observed - expected) / (1 - expected), 4)


def weighted_kappa(a: Sequence[int], b: Sequence[int], categories: int = 5) -> float | None:
    """Linearly weighted Cohen's kappa for an ordinal 0..categories-1 scale."""
    if len(a) != len(b):
        raise ValueError("ratings must have the same length")
    if not a:
        return None
    n = len(a)
    span = categories - 1
    pa = [list(a).count(c) / n for c in range(categories)]
    pb = [list(b).count(c) / n for c in range(categories)]
    observed = sum(abs(x - y) / span for x, y in zip(a, b, strict=True)) / n
    expected = sum(
        pa[i] * pb[j] * abs(i - j) / span for i in range(categories) for j in range(categories)
    )
    if expected == 0:
        return 1.0 if observed == 0 else None
    return round(1 - observed / expected, 4)
