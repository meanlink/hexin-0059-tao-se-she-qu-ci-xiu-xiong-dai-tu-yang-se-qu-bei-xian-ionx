"""蔷薇领线连发场景演示（不依赖网络/外部服务）。

运行（在 backend 目录）：
    python -I -m rose.demo
"""
from __future__ import annotations

import os
import sys
import tempfile
import threading
from pathlib import Path

# 兼容 `python -I`（隔离模式会忽略当前目录与 PYTHONPATH）。
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from rose import alloc, service, storage

WEIGHTS = [1, 3, 4]
COLORS = ["rose 蔷薇", "indigo 靛", "ecru 本白"]
BAGS = 30


def main() -> None:
    db_path = os.path.join(tempfile.mkdtemp(prefix="rose-demo-"), "rose.db")
    storage.init_db(db_path)
    conn = storage.connect(db_path)

    print("=" * 64)
    print("库房照蔷薇领线单连发 30 袋，每袋定重 36 克，占比 1:3:4")
    print("=" * 64)

    overdraft = alloc.ceiling_overdraft_per_bag(WEIGHTS)
    print(f"旧法（各色独立向上取整）每袋多扣 {overdraft} 克，30 袋累计多扣 {overdraft * BAGS} 克。")
    print("新法每袋三色整克且恒为 36 克，从根上消除多扣。\n")

    shift = service.open_shift(
        conn,
        code="ROSE-DEMO-001",
        weights=WEIGHTS,
        colors=COLORS,
        bag_count=BAGS,
        stocks=[300, 900, 1200],
    )
    sid = shift["id"]

    print(f"{'袋':>2} | {'三色克重':>14} | 累计实扣 (蔷薇/靛/本白) | 各色漂移(克)")
    print("-" * 64)
    for seq in range(1, BAGS + 1):
        order = service.issue_bag(conn, shift_id=sid, idempotency_key=f"demo-{seq:03d}-key01")
        grams = [c["grams"] for c in order["colors"]]
        cum = [c["cumulative_actual"] for c in order["colors"]]
        drift = [round(c["drift_grams"], 3) for c in order["colors"]]
        print(f"{seq:>2} | {str(grams):>14} | {str(cum):>20} | {drift}")

    report = service.shift_reconciliation(conn, sid)
    print("\n班内对账：")
    for line in report["colors"]:
        print(
            f"  {line['color']:<10} 累计实扣 {line['cumulative_actual']:>4}g  "
            f"应领 {line['cumulative_expected']:>6.2f}g  漂移 {line['drift_grams']:+.2f}g  "
            f"≤1g: {line['within_one_gram']}"
        )
    print(f"  总实扣 {report['total_actual_grams']}g / 应发 {BAGS * 36}g，"
          f"对账全部达标：{report['all_within_one_gram']}")

    # 回信中断后重试：同键回放，不重复扣线。
    before = service.get_shift(conn, sid)["stocks"]
    replay = service.issue_bag(conn, shift_id=sid, idempotency_key="demo-007-key01")
    after = service.get_shift(conn, sid)["stocks"]
    print("\n幂等重试第 7 袋：replayed =", replay["replayed"],
          "| 库存不变 =", before == after, "| 已发袋数仍为", report["bags_issued"])

    fetched = service.get_order_by_key(conn, "demo-001-key01")
    print("原单查回第 1 袋各色实扣明细：")
    for c in fetched["colors"]:
        print(f"  {c['color']:<10} 实扣 {c['grams']}g  漂移 {c['drift_grams']:+.2f}g")

    # 两人并发提交末两袋。
    shift2 = service.open_shift(
        conn, code="ROSE-DEMO-CONC", weights=WEIGHTS, colors=COLORS,
        bag_count=BAGS, stocks=[300, 900, 1200],
    )
    sid2 = shift2["id"]
    for seq in range(1, BAGS - 1):
        service.issue_bag(conn, shift_id=sid2, idempotency_key=f"pre-{seq:03d}-key02")

    results, errors = [], []

    def submit(key: str) -> None:
        local = storage.connect(db_path)
        try:
            results.append(service.issue_bag(local, shift_id=sid2, idempotency_key=key))
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)
        finally:
            local.close()

    threads = [
        threading.Thread(target=submit, args=("last-29-key02",)),
        threading.Thread(target=submit, args=("last-30-key02",)),
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    report2 = service.shift_reconciliation(conn, sid2)
    print("\n两人并发提交末两袋：错误 =", errors,
          "| 袋序 =", sorted(r["bag_seq"] for r in results),
          "| 最终袋数 =", report2["bags_issued"],
          "| 对账达标 =", report2["all_within_one_gram"])
    conn.close()


if __name__ == "__main__":
    main()
