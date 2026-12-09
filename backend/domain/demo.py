from random import Random

PATCHES = (
    ("POCKET-BLOOM", 1, "rose", 18), ("POCKET-BLOOM", 2, "ecru", 4), ("POCKET-BLOOM", 3, "indigo", 2),
    ("POCKET-WAVE", 1, "rose", 2), ("POCKET-WAVE", 2, "ecru", 5), ("POCKET-WAVE", 3, "indigo", 17),
)


def history():
    rng = Random(202659)
    for index in range(96):
        primary, secondary, base = rng.randint(16, 32), rng.randint(1, 8), rng.randint(3, 10)
        rose, indigo = (primary, secondary) if index % 2 == 0 else (secondary, primary)
        yield f"PICK-{index:03}", rose, indigo, base
