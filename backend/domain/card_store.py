from core.errors import DomainError


def card(conn, item, *, lock=False):
    query = "SELECT * FROM lining_cards WHERE id=%s"
    if lock:
        query += " FOR UPDATE"
    row = conn.execute(query, (item,)).fetchone()
    if row is None:
        raise DomainError(404, "Thread allocation card not found")
    return row


def detail(conn, item):
    row = card(conn, item)
    row["portions"] = conn.execute(
        "SELECT color,fraction,grams FROM color_portions WHERE card_id=%s ORDER BY color", (item,),
    ).fetchall()
    row["issue"] = conn.execute("SELECT * FROM lining_issues WHERE card_id=%s", (item,)).fetchone()
    row["debited"] = conn.execute("SELECT * FROM issued_colors WHERE card_id=%s ORDER BY color", (item,)).fetchall()
    return row
