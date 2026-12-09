CREATE TABLE lining_issues (
    card_id bigint PRIMARY KEY REFERENCES lining_cards,
    bag_code text NOT NULL UNIQUE,
    issuer bigint NOT NULL REFERENCES users,
    issued_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE issued_colors (
    card_id bigint NOT NULL REFERENCES lining_issues,
    color text NOT NULL,
    debited_grams integer NOT NULL CHECK (debited_grams > 0),
    before_grams integer NOT NULL CHECK (before_grams > 0),
    after_grams integer NOT NULL CHECK (after_grams >= 0),
    held_backup integer NOT NULL CHECK (held_backup >= 0 AND after_grams >= held_backup),
    PRIMARY KEY (card_id,color),
    FOREIGN KEY (card_id,color) REFERENCES color_portions,
    CHECK (before_grams = after_grams + debited_grams)
);
