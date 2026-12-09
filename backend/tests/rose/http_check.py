"""端到端 HTTP 自检：真实 uvicorn + urllib，覆盖连发、p95 延迟、幂等重试、查回。

运行（在 backend 目录）：
    python -I tests/rose/http_check.py
"""
from __future__ import annotations

import http.client
import json
import os
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import uvicorn  # noqa: E402

from rose.app import app  # noqa: E402


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class Client:
    def __init__(self, port: int):
        self.port = port

    def call(self, method: str, path: str, body: dict | None = None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        payload = json.dumps(body).encode() if body is not None else None
        conn.request(method, path, body=payload, headers={"Content-Type": "application/json"})
        resp = conn.getresponse()
        data = json.loads(resp.read().decode() or "{}")
        conn.close()
        return resp.status, data


class KeepAliveClient:
    """复用单一 TCP 连接，测量排除建连开销后的服务端处理延迟。"""

    def __init__(self, port: int):
        self.conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)

    def call(self, method: str, path: str, body: dict | None = None):
        payload = json.dumps(body).encode() if body is not None else None
        self.conn.request(method, path, body=payload, headers={"Content-Type": "application/json"})
        resp = self.conn.getresponse()
        data = json.loads(resp.read().decode() or "{}")
        return resp.status, data

    def close(self):
        self.conn.close()


def percentile(values: list[float], pct: float) -> float:
    ordered = sorted(values)
    if not ordered:
        return 0.0
    rank = (len(ordered) - 1) * pct
    low = int(rank)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (rank - low)


def main() -> int:
    db_dir = tempfile.mkdtemp(prefix="rose-http-")
    os.environ["ROSE_DB_PATH"] = os.path.join(db_dir, "rose_http.db")
    port = free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    client = Client(port)

    for _ in range(100):
        try:
            status, _ = client.call("GET", "/rose/health")
            if status == 200:
                break
        except OSError:
            time.sleep(0.05)
    else:
        print("server did not start")
        return 1

    failures: list[str] = []

    def check(condition: bool, message: str):
        print(("PASS" if condition else "FAIL"), "-", message)
        if not condition:
            failures.append(message)

    status, shift = client.call(
        "POST",
        "/rose/shifts",
        {
            "code": "ROSE-SHIFT-HTTP",
            "weights": [1, 3, 4],
            "colors": ["rose", "indigo", "ecru"],
            "bag_count": 30,
            "stocks": [200, 500, 700],
        },
    )
    check(status == 201, "创建 30 袋蔷薇领线班次")
    shift_id = shift["id"]

    orders = []
    keepalive = KeepAliveClient(port)
    latencies: list[float] = []
    # 第一轮：单一持久连接流，测量排除建连与跨流排队后的服务端处理延迟。
    for seq in range(1, 31):
        start = time.perf_counter()
        status, order = keepalive.call(
            "POST",
            f"/rose/shifts/{shift_id}/issues",
            {"idempotency_key": f"http-key-{seq:03d}-00112233"},
        )
        latencies.append((time.perf_counter() - start) * 1000)
        check(status == 201 and order["bag_seq"] == seq, f"签发第 {seq} 袋")
        check(sum(c["grams"] for c in order["colors"]) == 36, f"第 {seq} 袋合重 36 克")
        orders.append(order)
    keepalive.close()

    # 第二轮（对照组）：同键每单新建 TCP 连接，反映含建连的端到端开销；
    # 幂等保证这一轮全部回放、不重复扣线。
    fresh_latencies: list[float] = []
    for seq in range(1, 31):
        start = time.perf_counter()
        client.call(
            "POST",
            f"/rose/shifts/{shift_id}/issues",
            {"idempotency_key": f"http-key-{seq:03d}-00112233"},
        )
        fresh_latencies.append((time.perf_counter() - start) * 1000)

    p95 = percentile(latencies, 0.95)
    p50 = percentile(latencies, 0.50)
    fresh_p95 = percentile(fresh_latencies, 0.95)
    print(
        f"持久连接 p50={p50:.2f}ms p95={p95:.2f}ms max={max(latencies):.2f}ms；"
        f"每次新建连接 p95={fresh_p95:.2f}ms"
    )
    check(p95 <= 80.0, f"连续 30 单 p95 ≤ 80ms（持久连接实测 {p95:.2f}ms）")

    # 回信中断后重试：同键重放，不重复扣线。
    before = client.call("GET", f"/rose/shifts/{shift_id}")[1]["stocks"]
    status, replay = client.call(
        "POST",
        f"/rose/shifts/{shift_id}/issues",
        {"idempotency_key": "http-key-015-00112233"},
    )
    after = client.call("GET", f"/rose/shifts/{shift_id}")[1]["stocks"]
    check(status == 201 and replay.get("replayed") is True, "同键重试回放而非新发")
    check(replay["id"] == orders[14]["id"], "回放返回原单")
    check(before == after, "重试不重复扣线")

    # 原单查回各色实扣明细。
    status, fetched = client.call("GET", f"/rose/orders/by-key/http-key-001-00112233")
    check(status == 200 and len(fetched["colors"]) == 3, "按幂等键查回原单三色明细")
    check(
        all({"color", "grams", "drift_grams"} <= set(c) for c in fetched["colors"]),
        "明细含颜色、实扣克数与漂移",
    )

    status, report = client.call("GET", f"/rose/shifts/{shift_id}/reconciliation")
    check(status == 200 and report["all_within_one_gram"], "班内对账各色漂移 ≤1 克")
    check(
        [c["cumulative_actual"] for c in report["colors"]] == [135, 405, 540],
        "30 袋累计实扣 135/405/540，总 1080 克无多扣",
    )

    # 两人并发提交末两袋（独立班次，直接在 HTTP 层并发）。
    _, shift2 = client.call(
        "POST",
        "/rose/shifts",
        {
            "code": "ROSE-SHIFT-CONC",
            "weights": [1, 3, 4],
            "colors": ["rose", "indigo", "ecru"],
            "bag_count": 30,
            "stocks": [200, 500, 700],
        },
    )
    sid2 = shift2["id"]
    for seq in range(1, 29):
        client.call(
            "POST", f"/rose/shifts/{sid2}/issues",
            {"idempotency_key": f"conc-pre-{seq:03d}-abcd"},
        )
    concurrent: list[tuple] = []
    lock = threading.Lock()

    def submit(key: str):
        status_code, data = client.call(
            "POST", f"/rose/shifts/{sid2}/issues", {"idempotency_key": key}
        )
        with lock:
            concurrent.append((status_code, data))

    threads = [
        threading.Thread(target=submit, args=("conc-last-29-zzzz",)),
        threading.Thread(target=submit, args=("conc-last-30-yyyy",)),
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    seqs = sorted(data["bag_seq"] for code, data in concurrent if code == 201)
    check(seqs == [29, 30], "两人并发提交末两袋被安全串行为 29、30")
    _, report2 = client.call("GET", f"/rose/shifts/{sid2}/reconciliation")
    check(report2["bags_issued"] == 30 and report2["all_within_one_gram"], "并发后对账仍达标")

    server.should_exit = True
    thread.join(timeout=5)
    print(f"\n结果：{len(failures)} 项失败" if failures else "\n全部 HTTP 自检通过")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
