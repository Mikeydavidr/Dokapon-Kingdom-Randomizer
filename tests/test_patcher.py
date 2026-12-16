"""The shared patch installer. The patch tests need an unmodified DkkStm.exe (DKK_EXE); the install tests need no game files."""
import os
import struct
from pathlib import Path

import pytest

from dokapon_rando import patcher
from dokapon_rando.exe import foff
from dokapon_rando.patcher import PatchSet, nop

EXE = os.environ.get("DKK_EXE")
needs_exe = pytest.mark.skipif(not EXE or not Path(EXE).exists(), reason="set DKK_EXE to an unmodified DkkStm.exe")


def test_nop_lengths():
    for n in range(1, 25):
        assert len(nop(n)) == n
    assert nop(1) == b"\x90" and nop(2) == b"\x66\x90"


def test_call_and_replace_validate_their_arguments():
    ps = PatchSet()
    with pytest.raises(ValueError):
        ps.replace(0x140001000, b"\x90\x90", b"\x90")
    with pytest.raises(ValueError):
        ps.call(0x140001000, b"\x90" * 4, 0)


@needs_exe
def test_apply_checks_the_old_bytes_overlaps_and_the_call_displacement():
    vanilla = Path(EXE).read_bytes()
    va = 0x140178CA1
    old = vanilla[foff(va):foff(va) + 9]
    ps = PatchSet("t")
    at = ps.place(b"\xC3")
    ps.call(va, old, at)
    out = ps.apply(vanilla)
    rel = struct.unpack_from("<i", out, foff(va) + 1)[0]
    pe = struct.unpack_from("<I", vanilla, 0x3C)[0]
    nsec = struct.unpack_from("<H", vanilla, pe + 6)[0]
    assert out[foff(va)] == 0xE8 and len(out) > len(vanilla) and struct.unpack_from("<H", out, pe + 6)[0] == nsec + 1
    target = va + 5 + rel
    assert target >= 0x140000000 + 0xB85000
    bad = PatchSet("bad")
    bad.replace(va, b"\x00" * 9, b"\x90" * 9)
    with pytest.raises(ValueError):
        bad.apply(vanilla)
    twice = PatchSet("overlap")
    twice.replace(va, old, old)
    twice.replace(va + 4, old[4:], old[4:])
    with pytest.raises(ValueError):
        twice.apply(vanilla)


def test_install_keeps_and_restores_originals(tmp_path):
    game, built = tmp_path / "game", tmp_path / "built"
    (game / "sub").mkdir(parents=True)
    built.mkdir()
    (game / "a.exe").write_bytes(b"original a")
    (built / "a1").write_bytes(b"mod a v1")
    (built / "a2").write_bytes(b"mod a v2")
    (built / "n").write_bytes(b"new file")
    files = {"a.exe": built / "a1", "sub/n.dat": built / "n"}
    patcher.install(game, files)
    assert (game / "a.exe").read_bytes() == b"mod a v1" and (game / "a.exe.dkrando-orig").read_bytes() == b"original a"
    patcher.install(game, {"a.exe": built / "a2"})                       # our own earlier install: no second backup of the mod
    assert (game / "a.exe").read_bytes() == b"mod a v2" and (game / "a.exe.dkrando-orig").read_bytes() == b"original a"
    patcher.restore(game)
    assert (game / "a.exe").read_bytes() == b"original a"
    assert not (game / "sub/n.dat").exists() and not (game / "a.exe.dkrando-orig").exists() and not (game / patcher.MANIFEST).exists()


def test_a_file_changed_by_someone_else_is_not_clobbered_in_the_backup(tmp_path):
    game, built = tmp_path / "game", tmp_path / "built"
    game.mkdir()
    built.mkdir()
    (game / "a.exe").write_bytes(b"original")
    (built / "m").write_bytes(b"mod")
    patcher.install(game, {"a.exe": built / "m"})
    (game / "a.exe").write_bytes(b"patched by the game store")             # e.g. the game was updated
    log = patcher.install(game, {"a.exe": built / "m"})
    assert (game / "a.exe.dkrando-orig").read_bytes() == b"original" and any("older saved original" in line for line in log)


