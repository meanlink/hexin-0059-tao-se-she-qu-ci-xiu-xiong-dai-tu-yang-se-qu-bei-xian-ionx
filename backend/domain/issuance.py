from core.errors import DomainError
from domain import card_store


def issue(conn, item, bag, actor):
    card = card_store.card(conn, item, lock=True)
    if card["state"] != "estimated" or card["requester"] == actor:
        raise DomainError(409, "A prepared color plan requires a separate issuing account")
    lines = conn.execute(
        "SELECT b.color,b.grams AS before_grams,b.backup_floor,p.grams AS debit "
        "FROM color_portions p JOIN thread_bins b ON b.color=p.color "
        "WHERE p.card_id=%s ORDER BY b.color FOR UPDATE OF b", (item,),
    ).fetchall()
    shortages = [r["color"] for r in lines if r["before_grams"] - r["debit"] < r["backup_floor"]]
    if shortages:
        raise DomainError(409, "Issue would consume the backup thread of: " + ", ".join(shortages))
    conn.execute("INSERT INTO lining_issues(card_id,bag_code,issuer) VALUES (%s,%s,%s)", (item, bag, actor))
    for line in lines:
        after = line["before_grams"] - line["debit"]
        conn.execute("UPDATE thread_bins SET grams=%s WHERE color=%s", (after, line["color"]))
        conn.execute(
            "INSERT INTO issued_colors(card_id,color,debited_grams,before_grams,after_grams,held_backup) "
            "VALUES (%s,%s,%s,%s,%s,%s)",
            (item, line["color"], line["debit"], line["before_grams"], after, line["backup_floor"]),
        )
    conn.execute("UPDATE lining_cards SET state='issued' WHERE id=%s", (item,))
    return card_store.detail(conn, item)
