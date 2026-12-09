"""蔷薇领线业务服务：开班、逐袋签发、对账与原单查回。"""
from __future__ import annotations

import sqlite3
from fractions import Fraction

from rose import alloc
from rose.errors import RoseError as DomainError
from rose.storage import immediate

COLOR_FIELDS = ("color1", "color2", "color3")
STOCK_FIELDS = ("stock_c1", "stock_c2", "stock_c3")
WEIGHT_FIELDS = ("weight_c1", "weight_c2", "weight_c3")


def _colors(shift: sqlite3.Row) -> list[str]:
    return [shift[field] for field in COLOR_FIELDS]


def _weights(shift: sqlite3.Row) -> list[int]:
    return [shift[field] for field in WEIGHT_FIELDS]


def _stocks(shift: sqlite3.Row) -> list[int]:
    return [shift[field] for field in STOCK_FIELDS]


def open_shift(
    conn: sqlite3.Connection,
    *,
    code: str,
    weights: list[int],
    colors: list[str],
    bag_count: int,
    stocks: list[int],
    bag_grams: int = alloc.BAG_GRAMS,
) -> dict:
    if bag_grams != alloc.BAG_GRAMS:
        raise DomainError(422, f"每袋定重必须为 {alloc.BAG_GRAMS} 克")
    if len(weights) != 3 or len(colors) != 3 or len(stocks) != 3:
        raise DomainError(422, "蔷薇领线需要三色的占比、名称与库存")
    if len(set(colors)) != 3:
        raise DomainError(422, "三色名称不可重复")
    if any(w < 0 for w in weights) or sum(weights) <= 0:
        raise DomainError(422, "三色占比须为非负整数且总和为正")
    if not 1 <= bag_count <= 30:
        raise DomainError(422, "连发票据袋数须在 1 到 30 之间")
    if any(s < 0 for s in stocks):
        raise DomainError(422, "库存不能为负")

    with immediate(conn):
        try:
            cur = conn.execute(
                "INSERT INTO rose_shifts(code,bag_grams,bag_count,"
                "weight_c1,weight_c2,weight_c3,color1,color2,color3,"
                "stock_c1,stock_c2,stock_c3) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    code, bag_grams, bag_count,
                    weights[0], weights[1], weights[2],
                    colors[0], colors[1], colors[2],
                    stocks[0], stocks[1], stocks[2],
                ),
            )
        except sqlite3.IntegrityError:
            raise DomainError(409, f"班次 {code} 已存在") from None
        shift_id = cur.lastrowid
    return get_shift(conn, shift_id)


def _load_shift_locked(conn: sqlite3.Connection, shift_id: int) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM rose_shifts WHERE id=? ", (shift_id,),
    ).fetchone()
    if row is None:
        raise DomainError(404, "领线班次不存在")
    return row


def _existing_order(conn: sqlite3.Connection, idempotency_key: str) -> dict | None:
    row = conn.execute(
        "SELECT * FROM rose_orders WHERE idempotency_key=?", (idempotency_key,),
    ).fetchone()
    if row is None:
        return None
    return order_detail(conn, row["id"])


def issue_bag(
    conn: sqlite3.Connection, *, shift_id: int, idempotency_key: str
) -> dict:
    """签发一袋；同幂等键重试只回放首单，不重复扣线。"""
    with immediate(conn):
        # 唯一索引兜底：即便并发首插也只有一单成功，其余转为回放。
        existing = _existing_order(conn, idempotency_key)
        if existing is not None:
            existing["replayed"] = True
            return existing

        shift = _load_shift_locked(conn, shift_id)
        colors = _colors(shift)
        weights = _weights(shift)
        stocks = _stocks(shift)
        bags_so_far = shift["issued_bags"]
        if bags_so_far >= shift["bag_count"]:
            raise DomainError(409, "本班 30 袋已全部签发完毕")

        # 取截至当前的班内累计实扣（按固定颜色顺序）。
        cumulative = [0, 0, 0]
        if bags_so_far:
            totals = conn.execute(
                "SELECT color, SUM(grams) AS grams FROM rose_order_colors oc "
                "JOIN rose_orders o ON o.id=oc.order_id "
                "WHERE o.shift_id=? GROUP BY color",
                (shift_id,),
            ).fetchall()
            by_color = {r["color"]: r["grams"] for r in totals}
            cumulative = [by_color.get(color, 0) for color in colors]

        shares = alloc.normalize_weights(weights)
        bag = alloc.choose_bag(shares, cumulative, bags_so_far)

        shortages = [colors[i] for i in range(3) if bag[i] > stocks[i]]
        if shortages:
            raise DomainError(
                409, "库存不足以称出本袋，缺线颜色：" + "、".join(shortages)
            )

        bag_seq = bags_so_far + 1
        issued_total = bag_seq * alloc.BAG_GRAMS
        expected = [Fraction(issued_total) * share for share in shares]
        new_cumulative = [cumulative[i] + bag[i] for i in range(3)]
        drift = [new_cumulative[i] - expected[i] for i in range(3)]
        # 数据库层再断言一次硬约束，防御性保证对账承诺。
        if any(abs(d) > alloc.DRIFT_LIMIT for d in drift):
            raise DomainError(500, "整克分配破坏了班内对账约束")  # pragma: no cover

        try:
            order_cur = conn.execute(
                "INSERT INTO rose_orders(shift_id,idempotency_key,bag_seq,total_grams)"
                " VALUES (?,?,?,?)",
                (shift_id, idempotency_key, bag_seq, alloc.BAG_GRAMS),
            )
        except sqlite3.IntegrityError:
            # 并发下另一请求已用同键落单，回放其结果。
            replayed = _existing_order(conn, idempotency_key)
            if replayed is not None:
                replayed["replayed"] = True
                return replayed
            raise  # pragma: no cover

        order_id = order_cur.lastrowid
        bag_expected = [Fraction(alloc.BAG_GRAMS) * share for share in shares]
        for i in range(3):
            conn.execute(
                "INSERT INTO rose_order_colors(order_id,color,grams,expected_grams,"
                "cumulative_actual,cumulative_expected,drift_grams)"
                " VALUES (?,?,?,?,?,?,?)",
                (
                    order_id, colors[i], bag[i], float(bag_expected[i]),
                    new_cumulative[i], float(expected[i]), float(drift[i]),
                ),
            )
        for i in range(3):
            conn.execute(
                f"UPDATE rose_shifts SET {STOCK_FIELDS[i]}={STOCK_FIELDS[i]}-?,"
                " issued_bags=? WHERE id=?",
                (bag[i], bag_seq, shift_id),
            )

    return order_detail(conn, order_id)


