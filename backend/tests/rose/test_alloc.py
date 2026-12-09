from fractions import Fraction

import pytest

from rose import alloc


def test_every_bag_is_three_non_negative_integers_summing_36():
    for weights in ([1, 3, 4], [2, 5, 7], [1, 1, 1], [7, 2, 3], [0, 1, 2]):
        rows = alloc.plan_shift(weights, 30)
        for row in rows:
            grams = row["grams"]
            assert len(grams) == 3
            assert all(isinstance(g, int) and g >= 0 for g in grams)
            assert sum(grams) == 36


def test_cumulative_drift_never_exceeds_one_gram():
    for weights in ([1, 3, 4], [2, 5, 7], [1, 1, 1], [7, 2, 3], [0, 1, 2], [5, 8, 13]):
        rows = alloc.plan_shift(weights, 30)
        for row in rows:
            assert row["max_abs_drift"] <= 1.0 + 1e-12
            for drift in row["drift_grams"]:
                assert abs(drift) <= 1.0 + 1e-12


def test_final_totals_match_ratio_exactly_when_denominator_divides_total():
    # 1:3:4 => 三色 30 袋总 1080 克，分别应领 135 / 405 / 540，整除，最终零漂移。
    rows = alloc.plan_shift([1, 3, 4], 30)
    assert rows[-1]["cumulative_actual"] == [135, 405, 540]
    assert rows[-1]["drift_grams"] == [0.0, 0.0, 0.0]
    assert sum(rows[-1]["cumulative_actual"]) == 1080


def test_no_overdraft_total_weight_is_exact_every_bag():
    # 旧法（各色独立向上取整）在 1:3:4 上每袋多扣 1 克，30 袋恰多扣 30 克。
    assert alloc.ceiling_overdraft_per_bag([1, 3, 4]) == 1
    rows = alloc.plan_shift([1, 3, 4], 30)
    # 新法每袋恒为 36 克，全程零多扣。
    assert all(sum(r["grams"]) == 36 for r in rows)
    assert sum(sum(r["grams"]) for r in rows) == 30 * 36


@pytest.mark.parametrize("weights", ([3, 7, 11], [4, 9, 5], [1, 2, 4]))
def test_randomized_ratios_stay_reconciled(weights):
    rows = alloc.plan_shift(weights, 30)
    shares = alloc.normalize_weights(weights)
    cumulative = [0, 0, 0]
    for row in rows:
        cumulative = [cumulative[i] + row["grams"][i] for i in range(3)]
        issued = row["seq"] * 36
        for i in range(3):
            expected = Fraction(issued) * shares[i]
            assert abs(Fraction(cumulative[i]) - expected) <= 1


def test_zero_weight_color_gets_nothing():
    rows = alloc.plan_shift([0, 1, 1], 30)
    assert all(row["grams"][0] == 0 for row in rows)
    assert all(row["cumulative_actual"][0] == 0 for row in rows)


def test_invalid_weights_rejected():
    with pytest.raises(ValueError):
        alloc.normalize_weights([0, 0, 0])
    with pytest.raises(ValueError):
        alloc.normalize_weights([1, -1, 2])
    with pytest.raises(ValueError):
        alloc.normalize_weights([1, 2])


def _reference_choose(shares, cumulative, bags_so_far):
    """独立的 Fraction 全枚举参考实现，用作整数优化版的正确性基准。"""
    issued_total = (bags_so_far + 1) * alloc.BAG_GRAMS
    expected = [Fraction(issued_total) * s for s in shares]
    bag_expected = [Fraction(alloc.BAG_GRAMS) * s for s in shares]
    best, best_key = None, None
    for cand in alloc.ALL_CANDIDATES:
        new_cum = [cumulative[i] + cand[i] for i in range(3)]
        drift = [new_cum[i] - expected[i] for i in range(3)]
        if any(abs(d) > alloc.DRIFT_LIMIT for d in drift):
            continue
        key = (
            max(abs(d) for d in drift),
            sum(d * d for d in drift),
            sum((Fraction(cand[i]) - bag_expected[i]) ** 2 for i in range(3)),
            cand,
        )
        if best_key is None or key < best_key:
            best_key, best = key, cand
    return best


def test_integer_implementation_matches_fraction_reference():
    for weights in (
        [1, 3, 4], [2, 5, 7], [1, 1, 1], [7, 2, 3], [0, 1, 2],
        [3, 7, 11], [4, 9, 5], [1, 2, 4], [5, 8, 13], [1, 100, 1],
    ):
        shares = alloc.normalize_weights(weights)
        cumulative = [0, 0, 0]
        for k in range(30):
            got = alloc.choose_bag(shares, cumulative, k)
            want = _reference_choose(shares, cumulative, k)
            assert got == want, (weights, k)
            cumulative = [cumulative[i] + got[i] for i in range(3)]
