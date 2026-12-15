"""Which Battle Skills each class gives (the "skill tree"): found in stageBase, changed there, no exe patch.

What the game does (found 2026-12-15, see docs/randomizer-design.md "Skill tree"): a player starts with Charge. Every win adds one to the current job's
win counter (player + 0x7C + 6 * class, byte +5; the job level is byte +4, 0..5); when the counter reaches the class's "wins per level" the job level goes
up (code at 0x1401957E5..0x14019583A). The code that follows picks the new Battle Skill from the player's class struct: **job level 1 gives skill A and
job level 3 gives skill B** (the other levels give none), and the player is asked whether to swap.

The class struct is built from a table in stageBase of 24 records of 12 bytes (12 classes x 2 genders, the two genders identical):
    3C 00 00 00 | class | gender | class+1 | skill A | skill B | field value | 0x64 | 00
Warrior is `3C 00 00 00 00 00 01 02 03 19 64 00` (Muscle at level 1, Overload at level 3). The "field value" (0x19..0x1E) is the third dword the game reads
at class struct +0x700; its use is not known and is left alone. Rewriting the two skill ids is all a skill-tree randomizer has to do. Checked live: the
class structs in memory (24 x 0x7B8 bytes at [exe global RVA 0x8A8408] + 0x6070) hold the same ids at +0x6F8 and +0x6FC.
Skill ids index the skill table (Charge 1 ... Strikeout 46). The pool the vanilla classes draw from (22 skills, ids 2..36) is the safe one; monster skills
(37..46) can be written into a player but their battle behaviour is partly untested (Waterfall: no animation, the 1/6 HP drop works).
"""
import random
import re
from dataclasses import dataclass

RECORD = 12
COUNT = 24                                    # 12 classes x 2 genders
MARKER = b"\x3C\x00\x00\x00"
SKILL_A, SKILL_B = 7, 8                       # byte offsets inside a record
FIRST = bytes.fromhex("3C 00 00 00 00 00 01")                                # class 0, gender 0, class+1 = 1
CLASS_NAMES_AT = 0xCD60                      # 24-byte class rows, the name in the first 12 bytes (each class twice)
SKILLS_AT = 0x159F4                          # the skill table: 7A 00 00 00 | id | chance | cost | category | name (padded to 4)
VANILLA_POOL = range(2, 37)                  # the skills players can hold (Charge 1 is the start skill)
FIXED = frozenset({11})                      # class 11 ("Afro", Delete at both levels) is not a class a player picks; it is left as it is


@dataclass(frozen=True)
class ClassSkills:
    cls: int
    a: int                                    # given at job level 1
    b: int                                    # given at job level 3


def find_table(data: bytes | bytearray) -> int:
    """File offset of the first record. Raises if the table is not there exactly once, in full."""
    hits = [m.start() for m in re.finditer(re.escape(FIRST), bytes(data))]
    good = [h for h in hits if all(data[h + i * RECORD:h + i * RECORD + 4] == MARKER and data[h + i * RECORD + 4] == i // 2
                                   and data[h + i * RECORD + 5] == i % 2 for i in range(COUNT))]
    if len(good) != 1:
        raise ValueError(f"the class skill table was not found exactly once ({len(good)} matches); not a known build?")
    return good[0]


def read(data: bytes | bytearray) -> list[ClassSkills]:
    at = find_table(data)
    out = []
    for c in range(COUNT // 2):
        r = at + c * 2 * RECORD
        out.append(ClassSkills(c, data[r + SKILL_A], data[r + SKILL_B]))
        twin = at + (c * 2 + 1) * RECORD
        if (data[twin + SKILL_A], data[twin + SKILL_B]) != (data[r + SKILL_A], data[r + SKILL_B]):
            raise ValueError(f"class {c}: the two genders differ; this tool assumes they match")
    return out


def write(data: bytearray, skills: list[ClassSkills]) -> None:
    """Put `skills` (one per class, class order) into both gender records."""
    at = find_table(data)
    if [s.cls for s in skills] != list(range(COUNT // 2)):
        raise ValueError("one entry per class, in class order")
    for s in skills:
        for g in (0, 1):
            r = at + (s.cls * 2 + g) * RECORD
            data[r + SKILL_A], data[r + SKILL_B] = s.a, s.b


def class_names(data: bytes | bytearray) -> list[str]:
    """The class names from the class stat rows (a name padded with zeros to a multiple of 4, then 16 bytes; every class twice, one row per gender)."""
    names, o = [], CLASS_NAMES_AT
    for _ in range(COUNT):
        end = bytes(data).index(b"\0", o)
        names.append(bytes(data[o:end]).decode("ascii", "replace"))
        o += (end - o + 4) // 4 * 4 + 16
    return names[::2]


def skill_names(data: bytes | bytearray) -> dict[int, str]:
    """id -> name from the skill table."""
    names, o = {}, SKILLS_AT
    while data[o:o + 4] == b"\x7A\x00\x00\x00":
        end = bytes(data).index(b"\0", o + 8)
        names[data[o + 4]] = bytes(data[o + 8:end]).decode("ascii", "replace")
        o += 8 + ((end - (o + 8) + 4) // 4) * 4
    return names


def randomize(vanilla: list[ClassSkills], rng: random.Random, mode: str = "shuffle", pool: list[int] | None = None) -> list[ClassSkills]:
    """mode 'shuffle': deal the vanilla skills among the 22 slots again (no skill is lost or doubled);
    'random': every slot draws from `pool` (default the player skills 2..36), the two skills of a class differ."""
    moving = [c for c in vanilla if c.cls not in FIXED]
    if mode == "shuffle":
        flat = [s for c in moving for s in (c.a, c.b)]
        rng.shuffle(flat)
        new = iter(ClassSkills(c.cls, flat[2 * i], flat[2 * i + 1]) for i, c in enumerate(moving))
    elif mode == "random":
        pool = list(pool or VANILLA_POOL)
        new = iter(ClassSkills(c.cls, *rng.sample(pool, 2)) for c in moving)
    else:
        raise ValueError(f"unknown mode {mode!r}")
    return [c if c.cls in FIXED else next(new) for c in vanilla]


def describe(data: bytes | bytearray, skills: list[ClassSkills]) -> list[str]:
    cn, sn = class_names(data), skill_names(data)
    return [f"{cn[s.cls]}: level 1 {sn.get(s.a, s.a)}, level 3 {sn.get(s.b, s.b)}" for s in skills]
