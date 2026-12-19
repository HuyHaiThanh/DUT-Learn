from math import comb

import pytest
from eg_stats import (
    bootstrap_ci,
    cohen_kappa,
    mcnemar_exact,
    paired_diff,
    weighted_kappa,
)


def test_mcnemar_matches_hand_computation():
    # 6 items only a succeeds, 1 only b: p = 2 * P(X <= 1), X ~ Bin(7, 0.5).
    a = [True] * 6 + [False] + [True] * 3 + [False] * 2
    b = [False] * 6 + [True] + [True] * 3 + [False] * 2
    result = mcnemar_exact(a, b)
    assert (result["only_a"], result["only_b"], result["discordant"]) == (6, 1, 7)
    assert result["p_value"] == pytest.approx(2 * (comb(7, 0) + comb(7, 1)) / 2**7, abs=1e-6)


def test_mcnemar_without_discordant_pairs_is_one():
    assert mcnemar_exact([True, False], [True, False])["p_value"] == 1.0
    assert mcnemar_exact([True] * 3, [False] * 3)["p_value"] == pytest.approx(0.25)


def test_paired_bootstrap_is_deterministic_and_contains_mean():
    a, b = [4, 3, 2, 4, 1, 0, 3], [3, 3, 1, 2, 1, 1, 3]
    first, second = paired_diff(a, b), paired_diff(a, b)
    assert first == second
    low, high = first["diff_ci95"]
    assert low <= first["diff"] <= high
    assert bootstrap_ci([]) is None
    with pytest.raises(ValueError):
        paired_diff([1], [1, 2])


def test_kappas():
    assert cohen_kappa(["có", "không", "có"], ["có", "không", "có"]) == 1.0
    assert cohen_kappa(["có", "không"], ["không", "có"]) == -1.0
    assert weighted_kappa([0, 2, 4, 4], [0, 2, 4, 4]) == 1.0
    # One step apart is penalised less than four steps apart.
    near = weighted_kappa([0, 1, 2, 3, 4], [1, 1, 2, 3, 4])
    far = weighted_kappa([0, 1, 2, 3, 4], [4, 1, 2, 3, 4])
    assert near > far
    assert weighted_kappa([], []) is None
