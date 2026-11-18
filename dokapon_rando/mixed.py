"""Install route for the mixed pool: the patched exe and data file.

The helper is too big for .text's slack, so it lives in an appended section (pe_section.py) and the ConnectModInstaller's hex mods,
which cannot grow the file, cannot carry it. Instead this writes a complete patched DkkStm.exe (built from the vanilla one) next to the
patched data file; copy both over the game's, or use `install_to`. Patched spots in .text:
  * the shield-id read of the shield dispatcher (site A) calls the lookup;
  * the nine proc-roll compares call the odds routines, so each effect rolls against its carrier's chance byte.
Not combined with the weapon-effect or shield-effect patches (the shield patch uses site A; the weapon patch shares chance bytes).
"""
import random
import shutil
import struct
from dataclasses import dataclass, field
from pathlib import Path

from . import cross_pool
from .cross_kind import Helper
from .exe import BASE, Exe, foff
from .gamefile import FILE_NAME, GameFile
from .pe_section import append_section
from .shield_effects import EFFECTS, ID_OLD_A, ID_SITE_A, _SHAPE_B


def patch_exe(vanilla: bytes | bytearray, helper: Helper, odds: bool = True) -> bytearray:
    """The vanilla exe with the section appended and the dispatcher hooked. Raises if any patched spot is not vanilla."""
    Exe(vanilla)                                        # checks the build
    out, rva = append_section(vanilla, helper.blob)
    base = BASE + rva

    def hook(va: int, old: bytes, target: int, nops: bytes) -> None:
        o = foff(va)
        if bytes(out[o:o + len(old)]) != old:
            raise ValueError(f"unexpected bytes at {va:#x}")
        call = b"\xE8" + struct.pack("<i", target - (va + 5))
        out[o:o + len(old)] = call + nops
        assert len(call) + len(nops) == len(old)

    hook(ID_SITE_A, ID_OLD_A, base + helper.lookup_at, b"\x66\x90")                       # call lookup ; 2-byte nop
    if odds:
        for eff in EFFECTS.values():
            if eff.roll_va is None:
                continue
            shape_b = eff.id in _SHAPE_B
            old = (bytes.fromhex("418BC1") if shape_b else bytes.fromhex("2BC8")) + bytes.fromhex("6683F9") + bytes([eff.vanilla_odds])
            start = eff.roll_va - (3 if shape_b else 2)
            hook(start, old, base + (helper.odds_b_at if shape_b else helper.odds_a_at), (b"\x66\x90" if shape_b else b"\x90"))
    return out


@dataclass
class MixedBuild:
    exe: bytearray
    game: GameFile
    result: cross_pool.MixedResult
    log: list[str] = field(default_factory=list)


def build(dat: str | Path, vanilla_exe: bytes, settings: cross_pool.MixedSettings, seed: int) -> MixedBuild:
    game = GameFile(dat)
    result = cross_pool.build_mixed(settings, random.Random(seed + 0x3C1))
    cross_pool.write_carrier_chances(game, result)
    names = _names(game)
    log = [f"{kind} {names[kind].get(item, item)}: {EFFECTS[e].name} ({'always' if result.odds[(kind, item)] > 100 else str(result.odds[(kind, item)]) + '%'})"
           for kind, item, e in sorted(result.placed)]
    return MixedBuild(patch_exe(vanilla_exe, result.helper()), game, result, log)


def _names(game: GameFile) -> dict[str, dict[int, str]]:
    from .shuffle import equipment_specs
    from .tables import read_table
    return {kind: {r.id: r.name for r in read_table(game.data, spec).records}
            for kind, spec in zip(("weapon", "shield", "accessory"), equipment_specs(game))}


def write_mod(b: MixedBuild, out: str | Path) -> Path:
    out = Path(out)
    (out / "Assets").mkdir(parents=True, exist_ok=True)
    b.game.save(out / "Assets" / FILE_NAME)
    (out / "DkkStm.exe").write_bytes(b.exe)
    (out / "spoiler.txt").write_text("\n".join(b.log) + "\n", encoding="utf-8")
    return out


def install_to(out: str | Path, game_dir: str | Path, data_subdir: str = "assets/Data_eng/dataSeq_EN") -> None:
    """Copy the built exe and data file into the game folder, keeping a .pre-mixed copy of anything it replaces."""
    out, game_dir = Path(out), Path(game_dir)
    for src, dst in ((out / "DkkStm.exe", game_dir / "DkkStm.exe"), (out / "Assets" / FILE_NAME, game_dir / data_subdir / FILE_NAME)):
        if dst.exists() and not dst.with_name(dst.name + ".pre-mixed").exists():
            shutil.copy2(dst, dst.with_name(dst.name + ".pre-mixed"))
        shutil.copy2(src, dst)
