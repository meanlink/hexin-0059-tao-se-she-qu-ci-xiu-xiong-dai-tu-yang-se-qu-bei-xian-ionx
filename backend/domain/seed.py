from domain.demo import PATCHES, history


def seed(conn):
    with conn.cursor() as cursor:
        cursor.executemany(
            "INSERT INTO thread_bins(color,grams,backup_floor) VALUES (%s,%s,%s) ON CONFLICT (color) DO NOTHING",
            [("rose", 38, 25), ("indigo", 215, 35), ("ecru", 190, 20)],
        )
        cursor.executemany(
            "INSERT INTO pocket_motifs(code,label,thread_grams_per_block) VALUES (%s,%s,%s) ON CONFLICT (code) DO NOTHING",
            [("POCKET-BLOOM", "蔷薇胸袋", 1.5), ("POCKET-WAVE", "蓝波胸袋", 1.4)],
        )
        cursor.executemany(
            "INSERT INTO motif_patches(motif_code,patch_no,color,blocks) VALUES (%s,%s,%s,%s) "
            "ON CONFLICT (motif_code,patch_no) DO NOTHING", PATCHES,
        )
        cursor.executemany(
            "INSERT INTO pick_histories(reference,rose,indigo,ecru) VALUES (%s,%s,%s,%s) "
            "ON CONFLICT (reference) DO NOTHING", history(),
        )
