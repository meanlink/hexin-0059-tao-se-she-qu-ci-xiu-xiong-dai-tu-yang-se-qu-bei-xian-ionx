from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain import card_store, intake, issuance
from domain.contracts import CardIn, IssueIn

router = APIRouter(prefix="/lining-cards", tags=["Pocket thread estimates and bag issues"])


@router.post("", status_code=202)
def create(body: CardIn, user=Depends(allow("operator"))):
    with transaction() as conn:
        return intake.open_card(conn, body, user["id"])


@router.get("/{item}")
def detail(item: int, _=Depends(allow())):
    with transaction() as conn:
        return card_store.detail(conn, item)


@router.post("/{item}/issue")
def issue(item: int, body: IssueIn, user=Depends(allow("admin"))):
    with transaction() as conn:
        return issuance.issue(conn, item, body.bag_code, user["id"])
