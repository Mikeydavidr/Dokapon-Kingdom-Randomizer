"""Install route: needs an unmodified DkkStm.exe (DKK_EXE) and stageBase_EN.DAT (DKK_STAGEBASE)."""
import os
import random
import struct
from pathlib import Path

import pytest

from dokapon_rando import cross_pool, mixed, patcher
from dokapon_rando.exe import foff
from dokapon_rando.shield_effects import ID_SITE_A

EXE, DAT = os.environ.get("DKK_EXE"), os.environ.get("DKK_STAGEBASE")
pytestmark = pytest.mark.skipif(not (EXE and DAT and Path(EXE).exists() and Path(DAT).exists()), reason="set DKK_EXE and DKK_STAGEBASE")


def test_build_hooks_site_a_and_appends_the_section(tmp_path):
    vanilla = Path(EXE).read_bytes()
    b = mixed.build(DAT, vanilla, cross_pool.MixedSettings(), 7)
    pe = struct.unpack_from("<I", b.exe, 0x3C)[0]
    assert struct.unpack_from("<H", b.exe, pe + 6)[0] == struct.unpack_from("<H", vanilla, pe + 6)[0] + 1
    o = foff(ID_SITE_A)
    assert b.exe[o] == 0xE8 and len(b.exe) > len(vanilla)
    assert len(b.log) == 9
    mixed.write_mod(b, tmp_path)
    assert (tmp_path / "DkkStm.exe").stat().st_size == len(b.exe) and (tmp_path / "spoiler.txt").read_text().count("\n") == 9


def test_dokapon_second_half_is_hooked():
    from dokapon_rando.shield_effects import ID_SITE_B
    vanilla = Path(EXE).read_bytes()
    b = mixed.build(DAT, vanilla, cross_pool.MixedSettings(), 7)
    o = foff(ID_SITE_B)
    assert vanilla[o:o + 7] == bytes.fromhex("80B848010000 27") and b.exe[o] == 0xE8 and b.exe[o + 5:o + 7] == bytes.fromhex("6690")


def test_start_offense_changes_the_two_default_magic_bytes():
    from dokapon_rando import start_abilities as sa
    vanilla = Path(EXE).read_bytes()
    b = mixed.build(DAT, vanilla, cross_pool.MixedSettings(start_offense=sa.RUST), 7)
    plain = mixed.build(DAT, vanilla, cross_pool.MixedSettings(), 7)
    for va in sa.OFFENSE_SITES:
        o = foff(va) + 6
        assert vanilla[o] == sa.PICKPOCKET and plain.exe[o] == sa.PICKPOCKET and b.exe[o] == sa.RUST
    for va, offense, defense in sa.LEVEL_SITES.values():
        o = foff(va)
        assert vanilla[o:o + 7] == sa.LEVEL_PREFIX and vanilla[o + 7:o + 9] == bytes([offense, defense])
        assert b.exe[o + 7:o + 9] == bytes([sa.RUST, defense])               # only the offense byte of the word changes


def test_patching_a_patched_exe_is_refused():
    vanilla = Path(EXE).read_bytes()
    b = mixed.build(DAT, vanilla, cross_pool.MixedSettings(), 1)
    with pytest.raises(ValueError):
        mixed.patch_exe(b.exe, cross_pool.build_mixed(cross_pool.MixedSettings(), random.Random(1)).helper())


def test_install_to_backs_up(tmp_path):
    vanilla = Path(EXE).read_bytes()
    out, game = tmp_path / "out", tmp_path / "game"
    b = mixed.build(DAT, vanilla, cross_pool.MixedSettings(skill_tree="shuffle"), 2)
    mixed.write_mod(b, out)
    (game / "assets").mkdir(parents=True)
    (game / "DkkStm.exe").write_bytes(b"old")
    archive = b"CPK " + bytes(4092) + b.vanilla_dat + b"tail"                   # the game's archive holds the data file raw
    (game / "assets/Data_eng.cpk").write_bytes(archive)
    mixed.install_to(b, out, game)
    assert (game / "DkkStm.exe.dkrando-orig").read_bytes() == b"old" and (game / "DkkStm.exe").stat().st_size > 1000
    patched = (game / "assets/Data_eng.cpk").read_bytes()
    assert (game / "assets/Data_eng.cpk.dkrando-orig").read_bytes() == archive and len(patched) == len(archive)
    assert patched[4096:4096 + len(b.vanilla_dat)] == bytes(b.game.data) != b.vanilla_dat
    mixed.install_to(b, out, game)                                                # again: replaces our own write, the original stays
    assert (game / "assets/Data_eng.cpk.dkrando-orig").read_bytes() == archive
    patcher.restore(game)
    assert (game / "assets/Data_eng.cpk").read_bytes() == archive and (game / "DkkStm.exe").read_bytes() == b"old"


def test_attack_hook_is_patched_and_vanilla_weapon_odds_are_in_the_data_file():
    from dokapon_rando import weapon_effects as we
    from dokapon_rando.shuffle import equipment_specs
    from dokapon_rando.tables import read_table
    vanilla = Path(EXE).read_bytes()
    b = mixed.build(DAT, vanilla, cross_pool.MixedSettings(attack_effects=(9,), kinds=("accessory",)), 4)
    assert b.exe[foff(mixed.ATTACK_HEAD)] == 0xE8
    assert bytes(b.exe[foff(mixed.ATTACK_TABLE):foff(mixed.ATTACK_TABLE) + 9]) == mixed.NOP9
    weapons = {r.id: r for r in read_table(b.game.data, equipment_specs(b.game)[0]).records}
    for wid, case in we.vanilla_assignment().items():
        if case != we.NO_EFFECT and we.EFFECTS[case].roll_va:
            assert weapons[wid].tail[2] == we.EFFECTS[case].vanilla_odds
    assert any("Instant kill" in line for line in b.log)


def test_command_line_mixed_and_restore(tmp_path):
    from dokapon_rando.__main__ import main
    game = tmp_path / "game"
    (game / "assets").mkdir(parents=True)
    (game / "DkkStm.exe").write_bytes(b"old exe")
    (game / "assets/Data_eng.cpk").write_bytes(b"CPK " + bytes(4092) + Path(DAT).read_bytes())
    main(["mixed", "--dat", DAT, "--exe", EXE, "--out", str(tmp_path / "out"), "--seed", "3", "--attack-effects", "all", "--install-to", str(game)])
    assert (game / "DkkStm.exe").stat().st_size > 1000
    main(["restore", "--game", str(game)])
    assert (game / "DkkStm.exe").read_bytes() == b"old exe"
