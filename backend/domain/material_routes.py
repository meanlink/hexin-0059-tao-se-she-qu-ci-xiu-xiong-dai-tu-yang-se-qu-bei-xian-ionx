from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain import palettes, stock
from domain.contracts import TopupIn

router = APIRouter(tags=["Pocket sketches and floor stock"])


@router.get("/motifs/{code}")
def motif(code: str, _=Depends(allow())):
    with transaction() as conn:
        return palettes.motif(conn, code)


@router.get("/threads")
def bins(_=Depends(allow())):
    with transaction() as conn:
        return stock.inventory(conn)


@router.post("/threads/topups", status_code=201)
def topup(body: TopupIn, user=Depends(allow("admin"))):
    with transaction() as conn:
        return stock.register_topup(conn, body, user["id"])
