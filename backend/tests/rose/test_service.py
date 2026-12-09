import threading

import pytest

from rose import alloc, storage
from rose.errors import RoseError
from rose import service

WEIGHTS = [1, 3, 4]
COLORS = ["rose", "indigo", "ecru"]
STOCKS = [200, 500, 700]


def open_rose_shift(db, code="ROSE-SHIFT-01", bag_count=30):
    return service.open_shift(
        db,
        code=code,
        weights=WEIGHTS,
        colors=COLORS,
        bag_count=bag_count,
        stocks=list(STOCKS),
    )


def test_full_shift_thirty_bags_reconciles_within_one_gram(db):
    shift = open_rose_shift(db)
    shift_id = shift["id"]
    for seq in range(1, 31):
        order = service.issue_bag(
            db, shift_id=shift_id, idempotency_key=f"key-{seq:03d}-abcdef"
        )
        assert order["bag_seq"] == seq
        assert order["total_grams"] == 36
        assert sum(c["grams"] for c in order["colors"]) == 36

    report = service.shift_reconciliation(db, shift_id)
    assert report["bags_issued"] == 30
    assert report["total_actual_grams"] == 1080
    assert report["all_within_one_gram"] is True
    assert [c["cumulative_actual"] for c in report["colors"]] == [135, 405, 540]
    assert all(c["within_one_gram"] for c in report["colors"])

    detail = service.get_shift(db, shift_id)
    assert detail["issued_bags"] == 30
    # 库存实扣 1080 克，三色剩余与初始一致对得上。
    assert detail["stocks"] == [
        STOCKS[0] - 135,
        STOCKS[1] - 405,
        STOCKS[2] - 540,
    ]


def test_idempotent_retry_does_not_debit_twice(db):
    shift = open_rose_shift(db)
    first = service.issue_bag(
        db, shift_id=shift["id"], idempotency_key="retry-key-0001"
    )
    stock_after_first = service.get_shift(db, shift["id"])["stocks"]

    # 模拟“回信中断后重试”：同一幂等键再次提交。
    second = service.issue_bag(
        db, shift_id=shift["id"], idempotency_key="retry-key-0001"
    )
    assert second["replayed"] is True
    assert first["replayed"] is False
    assert second["id"] == first["id"]
    assert second["bag_seq"] == first["bag_seq"]
    assert second["colors"] == first["colors"]

    stock_after_retry = service.get_shift(db, shift["id"])["stocks"]
    assert stock_after_retry == stock_after_first

    report = service.shift_reconciliation(db, shift["id"])
    assert report["bags_issued"] == 1
    assert report["total_actual_grams"] == 36

    # 原单能按幂等键查回各色实扣明细。
    fetched = service.get_order_by_key(db, "retry-key-0001")
    assert fetched["id"] == first["id"]
    assert len(fetched["colors"]) == 3
    assert all("grams" in c and "drift_grams" in c for c in fetched["colors"])


def test_concurrent_last_two_bags_are_serialized_without_duplicate(db, tmp_path):
    shift = open_rose_shift(db, bag_count=30)
    shift_id = shift["id"]
    # 先发出前 28 袋。
    for seq in range(1, 29):
        service.issue_bag(db, shift_id=shift_id, idempotency_key=f"pre-{seq:03d}-xyz")

    results: list[dict] = []
    errors: list[Exception] = []

    def worker(key: str):
        # 每人各自持有连接，模拟两个库房终端同时提交。
        conn = storage.connect(_db_path(db))
        try:
            results.append(
                service.issue_bag(conn, shift_id=shift_id, idempotency_key=key)
            )
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)
        finally:
            conn.close()

    threads = [
        threading.Thread(target=worker, args=("last-bag-29-alpha",)),
        threading.Thread(target=worker, args=("last-bag-30-bravo",)),
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert not errors, errors
    assert sorted(r["bag_seq"] for r in results) == [29, 30]
    assert len({r["id"] for r in results}) == 2
    report = service.shift_reconciliation(db, shift_id)
    assert report["bags_issued"] == 30
    assert report["all_within_one_gram"] is True


def _db_path(conn):
    return conn.execute("PRAGMA database_list").fetchone()[2]


def test_cannot_issue_beyond_planned_bags(db):
    shift = open_rose_shift(db, bag_count=1)
    service.issue_bag(db, shift_id=shift["id"], idempotency_key="only-one-0001")
    with pytest.raises(RoseError) as exc:
        service.issue_bag(db, shift_id=shift["id"], idempotency_key="overflow-0002")
    assert exc.value.status == 409


def test_shortage_blocks_issue_and_preserves_stock(db):
    shift = service.open_shift(
        db,
        code="ROSE-LOW-STOCK",
        weights=[1, 3, 4],
        colors=COLORS,
        bag_count=5,
        stocks=[0, 500, 700],  # 第一色无库存
    )
    before = service.get_shift(db, shift["id"])["stocks"]
    with pytest.raises(RoseError) as exc:
        service.issue_bag(db, shift_id=shift["id"], idempotency_key="short-000001")
    assert exc.value.status == 409
    assert service.get_shift(db, shift["id"])["stocks"] == before
    assert service.shift_reconciliation(db, shift["id"])["bags_issued"] == 0


def test_duplicate_shift_code_conflicts(db):
    open_rose_shift(db, code="DUP-CODE-01")
    with pytest.raises(RoseError) as exc:
        open_rose_shift(db, code="DUP-CODE-01")
    assert exc.value.status == 409


def test_each_bag_matches_color_fit_and_reconciles_against_plan(db):
    shift = open_rose_shift(db)
    plan = alloc.plan_shift(WEIGHTS, 30)
    for seq in range(1, 31):
        order = service.issue_bag(
            db, shift_id=shift["id"], idempotency_key=f"fit-{seq:03d}-pqrs"
        )
        assert [c["grams"] for c in order["colors"]] == plan[seq - 1]["grams"]