def test_hex_mod_refuses_a_section_and_slack_is_checked_and_mapped_once():
    ps = PatchSet("s")
    ps.place(b"\xC3")
    with pytest.raises(ValueError):
        ps.hex_mod()
    ps = PatchSet("slack")
    ps.slack(0x44C420, b"\x01\x02")
    ps.slack(0x44C430, b"\x03")
    assert len(ps.edits) == 3                              # the header edit once, plus the two pieces of code
    assert len(ps.hex_mod().edits) == 3


@needs_exe
def test_slack_must_be_empty_and_the_hex_mod_equals_the_applied_patch():
    vanilla = Path(EXE).read_bytes()
    ps = PatchSet("slack")
    ps.slack(0x44C420, b"\xC3\xC3")
    assert bytes(ps.hex_mod().apply(vanilla)) == bytes(ps.apply(vanilla))
    bad = PatchSet("bad")
    bad.slack(0x1000, b"\xC3")                             # real code, not slack
    with pytest.raises(ValueError):
        bad.apply(vanilla)


@needs_exe
def test_section_can_be_writable_and_reach_text_addresses():
    """`writable` sets the write flag on the new section; `reach` fills a rel32 with the displacement to a .text address."""
    ps = PatchSet()
    ps.writable = True
    at = ps.place(b"\xE8\0\0\0\0\xC3")
    ps.reach(at + 1, 0x14002DCD0)
    out = ps.apply(Path(EXE).read_bytes())
    pe = struct.unpack_from("<I", out, 0x3C)[0]
    nsec = struct.unpack_from("<H", out, pe + 6)[0]
    header = pe + 24 + struct.unpack_from("<H", out, pe + 20)[0] + 40 * (nsec - 1)
    rva, raw = struct.unpack_from("<I", out, header + 12)[0], struct.unpack_from("<I", out, header + 20)[0]
    assert struct.unpack_from("<I", out, header + 36)[0] == 0xE0000020
    rel = struct.unpack_from("<i", out, raw + at + 1)[0]
    assert 0x140000000 + rva + at + 5 + rel == 0x14002DCD0


@needs_exe
def test_save_probe_builds_on_the_vanilla_exe():
    from dokapon_rando.save_probe import HOOK, apply_reader_probe
    ps = PatchSet()
    data_at = apply_reader_probe(ps)
    out = ps.apply(Path(EXE).read_bytes())
    assert out[foff(HOOK)] == 0xE8 and ps.section[data_at:data_at + 12] == b"DKSTASHPROBE"


@needs_exe
def test_save_stash_hooks_build_on_the_vanilla_exe():
    from dokapon_rando.save_stash import READER_TAIL, WRITER_TAIL, apply_stash_persistence
    ps = PatchSet()
    apply_stash_persistence(ps)
    out = ps.apply(Path(EXE).read_bytes())
    assert out[foff(WRITER_TAIL)] == 0xE8 and out[foff(READER_TAIL)] == 0xE8
    assert out[foff(WRITER_TAIL) + 1:foff(WRITER_TAIL) + 5] != out[foff(READER_TAIL) + 1:foff(READER_TAIL) + 5]


@needs_exe
def test_equipment_stash_hook_builds_on_the_vanilla_exe():
    import struct
    from dokapon_rando.equip_stash import GIVE, GIVE_FIRST, apply_equipment_stash
    ps = PatchSet()
    apply_equipment_stash(ps)
    vanilla = Path(EXE).read_bytes()
    assert vanilla[foff(GIVE):foff(GIVE) + 5] == GIVE_FIRST
    out = ps.apply(vanilla)
    assert out[foff(GIVE)] == 0xE8
    rel = struct.unpack_from("<i", out, foff(GIVE) + 1)[0]
    assert GIVE + 5 + rel > 0x140000000 + 0x600000         # the stub lives in the appended section, not in .text


@needs_exe
def test_stash_tab_hooks_the_item_bag():
    from dokapon_rando.save_stash import apply_stash_persistence
    from dokapon_rando.stash_tab import apply_all
    ps = PatchSet()
    apply_stash_persistence(ps)
    apply_all(ps)
    assert ps.writable
    vanilla = Path(EXE).read_bytes()
    out = ps.apply(vanilla)                                 # refuses when any edit site does not hold the expected bytes
    for site in (0x14022D7A0, 0x14022BF90, 0x14022D3BE, 0x14022D3FD, 0x14022CDF0, 0x14022B1BA):
        assert out[foff(site)] == 0xE8 and out[foff(site):foff(site) + 5] != vanilla[foff(site):foff(site) + 5]
