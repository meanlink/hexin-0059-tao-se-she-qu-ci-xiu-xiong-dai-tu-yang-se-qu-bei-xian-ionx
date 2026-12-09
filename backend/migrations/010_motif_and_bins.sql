CREATE TABLE thread_bins (
    color text PRIMARY KEY CHECK (color IN ('rose','indigo','ecru')),
    grams integer NOT NULL CHECK (grams >= 0),
    backup_floor integer NOT NULL CHECK (backup_floor BETWEEN 0 AND 10000)
);
CREATE TABLE pocket_motifs (
    code text PRIMARY KEY,
    label text NOT NULL,
    thread_grams_per_block double precision NOT NULL CHECK (thread_grams_per_block BETWEEN 0.2 AND 5)
);
CREATE TABLE motif_patches (
    motif_code text NOT NULL REFERENCES pocket_motifs,
    patch_no integer NOT NULL CHECK (patch_no BETWEEN 1 AND 12),
    color text NOT NULL REFERENCES thread_bins,
    blocks integer NOT NULL CHECK (blocks BETWEEN 1 AND 50),
    PRIMARY KEY (motif_code,patch_no)
);
CREATE TABLE pick_histories (
    reference text PRIMARY KEY,
    rose integer NOT NULL CHECK (rose BETWEEN 1 AND 100),
    indigo integer NOT NULL CHECK (indigo BETWEEN 1 AND 100),
    ecru integer NOT NULL CHECK (ecru BETWEEN 1 AND 100)
);
