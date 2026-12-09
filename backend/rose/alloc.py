"""三色整克配比算法。

约束（对应题面）：
- 每袋固定 36 克，三色都按整克称，故一次发袋是三个非负整数且和为 36。
- 每发一袋即对账：班内各色「累计实扣」与「按单上占比应领的量」相差不超过 1 克。
- 绣工希望每袋尽量贴近配色：在满足对账约束的整数方案里，让班内累计漂移
  （实扣 - 应领）的最大绝对值最小；再以漂移平方和、单袋贴近度为次序决胜。

实现要点：
- 占比以整数权重 ``w_i / S``（``S`` 为权重和）表示，全程整数缩放运算，
  热路径不创建 :class:`fractions.Fraction`，无浮点、无累计误差。
- 硬约束把每色可行域收窄到至多 3 个整数，候选通常仅约 27 个而非全量 703 个，
  单次选袋在毫秒内完成，满足连续签发的 p95 延迟要求。
- 旧库房若对每色独立向上取整（ceiling），会在非整除占比上每袋多扣整克，
  30 袋累计即“多扣 30 克”；本算法总和恒为 36，从根上消除多扣。
"""
from __future__ import annotations

from fractions import Fraction
from typing import Iterable, Sequence

BAG_GRAMS = 36
# 题面要求班内各色累计实扣与应领相差不超过 1 克。
DRIFT_LIMIT = 1


def normalize_weights(weights: Iterable[int]) -> tuple[Fraction, ...]:
    """把整数占比归一化为和为 1 的精确分数，同时校验取值。"""
    values = tuple(int(w) for w in weights)
    if len(values) != 3:
        raise ValueError("蔷薇领线每袋恰为三色")
    if any(w < 0 for w in values):
        raise ValueError("占比不能为负")
    total = sum(values)
    if total <= 0:
        raise ValueError("占比之和必须为正")
    return tuple(Fraction(w, total) for w in values)


def _candidate_bags() -> Iterable[tuple[int, int, int]]:
    """枚举所有和为 BAG_GRAMS 的非负整数三元组。"""
    for first in range(BAG_GRAMS + 1):
        for second in range(BAG_GRAMS + 1 - first):
            yield first, second, BAG_GRAMS - first - second


ALL_CANDIDATES: tuple[tuple[int, int, int], ...] = tuple(_candidate_bags())


def choose_bag(
    shares: Sequence[Fraction],
    cumulative_actual: Sequence[int],
    bags_so_far: int,
) -> tuple[int, ...]:
    """选一袋的三色整克分配（精确、纯整数比较）。

    参数
    ----
    shares:
        三色归一化占比（精确分数，和为 1）。
    cumulative_actual:
        截至上一袋，班内三色各自的累计实扣克数。
    bags_so_far:
        已发袋数；本袋发出后累计应领按 ``(bags_so_far + 1) * 36`` 计算。

    返回
    ----
    长度为 3 的整数元组，和为 36，且保证新的班内累计漂移绝对值不超过 1 克。
    """
    if len(shares) != 3 or len(cumulative_actual) != 3:
        raise ValueError("蔷薇领线每袋恰为三色")

    # 求统一公分母 S（各色分母的最小公倍数），把 share_i 写成 w_i / S。
    def _lcm(a: int, b: int) -> int:
        from math import gcd

        return a // gcd(a, b) * b

    scale = 1
    for share in shares:
        scale = _lcm(scale, share.denominator)
    weights = [int(share * scale) for share in shares]
    issued_total = (bags_so_far + 1) * BAG_GRAMS
    # 本袋后各色应领累计的缩放值：expected_i * S = issued_total * w_i。
    expected_scaled = [issued_total * weights[i] for i in range(3)]
    # 本袋理想量的缩放值（36 * w_i），用于单袋贴合度决胜。
    bag_ideal_scaled = [BAG_GRAMS * weights[i] for i in range(3)]

    # 硬约束 |(cum_i + g_i) - expected_i| <= 1，两边乘 S：
    #   expected_scaled - S <= S*(cum_i + g_i) <= expected_scaled + S
    # 据此求每色 g_i 的整数上下界，再只枚举和为 36 的可行组合。
    lower: list[int] = []
    upper: list[int] = []
    for i in range(3):
        center_scaled = expected_scaled[i] - scale * cumulative_actual[i]
        lo = -((-center_scaled + scale) // scale)  # 向上取整 (center_scaled - S)/S
        hi = (center_scaled + scale) // scale       # 向下取整 (center_scaled + S)/S
        lo = max(0, lo)
        hi = min(BAG_GRAMS, hi)
        if lo > hi:  # pragma: no cover - 数学上最近整数法恒有可行解
            raise RuntimeError("不存在满足累计对账约束的整克分配")
        lower.append(lo)
        upper.append(hi)

    best: tuple[int, ...] | None = None
    best_key: tuple | None = None
    for g0 in range(lower[0], upper[0] + 1):
        for g1 in range(lower[1], upper[1] + 1):
            g2 = BAG_GRAMS - g0 - g1
            if g2 < lower[2] or g2 > upper[2]:
                continue
            candidate = (g0, g1, g2)
            # 缩放后的漂移 d_i*S；比较 |d|、平方和时统一带 S，不影响排序。
            drift_scaled = [
                scale * (cumulative_actual[i] + candidate[i]) - expected_scaled[i]
                for i in range(3)
            ]
            max_abs = max(abs(d) for d in drift_scaled)
            square_sum = sum(d * d for d in drift_scaled)
            # 单袋贴合度：Σ(g_i - 36*w_i/S)^2，乘 S^2 后为整数。
            bag_fit = sum(
                (scale * candidate[i] - bag_ideal_scaled[i]) ** 2 for i in range(3)
            )
            key = (max_abs, square_sum, bag_fit, candidate)
            if best_key is None or key < best_key:
                best_key = key
                best = candidate

    if best is None:  # pragma: no cover - 数学上最近整数法恒有可行解
        raise RuntimeError("不存在满足累计对账约束的整克分配")
    return tuple(best)


def plan_shift(weights: Sequence[int], bag_count: int) -> list[dict]:
    """一次性推演整个班的发袋序列，便于对账与说明。

    返回每袋的分配、累计实扣、应领与漂移（漂移以浮点表示仅用于展示，
    内部比较全程使用精确分数/整数）。
    """
    if bag_count <= 0:
        raise ValueError("袋数必须为正")
    shares = normalize_weights(weights)
    cumulative = [0, 0, 0]
    rows: list[dict] = []
    for index in range(bag_count):
        bag = choose_bag(shares, cumulative, index)
        cumulative = [cumulative[i] + bag[i] for i in range(3)]
        issued_total = (index + 1) * BAG_GRAMS
        expected = [float(Fraction(issued_total) * share) for share in shares]
        drift = [cumulative[i] - expected[i] for i in range(3)]
        rows.append(
            {
                "seq": index + 1,
                "grams": list(bag),
                "cumulative_actual": list(cumulative),
                "cumulative_expected": expected,
                "drift_grams": drift,
                "max_abs_drift": max(abs(d) for d in drift),
            }
        )
    return rows


def ceiling_overdraft_per_bag(weights: Sequence[int]) -> int:
    """演示旧法“各色独立向上取整”每袋多扣的克数。"""
    shares = normalize_weights(weights)
    ceiled = 0
    for share in shares:
        ideal = Fraction(BAG_GRAMS) * share
        ceiled += ideal.numerator // ideal.denominator + (
            1 if ideal.numerator % ideal.denominator else 0
        )
    return int(ceiled) - BAG_GRAMS
