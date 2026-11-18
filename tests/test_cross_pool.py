"""The mixed-pool table builder: no game files needed."""
import random

import pytest

from dokapon_rando import cross_kind as ck
from dokapon_rando import cross_pool as cp
from dokapon_rando.effects_common import ALWAYS
from dokapon_rando.shield_effects import EFFECTS


def test_every_effect_placed_once_and_tables_have_the_right_sizes():
    for seed in range(30):
        r = cp.build_mixed(cp.MixedSettings(), random.Random(seed))
        assert (len(r.shield), len(r.weapon), len(r.accessory)) == (ck.SHIELD_TABLE_SIZE, ck.WEAPON_TABLE_SIZE, ck.ACCESSORY_TABLE_SIZE)
        assert sorted(e for _, _, e in r.placed) == sorted(EFFECTS)
        assert sum(1 for t in (r.shield, r.weapon, r.accessory) for v in t if v) == len(EFFECTS)
        assert len({(k, i) for k, i, _ in r.placed}) == len(EFFECTS)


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
    assert not any(r.shield) and not any(r.weapon) and sum(1 for v in r.accessory if v) == len(EFFECTS)


def test_odds_vanilla_always_and_range():
    r = cp.build_mixed(cp.MixedSettings(), random.Random(5))
    for k, i, e in r.placed:
        assert r.odds[(k, i)] == (EFFECTS[e].vanilla_odds if EFFECTS[e].roll_va else ALWAYS)
    r = cp.build_mixed(cp.MixedSettings(always_proc=True), random.Random(5))
    assert set(r.odds.values()) == {ALWAYS}
    r = cp.build_mixed(cp.MixedSettings(odds_range=(30, 40)), random.Random(5))
    for k, i, e in r.placed:
        assert r.odds[(k, i)] == ALWAYS if not EFFECTS[e].roll_va else 30 <= r.odds[(k, i)] <= 40


def test_copies_and_overflow():
    r = cp.build_mixed(cp.MixedSettings(copies=3), random.Random(2))
    assert len(r.placed) == 3 * len(EFFECTS)
    with pytest.raises(ValueError):
        cp.build_mixed(cp.MixedSettings(copies=100), random.Random(2))
    with pytest.raises(ValueError):
        cp.build_mixed(cp.MixedSettings(effects=(99,)), random.Random(2))


def test_same_seed_same_result():
    a = cp.build_mixed(cp.MixedSettings(), random.Random(9))
    b = cp.build_mixed(cp.MixedSettings(), random.Random(9))
    assert a == b and cp.describe(a)
