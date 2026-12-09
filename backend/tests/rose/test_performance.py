import os
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from rose import alloc, storage, service


def _percentile(values, pct):
    ordered = sorted(values)
    rank = (len(ordered) - 1) * pct
    low = int(rank)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (rank - low)


def test_issue_bag_p95_under_80ms_hot_path(tmp_path):
    # 预热算法热路径，剔除一次性解释器冷抖动，只衡量稳态处理成本。
    shares = alloc.normalize_weights([1, 3, 4])
    warm = [0, 0, 0]
    for index in range(30):
        bag = alloc.choose_bag(shares, warm, index)
        warm = [warm[i] + bag[i] for i in range(3)]

    path = os.path.join(tmp_path, "perf.db")
    storage.init_db(path)
    conn = storage.connect(path)
    try:
        shift = service.open_shift(
            conn,
            code="PERF-GUARD-01",
            weights=[1, 3, 4],
            colors=["rose", "indigo", "ecru"],
            bag_count=30,
            stocks=[9000, 9000, 9000],
        )
        latencies = []
        for seq in range(1, 31):
            start = time.perf_counter()
            service.issue_bag(
                conn, shift_id=shift["id"], idempotency_key=f"perf-{seq:03d}-guard"
            )
            latencies.append((time.perf_counter() - start) * 1000)
    finally:
        conn.close()

    p95 = _percentile(latencies, 0.95)
    # 留足裕量：稳态服务层 p95 实测在 1ms 量级，护栏设为题目阈值的一半。
    assert p95 < 40.0, f"服务层发袋 p95={p95:.2f}ms 超出护栏"
