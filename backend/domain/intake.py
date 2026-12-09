from core.jobs import enqueue
from domain import palettes
from domain.contracts import CardIn


def open_card(conn, body: CardIn, actor):
    palettes.motif(conn, body.motif_code)
    row = conn.execute(
        "INSERT INTO lining_cards(code,motif_code,pockets,requester) VALUES (%s,%s,%s,%s) RETURNING id",
        (body.code, body.motif_code, body.pockets, actor),
    ).fetchone()
    job = enqueue(conn, "fit_pocket_colors", {"card_id": row["id"]})
    conn.execute("UPDATE lining_cards SET job_id=%s WHERE id=%s", (job["id"], row["id"]))
    return {"card_id": row["id"], "job_id": job["id"]}