def order_detail(conn: sqlite3.Connection, order_id: int) -> dict:
    order = conn.execute(
        "SELECT * FROM rose_orders WHERE id=?", (order_id,),
    ).fetchone()
    if order is None:
        raise DomainError(404, "领线单不存在")
    detail = dict(order)
    detail["colors"] = [
        dict(r)
        for r in conn.execute(
            "SELECT color,grams,expected_grams,cumulative_actual,"
            "cumulative_expected,drift_grams FROM rose_order_colors "
            "WHERE order_id=? ORDER BY rowid",
            (order_id,),
        )
    ]
    detail["replayed"] = False
    return detail


def get_order_by_key(conn: sqlite3.Connection, idempotency_key: str) -> dict:
    row = conn.execute(
        "SELECT id FROM rose_orders WHERE idempotency_key=?", (idempotency_key,),
    ).fetchone()
    if row is None:
        raise DomainError(404, "未找到该幂等键对应的领线单")
    return order_detail(conn, row["id"])


def get_shift(conn: sqlite3.Connection, shift_id: int) -> dict:
    shift = conn.execute(
        "SELECT * FROM rose_shifts WHERE id=?", (shift_id,),
    ).fetchone()
    if shift is None:
        raise DomainError(404, "领线班次不存在")
    data = dict(shift)
    data["weights"] = _weights(shift)
    data["colors"] = _colors(shift)
    data["stocks"] = _stocks(shift)
    data["orders"] = [
        dict(r)
        for r in conn.execute(
            "SELECT id,bag_seq,idempotency_key,total_grams,created_at "
            "FROM rose_orders WHERE shift_id=? ORDER BY bag_seq",
            (shift_id,),
        )
    ]
    return data


def shift_reconciliation(conn: sqlite3.Connection, shift_id: int) -> dict:
    """班内对账汇总：各色累计实扣、应领与漂移。"""
    shift = conn.execute(
        "SELECT * FROM rose_shifts WHERE id=?", (shift_id,),
    ).fetchone()
    if shift is None:
        raise DomainError(404, "领线班次不存在")
    colors = _colors(shift)
    shares = alloc.normalize_weights(_weights(shift))
    bags_so_far = shift["issued_bags"]
    issued_total = bags_so_far * alloc.BAG_GRAMS

    totals = conn.execute(
        "SELECT color, SUM(grams) AS grams FROM rose_order_colors oc "
        "JOIN rose_orders o ON o.id=oc.order_id WHERE o.shift_id=? GROUP BY color",
        (shift_id,),
    ).fetchall()
    by_color = {r["color"]: r["grams"] for r in totals}

    lines = []
    within_limit = True
    for i, color in enumerate(colors):
        actual = by_color.get(color, 0)
        expected = float(Fraction(issued_total) * shares[i])
        drift = actual - expected
        if abs(drift) > alloc.DRIFT_LIMIT:
            within_limit = False
        lines.append(
            {
                "color": color,
                "cumulative_actual": actual,
                "cumulative_expected": expected,
                "drift_grams": drift,
                "within_one_gram": abs(drift) <= alloc.DRIFT_LIMIT,
            }
        )
    return {
        "shift_id": shift_id,
        "bags_issued": bags_so_far,
        "bags_planned": shift["bag_count"],
        "total_actual_grams": issued_total,
        "all_within_one_gram": within_limit,
        "colors": lines,
    }
