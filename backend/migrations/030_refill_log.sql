CREATE TABLE thread_topups (
    refill_code text PRIMARY KEY,
    color text NOT NULL REFERENCES thread_bins,
    added_grams integer NOT NULL CHECK (added_grams BETWEEN 1 AND 2000),
    operator_id bigint NOT NULL REFERENCES users,
    created_at timestamptz NOT NULL DEFAULT now()
);
