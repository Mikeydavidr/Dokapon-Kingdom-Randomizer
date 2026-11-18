"""The table builder for the mixed pool: decides which weapon, shield or accessory carries which shield-dispatcher effect, with what odds.

Output feeds cross_kind.build_helper (the three id -> effect tables) and the data-file writers (the chance byte of each carrier).
Rules:
  * each effect in `effects` (default: the nine shield effects) is dealt to carriers drawn from one pool holding shields, weapons and
    accessories, so a Mirror can end up on a pair of gloves. `copies` sets how many copies of each effect exist (default 1).
  * `keep_shield_effects`: shields that have an effect keep it (the vanilla shield table), and the dealt effects go only to the others.
    Without it every shield loses its own effect (its table entry is 0) and rejoins the pool like any other item.
  * `excluded` items (kind, id) are never carriers. Weapons that already have a weapon effect belong here: the weapon effect and the
    carried shield effect would share the one chance byte.
  * the lookup's priority is shield, then weapon, then accessory and the first non-zero effect wins, so an item can only show its effect
    when the items before it have none. Dealing at most one effect per item keeps that readable; a wearer with two carriers shows the first.
  * odds: the effect's vanilla percent, ALWAYS for effects without a roll, or always_proc, or a random value in `odds_range`.
"""
import random
from dataclasses import dataclass, field

from . import cross_kind as ck
from .effects_common import ALWAYS
from .shield_effects import EFFECTS, SHIELD_COUNT

WEAPON_IDS = range(1, 68)                            # the data file has 67 weapons, ids 1..67
ACCESSORY_IDS = range(1, 34)                         # 33 accessories (the runtime table has 40 slots)
# Accessories whose own effect reads the record's chance byte (Squid Ring, Mirror Necklace, Dodge Necklace, Angel Choker): a carried effect would share it
ACCESSORIES_WITH_OWN_ODDS = frozenset({13, 20, 21, 22})
KINDS = ("shield", "weapon", "accessory")


@dataclass
class MixedSettings:
    effects: tuple[int, ...] = tuple(EFFECTS)
    copies: int = 1
    kinds: tuple[str, ...] = KINDS                    # which kinds may carry
    keep_shield_effects: bool = False
    excluded: frozenset[tuple[str, int]] = frozenset()
    protect_own_odds: bool = True                     # also exclude the accessories above and every weapon that has a weapon effect
    always_proc: bool = False
    odds_range: tuple[int, int] | None = None


@dataclass
class MixedResult:
    shield: bytes
    weapon: bytes
    accessory: bytes
    odds: dict[tuple[str, int], int] = field(default_factory=dict)       # (kind, item id) -> chance byte, only carriers
    placed: list[tuple[str, int, int]] = field(default_factory=list)     # (kind, item id, effect id)

    def helper(self) -> ck.Helper:
        return ck.build_helper(self.shield, self.weapon, self.accessory)

    def chances(self, kind: str) -> dict[int, int]:
        return {i: c for (k, i), c in self.odds.items() if k == kind}


def _pool(s: MixedSettings, taken: set[int]) -> list[tuple[str, int]]:
    ids = {"shield": range(1, SHIELD_COUNT + 1), "weapon": WEAPON_IDS, "accessory": ACCESSORY_IDS}
    out = set(s.excluded)
    if s.protect_own_odds:
        from . import weapon_effects
        out |= {("accessory", i) for i in ACCESSORIES_WITH_OWN_ODDS}
        out |= {("weapon", w) for w, e in weapon_effects.vanilla_assignment().items() if e}
    pool = [(k, i) for k in KINDS if k in s.kinds for i in ids[k] if (k, i) not in out]
    return [(k, i) for k, i in pool if not (k == "shield" and i in taken)]


def odds_for_effect(effect: int, s: MixedSettings, rng: random.Random) -> int:
    eff = EFFECTS[effect]
    if not eff.roll_va:
        return ALWAYS
    if s.always_proc:
        return ALWAYS
    if s.odds_range:
        return rng.randint(*s.odds_range)
    return eff.vanilla_odds


def build_mixed(s: MixedSettings, rng: random.Random) -> MixedResult:
    for e in s.effects:
        if e not in EFFECTS:
            raise ValueError(f"unknown shield effect {e}")
    shield = bytearray(ck.SHIELD_TABLE_SIZE)
    result = MixedResult(bytes(shield), bytes(ck.WEAPON_TABLE_SIZE), bytes(ck.ACCESSORY_TABLE_SIZE))
    taken: set[int] = set()
    if s.keep_shield_effects:
        shield[:] = ck.vanilla_shield_table()
        taken = {i for i in range(len(shield)) if shield[i]}
    pool = _pool(s, taken)
    wanted = [e for e in s.effects for _ in range(s.copies)]
    if len(wanted) > len(pool):
        raise ValueError(f"{len(wanted)} effects for {len(pool)} possible carriers")
    tables = {"shield": shield, "weapon": bytearray(ck.WEAPON_TABLE_SIZE), "accessory": bytearray(ck.ACCESSORY_TABLE_SIZE)}
    for effect, (kind, item) in zip(wanted, rng.sample(pool, len(wanted))):
        tables[kind][item] = effect
        result.odds[(kind, item)] = odds_for_effect(effect, s, rng)
        result.placed.append((kind, item, effect))
    result.shield, result.weapon, result.accessory = bytes(tables["shield"]), bytes(tables["weapon"]), bytes(tables["accessory"])
    return result


def describe(result: MixedResult) -> list[str]:
    return [f"{kind} {item}: {EFFECTS[e].name} ({result.odds[(kind, item)]}%)" for kind, item, e in sorted(result.placed)]


def accessory_spec(game):
    """Accessory records: tail byte 0 is the chance byte (100 = always/passive for the ones with no roll)."""
    from .shuffle import equipment_specs
    return equipment_specs(game)[2]


def write_carrier_chances(game, result: MixedResult) -> None:
    """Write each carrier's chance byte into the data file: shield tail byte 0, weapon tail byte 2, accessory tail byte 0."""
    from .tables import read_table, write_table
    from .shuffle import equipment_specs
    specs = dict(zip(("weapon", "shield", "accessory"), equipment_specs(game)))
    slots = {"weapon": 2, "shield": 0, "accessory": 0}
    for kind, spec in specs.items():
        want = result.chances(kind)
        if not want:
            continue
        table = read_table(game.data, spec)
        if table is None:
            raise ValueError(f"couldn't recognize the {kind} table")
        at = slots[kind]
        for rec in table.records:
            if rec.id in want:
                rec.tail = rec.tail[:at] + bytes([want[rec.id]]) + rec.tail[at + 1:]
        write_table(game.data, table)
