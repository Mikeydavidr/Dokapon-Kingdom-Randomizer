"""Install route: needs an unmodified DkkStm.exe (DKK_EXE) and stageBase_EN.DAT (DKK_STAGEBASE)."""
import os
import random
import struct
from pathlib import Path

import pytest

from dokapon_rando import cross_pool, mixed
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


def test_patching_a_patched_exe_is_refused():
    vanilla = Path(EXE).read_bytes()
    b = mixed.build(DAT, vanilla, cross_pool.MixedSettings(), 1)
    with pytest.raises(ValueError):
        mixed.patch_exe(b.exe, cross_pool.build_mixed(cross_pool.MixedSettings(), random.Random(1)).helper())


def test_install_to_backs_up(tmp_path):
    vanilla = Path(EXE).read_bytes()
    out, game = tmp_path / "out", tmp_path / "game"
    mixed.write_mod(mixed.build(DAT, vanilla, cross_pool.MixedSettings(), 2), out)
    (game / "assets/Data_eng/dataSeq_EN").mkdir(parents=True)
    (game / "DkkStm.exe").write_bytes(b"old")
    mixed.install_to(out, game)
    assert (game / "DkkStm.exe.pre-mixed").read_bytes() == b"old" and (game / "DkkStm.exe").stat().st_size > 1000
