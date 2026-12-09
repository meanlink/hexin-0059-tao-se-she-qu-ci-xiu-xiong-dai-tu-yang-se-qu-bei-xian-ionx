from hashlib import sha256
import json
from math import ceil

import numpy as np

from domain import card_store, mixture, palettes


def estimate(conn, item):
    row = card_store.card(conn, item, lock=True)
    if row["state"] != "queued":
        return {"state": row["state"], "processed": False}
    history = palettes.archived_picks(conn)
    motif = palettes.motif(conn, row["motif_code"])
    if len(history) < 24 or not motif["patches"]:
        conn.execute("UPDATE lining_cards SET state='unsupported' WHERE id=%s", (item,))
        return {"state": "unsupported", "reason": "insufficient_pairing_samples"}
    inputs = np.asarray([[line[color] for color in palettes.COLORS] for line in history], dtype=float)
    centers, weights = mixture.fit(inputs)
    counts = np.asarray(palettes.sketch(motif))
    probabilities, shares = mixture.project(counts, centers, weights)
    total_grams = counts.sum() * motif["thread_grams_per_block"] * row["pockets"]
    amounts = {color: ceil(total_grams * share) for color, share in zip(palettes.COLORS, shares, strict=True)}
    digest = sha256(json.dumps(history, sort_keys=True).encode()).hexdigest()
    best = int(np.argmax(probabilities))
    family = ("rose-led", "indigo-led")[best]
    with conn.cursor() as cursor:
        cursor.executemany(
            "INSERT INTO color_portions(card_id,color,fraction,grams) VALUES (%s,%s,%s,%s)",
            [(item, color, float(share), amounts[color]) for color, share in zip(palettes.COLORS, shares, strict=True)],
        )
    conn.execute(
        "UPDATE lining_cards SET state='estimated',family=%s,family_probability=%s,model_digest=%s WHERE id=%s",
        (family, float(probabilities[best]), digest, item),
    )
    return {"state": "estimated", "method": "Dirichlet-multinomial mixture EM", "family": family,
            "posterior": probabilities.tolist(), "model_digest": digest, "counts": counts.tolist(),
            "color_grams": amounts, "observations": len(history)}
