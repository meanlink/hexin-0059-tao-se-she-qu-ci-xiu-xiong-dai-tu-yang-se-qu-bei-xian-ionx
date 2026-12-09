"""蔷薇领线的 SQLite 持久化与并发控制。

设计要点
--------
- WAL + ``BEGIN IMMEDIATE``：发袋即取写锁，两人同时提交末两袋时由数据库
  串行化，配合忙等待重试，保证不会超发、不会重复扣线。
- ``rose_orders.idempotency_key`` 全局唯一：回信中断后客户端带同一键重试，
  服务端直接回放首单结果，绝不二次扣线。
- 各色实扣明细独立成行并随原单可查回（``rose_order_colors``）。
- 连接复用：每次 ``open/close`` 一个 SQLite 文件在 WAL 下有可观固定开销，
  这里用线程局部连接复用，消除热路径上的反复开库；连接在同一线程内串行使用，
  事务边界仍由 :func:`immediate` 严格限定，互不嵌套。
"""
from __future__ import annotations

import os
import sqlite3
import threading
import contextlib
from collections.abc import Iterator

DEFAULT_DB_PATH = os.environ.get(
    "ROSE_DB_PATH", os.path.join(os.path.dirname(__file__), "rose_thread.db")
)
BUSY_TIMEOUT_MS = 5_000

SCHEMA = """
CREATE TABLE IF NOT EXISTS rose_shifts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    bag_grams INTEGER NOT NULL CHECK (bag_grams = 36),
    bag_count INTEGER NOT NULL CHECK (bag_count BETWEEN 1 AND 30),
    weight_c1 INTEGER NOT NULL CHECK (weight_c1 >= 0),
    weight_c2 INTEGER NOT NULL CHECK (weight_c2 >= 0),
    weight_c3 INTEGER NOT NULL CHECK (weight_c3 >= 0),
    color1 TEXT NOT NULL,
    color2 TEXT NOT NULL,
    color3 TEXT NOT NULL,
    stock_c1 INTEGER NOT NULL CHECK (stock_c1 >= 0),
    stock_c2 INTEGER NOT NULL CHECK (stock_c2 >= 0),
    stock_c3 INTEGER NOT NULL CHECK (stock_c3 >= 0),
    issued_bags INTEGER NOT NULL DEFAULT 0 CHECK (issued_bags BETWEEN 0 AND 30),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

CREATE TABLE IF NOT EXISTS rose_orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    shift_id INTEGER NOT NULL REFERENCES rose_shifts(id),
    idempotency_key TEXT NOT NULL UNIQUE,
    bag_seq INTEGER NOT NULL,
    total_grams INTEGER NOT NULL CHECK (total_grams = 36),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    UNIQUE (shift_id, bag_seq)
);

CREATE TABLE IF NOT EXISTS rose_order_colors (
    order_id INTEGER NOT NULL REFERENCES rose_orders(id) ON DELETE CASCADE,
    color TEXT NOT NULL,
    grams INTEGER NOT NULL CHECK (grams >= 0),
    expected_grams REAL NOT NULL,
    cumulative_actual INTEGER NOT NULL,
    cumulative_expected REAL NOT NULL,
    drift_grams REAL NOT NULL,
    PRIMARY KEY (order_id, color)
);
"""

_local = threading.local()
_path_lock = threading.Lock()
_active_path: str | None = None


def _configure(conn: sqlite3.Connection) -> sqlite3.Connection:
    conn.row_factory = sqlite3.Row
    conn.execute(f"PRAGMA busy_timeout={BUSY_TIMEOUT_MS}")
    conn.execute("PRAGMA foreign_keys=ON")
    # WAL 模式持久化在数据库文件上，建表时设置一次即可，无需每连接切换。
    conn.execute("PRAGMA synchronous=NORMAL")
    return conn


def connect(db_path: str | None = None) -> sqlite3.Connection:
    """打开一个全新的、调用方负责关闭的连接（测试与脚本使用）。"""
    conn = sqlite3.connect(
        db_path or DEFAULT_DB_PATH,
        timeout=BUSY_TIMEOUT_MS / 1000,
        isolation_level=None,  # 显式管理事务
        check_same_thread=False,
    )
    return _configure(conn)


def init_db(db_path: str | None = None) -> None:
    global _active_path
    path = db_path or DEFAULT_DB_PATH
    conn = connect(path)
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript(SCHEMA)
    finally:
        conn.close()
    with _path_lock:
        _active_path = path


def get_connection(db_path: str | None = None) -> sqlite3.Connection:
    """获取线程局部复用连接（应用热路径使用），不对外关闭。"""
    global _active_path
    path = db_path or _active_path or DEFAULT_DB_PATH
    conn = getattr(_local, "conn", None)
    if conn is None or getattr(_local, "path", None) != path:
        if conn is not None:
            conn.close()
        conn = _configure(sqlite3.connect(
            path,
            timeout=BUSY_TIMEOUT_MS / 1000,
            isolation_level=None,
            check_same_thread=False,
        ))
        _local.conn = conn
        _local.path = path
    return conn


@contextlib.contextmanager
def connection(db_path: str | None = None) -> Iterator[sqlite3.Connection]:
    """请求级连接句柄：复用线程局部连接，退出时仅释放使用权而不真正关库。"""
    yield get_connection(db_path)


@contextlib.contextmanager
def immediate(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """开启立即写事务；遇到锁忙则退避重试，保证并发提交被安全串行化。"""
    import time

    deadline = time.monotonic() + BUSY_TIMEOUT_MS / 1000
    while True:
        try:
            conn.execute("BEGIN IMMEDIATE")
            break
        except sqlite3.OperationalError as exc:
            if "locked" not in str(exc).lower() or time.monotonic() >= deadline:
                raise
            time.sleep(0.005)
    try:
        yield conn
    except Exception:
        conn.rollback()
        raise
    else:
        conn.commit()


def row_to_dict(row: sqlite3.Row | None) -> dict | None:
    return dict(row) if row is not None else None
