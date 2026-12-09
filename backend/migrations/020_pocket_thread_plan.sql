CREATE TABLE lining_cards (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code text NOT NULL UNIQUE,
    motif_code text NOT NULL REFERENCES pocket_motifs,
    pockets integer NOT NULL CHECK (pockets BETWEEN 1 AND 30),
    requester bigint NOT NULL REFERENCES users,
    job_id bigint UNIQUE REFERENCES jobs,
    state text NOT NULL DEFAULT 'queued' CHECK (state IN ('queued','estimated','unsupported','issued')),
    family text CHECK (family IN ('rose-led','indigo-led')),
    family_probability double precision CHECK (family_probability BETWEEN 0 AND 1),
    model_digest text
);
CREATE TABLE color_portions (
    card_id bigint NOT NULL REFERENCES lining_cards,
    color text NOT NULL REFERENCES thread_bins,
    fraction double precision NOT NULL CHECK (fraction BETWEEN 0 AND 1),
    grams integer NOT NULL CHECK (grams > 0),
    PRIMARY KEY (card_id,color)
);
