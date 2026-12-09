from domain.contracts import TopupIn


def register_topup(conn, body: TopupIn, actor):
    audit = conn.execute(
        "INSERT INTO thread_topups(refill_code,color,added_grams,operator_id) VALUES (%s,%s,%s,%s) RETURNING *",
        (body.refill_code, body.color, body.added_grams, actor),
    ).fetchone()
    bin_row = conn.execute(
        "UPDATE thread_bins SET grams=grams+%s WHERE color=%s RETURNING *", (body.added_grams, body.color),
    ).fetchone()
    return {"refill": audit, "bin": bin_row}


def inventory(conn):
    return conn.execute(
        "SELECT color,grams,backup_floor,greatest(grams-backup_floor,0) AS allocatable_grams "
        "FROM thread_bins ORDER BY color",
    ).fetchall()
