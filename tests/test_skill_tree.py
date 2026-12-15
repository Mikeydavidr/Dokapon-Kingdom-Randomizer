"""The class skill table in stageBase. Needs an unmodified stageBase_EN.DAT (DKK_STAGEBASE) for the file tests."""
import os
import random
from pathlib import Path

import pytest

from dokapon_rando import skill_tree as st

DAT = os.environ.get("DKK_STAGEBASE")
needs_dat = pytest.mark.skipif(not (DAT and Path(DAT).exists()), reason="set DKK_STAGEBASE")


def vanilla():
    return [st.ClassSkills(c, 2 + c, 20 + c) for c in range(12)]


def test_shuffle_keeps_the_skills_and_the_fixed_class():
    for seed in range(20):
        new = st.randomize(vanilla(), random.Random(seed), "shuffle")
        moving = lambda tree: sorted(s for c in tree if c.cls not in st.FIXED for s in (c.a, c.b))
        assert moving(new) == moving(vanilla())
        assert [c for c in new if c.cls in st.FIXED] == [c for c in vanilla() if c.cls in st.FIXED]


def test_random_draws_two_different_player_skills_per_class():
    for seed in range(20):
        for c in st.randomize(vanilla(), random.Random(seed), "random"):
            if c.cls not in st.FIXED:
                assert c.a != c.b and c.a in st.VANILLA_POOL and c.b in st.VANILLA_POOL


def test_unknown_mode_refused():
    with pytest.raises(ValueError):
        st.randomize(vanilla(), random.Random(0), "nope")


@needs_dat
def test_vanilla_table_reads_as_found_in_play():
    data = Path(DAT).read_bytes()
    tree = st.read(data)
    assert st.find_table(data) == 0x18388 and len(tree) == 12
    assert (tree[0].a, tree[0].b) == (2, 3) and (tree[2].a, tree[2].b) == (19, 21)       # Warrior: Muscle, Overload; Thief: Steal, Escape
    assert st.class_names(data)[:3] == ["Warrior", "Magician", "Thief"]
    assert st.skill_names(data)[19] == "Steal"


@needs_dat
def test_write_changes_both_genders_and_nothing_else():
    data = bytearray(Path(DAT).read_bytes())
    orig = bytes(data)
    tree = st.randomize(st.read(data), random.Random(3), "shuffle")
    st.write(data, tree)
    assert st.read(data) == tree
    at = st.find_table(data)
    changed = [i for i in range(len(data)) if data[i] != orig[i]]
    assert changed and all(at <= i < at + st.COUNT * st.RECORD and (i - at) % st.RECORD in (st.SKILL_A, st.SKILL_B) for i in changed)
