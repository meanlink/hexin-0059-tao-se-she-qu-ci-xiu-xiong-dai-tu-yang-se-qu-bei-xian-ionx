from core.errors import DomainError
from domain.estimates import estimate


def run(conn, kind, payload):
    if kind == "fit_pocket_colors":
        return estimate(conn, payload["card_id"])
    raise DomainError(400, "Unknown worker calculation")
