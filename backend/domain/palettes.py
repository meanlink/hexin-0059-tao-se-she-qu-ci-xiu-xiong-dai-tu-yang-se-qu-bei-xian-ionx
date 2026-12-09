from core.errors import DomainError

COLORS = ("rose", "indigo", "ecru")


def motif(conn, code):
    row = conn.execute("SELECT * FROM pocket_motifs WHERE code=%s", (code,)).fetchone()
    if row is None:
        raise DomainError(404, "Pocket motif not registered")
    row["patches"] = conn.execute(
        "SELECT patch_no,color,blocks FROM motif_patches WHERE motif_code=%s ORDER BY patch_no", (code,),
    ).fetchall()
    return row


def sketch(motif_row):
    return [sum(row["blocks"] for row in motif_row["patches"] if row["color"] == color) for color in COLORS]


def archived_picks(conn):
    return conn.execute("SELECT * FROM pick_histories ORDER BY reference").fetchall()
