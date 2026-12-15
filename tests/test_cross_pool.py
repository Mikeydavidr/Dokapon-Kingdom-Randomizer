"""The mixed-pool table builder: no game files needed."""
import random

import pytest

from dokapon_rando import cross_kind as ck
from dokapon_rando import cross_pool as cp
from dokapon_rando.effects_common import ALWAYS
from dokapon_rando.shield_effects import EFFECTS

DEFAULT = [e for e in EFFECTS if e not in cp.CARRY_UNSUPPORTED]      # the default pool (every effect not listed as unsupported)


def test_every_effect_placed_once_and_tables_have_the_right_sizes():
    for seed in range(30):
        r = cp.build_mixed(cp.MixedSettings(), random.Random(seed))
        assert (len(r.shield), len(r.weapon), len(r.accessory)) == (ck.SHIELD_TABLE_SIZE, ck.WEAPON_TABLE_SIZE, ck.ACCESSORY_TABLE_SIZE)
        assert sorted(e for _, _, e in r.placed) == sorted(DEFAULT)
        assert sum(1 for t in (r.shield, r.weapon, r.accessory) for v in t if v) == len(DEFAULT)
        assert len({(k, i) for k, i, _ in r.placed}) == len(DEFAULT)


def test_helper_builds_from_the_result():
    assert cp.build_mixed(cp.MixedSettings(), random.Random(1)).helper().blob


def test_keep_shield_effects_leaves_vanilla_shields_alone_and_deals_elsewhere():
    van = ck.vanilla_shield_table()
    for seed in range(30):
        r = cp.build_mixed(cp.MixedSettings(keep_shield_effects=True), random.Random(seed))
        for i, v in enumerate(van):
            if v:
                assert r.shield[i] == v
        assert all(not (k == "shield" and van[i]) for k, i, _ in r.placed)


def test_excluded_items_never_carry():
    ex = frozenset(("weapon", i) for i in cp.WEAPON_IDS)
    for seed in range(20):
        r = cp.build_mixed(cp.MixedSettings(excluded=ex), random.Random(seed))
        assert not any(r.weapon)


def test_only_chosen_kinds_carry():
    r = cp.build_mixed(cp.MixedSettings(kinds=("accessory",)), random.Random(3))
    assert not any(r.shield) and not any(r.weapon) and sum(1 for v in r.accessory if v) == len(DEFAULT)


def test_odds_vanilla_always_and_range():
    r = cp.build_mixed(cp.MixedSettings(), random.Random(5))
    for k, i, e in r.placed:
        assert r.odds[(k, i)] == (EFFECTS[e].vanilla_odds if EFFECTS[e].roll_va else ALWAYS)
    r = cp.build_mixed(cp.MixedSettings(always_proc=True), random.Random(5))
    assert {r.odds[(k, i)] for k, i, _ in r.placed} == {ALWAYS}
    r = cp.build_mixed(cp.MixedSettings(odds_range=(30, 40)), random.Random(5))
    for k, i, e in r.placed:
        assert r.odds[(k, i)] == ALWAYS if not EFFECTS[e].roll_va else 30 <= r.odds[(k, i)] <= 40


def test_copies_and_overflow():
    r = cp.build_mixed(cp.MixedSettings(copies=3), random.Random(2))
    assert len(r.placed) == 3 * len(DEFAULT)
    with pytest.raises(ValueError):
        cp.build_mixed(cp.MixedSettings(copies=100), random.Random(2))
    with pytest.raises(ValueError):
        cp.build_mixed(cp.MixedSettings(effects=(99,)), random.Random(2))


def test_same_seed_same_result():
    a = cp.build_mixed(cp.MixedSettings(), random.Random(9))
    b = cp.build_mixed(cp.MixedSettings(), random.Random(9))
    assert a == b and cp.describe(a)


def test_protected_items_are_never_carriers():
    from dokapon_rando import weapon_effects
    own = {w for w, e in weapon_effects.vanilla_assignment().items() if e != weapon_effects.NO_EFFECT}
    for seed in range(30):
        r = cp.build_mixed(cp.MixedSettings(), random.Random(seed))
        for k, i, _ in r.placed:
            assert not (k == "weapon" and i in own)
            assert not (k == "accessory" and (i in cp.ACCESSORIES_WITH_OWN_ODDS or i > 33))
            assert not (k == "weapon" and i > 67)


def test_carrier_chances_written_to_the_data_file():
    import os
    from pathlib import Path
    from dokapon_rando.gamefile import GameFile
    from dokapon_rando.shuffle import equipment_specs
    from dokapon_rando.tables import read_table
    dat = os.environ.get("DKK_STAGEBASE")
    if not dat or not Path(dat).exists():
        pytest.skip("set DKK_STAGEBASE")
    g = GameFile(dat)
    r = cp.build_mixed(cp.MixedSettings(odds_range=(30, 40)), random.Random(4))
    cp.write_carrier_chances(g, r)
    slots = {"weapon": 2, "shield": 0, "accessory": 0}
    for spec, kind in zip(equipment_specs(g), ("weapon", "shield", "accessory")):
        for rec in read_table(g.data, spec).records:
            if (kind, rec.id) in r.odds:
                assert rec.tail[slots[kind]] == r.odds[(kind, rec.id)]


def test_attack_effects_dealt_from_the_same_pool():
    from dokapon_rando import weapon_effects as we
    for seed in range(20):
        r = cp.build_mixed(cp.MixedSettings(attack_effects=tuple(range(22))), random.Random(seed))
        assert sorted(c for _, _, c in r.attack_placed) == list(range(22))
        carriers = [(k, i) for k, i, _ in r.placed] + [(k, i) for k, i, _ in r.attack_placed]
        assert len(carriers) == len(set(carriers)) == len(DEFAULT) + 22                      # one effect per item
        assert not any(k == "weapon" and r.attack_weapon[i] == 0 for k, i, _ in r.attack_placed)   # sanity
        vanilla = {w for w, c in we.vanilla_assignment().items() if c != we.NO_EFFECT}
        assert all(not (k == "weapon" and i in vanilla) for k, i, _ in r.attack_placed + r.placed)
        for w in vanilla:                                  # kept weapons hold their vanilla odds
            assert ("weapon", w) in r.odds
        assert r.attack_helper().blob


def test_dropping_weapon_effects_clears_the_attack_table():
    r = cp.build_mixed(cp.MixedSettings(keep_weapon_effects=False), random.Random(1))
    assert not any(r.attack_weapon) and not any(r.odds.get(("weapon", w)) for w in (13, 18))
