"""蔷薇领线 FastAPI 应用（独立于 Postgres/Redis，可单独启动）。

启动::

    cd backend
    python -m uvicorn rose.app:app --host 127.0.0.1 --port 19489
"""
from __future__ import annotations

import os
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse

from rose import alloc, service, storage
from rose.contracts import IssueIn, ShiftIn
from rose.errors import RoseError


def _warm_up() -> None:
    """启动即进入热态：建立线程局部连接并跑通选袋整数热路径。

    实测首批请求会因开库与解释器冷抖动出现长尾；预热把这部分成本移到启动期，
    保证连续签发的 p95 延迟稳定在阈值内。
    """
    conn = storage.get_connection(os.environ.get("ROSE_DB_PATH"))
    conn.execute("SELECT 1").fetchone()
    shares = alloc.normalize_weights([1, 3, 4])
    cumulative = [0, 0, 0]
    for index in range(30):
        bag = alloc.choose_bag(shares, cumulative, index)
        cumulative = [cumulative[i] + bag[i] for i in range(3)]


@asynccontextmanager
async def lifespan(_app: FastAPI):
    storage.init_db(os.environ.get("ROSE_DB_PATH"))
    _warm_up()
    yield


app = FastAPI(
    title="蔷薇领线连发 · 三色整克逐袋对账",
    version="1.0.0",
    docs_url=None,
    redoc_url=None,
    lifespan=lifespan,
)


@app.exception_handler(RoseError)
async def rose_error(_request: Request, exc: RoseError):
    return JSONResponse(status_code=exc.status, content={"detail": exc.detail})


def conn():
    # 复用线程局部连接，避免每请求反复打开 WAL 文件带来的固定延迟。
    with storage.connection(os.environ.get("ROSE_DB_PATH")) as connection:
        yield connection


@app.get("/rose/health")
def health():
    return {"status": "ok", "module": "rose-thread", "storage": "sqlite-wal"}


@app.post("/rose/shifts", status_code=201)
def create_shift(body: ShiftIn, db=Depends(conn)):
    return service.open_shift(
        db,
        code=body.code,
        weights=body.weights,
        colors=body.colors,
        bag_count=body.bag_count,
        stocks=body.stocks,
    )


@app.get("/rose/shifts/{shift_id}")
def shift_detail(shift_id: int, db=Depends(conn)):
    return service.get_shift(db, shift_id)


@app.get("/rose/shifts/{shift_id}/reconciliation")
def reconciliation(shift_id: int, db=Depends(conn)):
    return service.shift_reconciliation(db, shift_id)


@app.post("/rose/shifts/{shift_id}/issues", status_code=201)
def issue_bag(shift_id: int, body: IssueIn, db=Depends(conn)):
    return service.issue_bag(db, shift_id=shift_id, idempotency_key=body.idempotency_key)


@app.get("/rose/orders/{order_id}")
def order_detail(order_id: int, db=Depends(conn)):
    return service.order_detail(db, order_id)


@app.get("/rose/orders/by-key/{idempotency_key}")
def order_by_key(idempotency_key: str, db=Depends(conn)):
    return service.get_order_by_key(db, idempotency_key)
