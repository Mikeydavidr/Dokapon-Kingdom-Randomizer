"""Install route for the mixed pool: the patched exe and data file.

The helper is too big for .text's slack, so it lives in an appended section (pe_section.py) and the ConnectModInstaller's hex mods,
which cannot grow the file, cannot carry it. Instead this writes a complete patched DkkStm.exe (built from the vanilla one) next to the
patched data file; `install_to` puts the exe into the game folder and the data file into the Data_eng archive (patcher.py keeps the originals; `restore` undoes it). The hooks are described
as a patcher.PatchSet in `patch_set`. Patched spots in .text:
  * the shield-id read of the shield dispatcher (site A) calls the lookup;
  * the Dokapon Shield's damage reduction (site B, `cmp byte [rax+0x148], 0x27`) asks the lookup too, so a carried Dokapon reduces damage;
  * the nine proc-roll compares call the odds routines, so each effect rolls against its carrier's chance byte;
  * the attack side (weapon effects, function 0x140178C50) is hooked the same way: its "weapon present, read id, range check, table" head
    becomes a call to attack_kind's lookup, and the 21 first-roll compares call its odds routine. The weapons' own effects then roll against
    their record's chance byte too, which the builder fills with the vanilla odds.
`settings.start_offense` also changes the starting offense magic (start_abilities.py; one-byte edits elsewhere in .text).
Not combined with the weapon-effect or shield-effect patches (the shield patch uses site A; the weapon patch shares chance bytes).
"""
import random
from dataclasses import dataclass, field
from pathlib import Path

from . import cross_pool, patcher
from . import cpk as cpk_module
from . import equip_stash, save_stash, skill_tree, start_abilities, weapon_effects
from .attack_kind import AttackHelper
from .cross_kind import Helper
from .gamefile import FILE_NAME, GameFile
from .patcher import PatchSet
from .shield_effects import EFFECTS, ID_OLD_A, ID_OLD_B, ID_SITE_A, ID_SITE_B, _SHAPE_B


# The attack function's head (see attack_kind.py): rcx = the attacker's battle character
ATTACK_HEAD = 0x140178CA1       # test rax,rax / je exit / movzx eax,[rax+0x14a]           (16 bytes: the jump over the later mov r8d is kept)
ATTACK_HEAD_OLD = bytes.fromhex("4885C0 0F8496060000 0FB6804A010000")
ATTACK_RANGE = 0x140178CB5      # add eax,-0xd / cmp eax,0x36 / ja exit                     (12 bytes)
ATTACK_RANGE_OLD = bytes.fromhex("83C0F3 83F836 0F877F060000")
ATTACK_TABLE = 0x140178CD2      # movzx eax, byte [r12 + rax + 0x179e38]                    (9 bytes)
ATTACK_TABLE_OLD = bytes.fromhex("410FB68404389E1700")
NOP9, NOP12, NOP11 = bytes.fromhex("660F1F840000000000"), bytes.fromhex("660F1F840000000000 0F1F00"), bytes.fromhex("0F1F840000000000 0F1F00")


def patch_set(helper: Helper, odds: bool = True, attack: AttackHelper | None = None, start_offense: int | None = None,
              stash: bool = False) -> PatchSet:
    """The code patch as a description (see patcher.py): the section with both helpers and the hooks into the game's code."""
    ps = PatchSet("mixed pool")
    at = ps.place(helper.blob)
    ps.call(ID_SITE_A, ID_OLD_A, at + helper.lookup_at)                                   # the shield-id read -> the lookup
    ps.call(ID_SITE_B, ID_OLD_B, at + helper.dokapon_at, bytes.fromhex("6690"))           # the Dokapon Shield's second half: id 0x27 -> the effect found
    if odds:
        for eff in EFFECTS.values():
            if eff.roll_va is None:
                continue
            shape_b = eff.id in _SHAPE_B
            old = (bytes.fromhex("418BC1") if shape_b else bytes.fromhex("2BC8")) + bytes.fromhex("6683F9") + bytes([eff.vanilla_odds])
            ps.call(eff.roll_va - (3 if shape_b else 2), old, at + (helper.odds_b_at if shape_b else helper.odds_a_at))
    if attack:
        at = ps.place(attack.blob)
        ps.call(ATTACK_HEAD, ATTACK_HEAD_OLD, at + attack.lookup_at, NOP11)
        ps.replace(ATTACK_RANGE, ATTACK_RANGE_OLD, NOP12)
        ps.replace(ATTACK_TABLE, ATTACK_TABLE_OLD, NOP9)
        for eff in weapon_effects.EFFECTS.values():
            if eff.roll_va is not None:
                ps.call(eff.roll_va - 2, bytes.fromhex("2BC86683F9") + bytes([eff.vanilla_odds]), at + attack.odds_at)
    if start_offense is not None:
        start_abilities.apply_start_abilities(None, ps, start_offense)                            # other spots of .text, so it combines
    if stash:
        save_stash.apply_stash_persistence(ps)
        equip_stash.apply_all(ps)
    return ps


def patch_exe(vanilla: bytes | bytearray, helper: Helper, odds: bool = True, attack: AttackHelper | None = None,
              start_offense: int | None = None, stash: bool = False) -> bytearray:
    """The vanilla exe with the section appended and the dispatchers hooked. Raises if any patched spot is not vanilla."""
    return patch_set(helper, odds, attack, start_offense, stash).apply(vanilla)


@dataclass
class MixedBuild:
    exe: bytearray
    game: GameFile
    vanilla_dat: bytes
    result: cross_pool.MixedResult
    log: list[str] = field(default_factory=list)


def build(dat: str | Path, vanilla_exe: bytes, settings: cross_pool.MixedSettings, seed: int) -> MixedBuild:
    game = GameFile(dat)
    vanilla_dat = bytes(game.data)
    result = cross_pool.build_mixed(settings, random.Random(seed + 0x3C1))
    cross_pool.write_carrier_chances(game, result)
    names = _names(game)
    skill_log = []
    if settings.skill_tree:
        vanilla_tree = skill_tree.read(game.data)
        new_tree = skill_tree.randomize(vanilla_tree, random.Random(seed + 0x5C1), settings.skill_tree)
        skill_tree.write(game.data, new_tree)
        skill_log = ["skill tree " + line for line in skill_tree.describe(game.data, new_tree)]
    def when(kind, item):
        return "always" if result.odds[(kind, item)] > 100 else f"{result.odds[(kind, item)]}%"
    log = ([f"{kind} {names[kind].get(item, item)}: {EFFECTS[e].name} ({when(kind, item)})" for kind, item, e in sorted(result.placed)]
           + [f"{kind} {names[kind].get(item, item)}: attack effect '{weapon_effects.EFFECTS[c].short}' ({when(kind, item)})" for kind, item, c in sorted(result.attack_placed)]
           + skill_log)
    if settings.stash:
        log.append("stash: replaced gear and magic are kept; on Data > EQUIP press 1 weapon, 2 shield, 3 accessory, 4 attack magic, 5 defense magic; "
                   "on the second Data > STATS page press 1 to change the Battle Skill among those unlocked")
    exe = patch_exe(vanilla_exe, result.helper(), attack=result.attack_helper(), start_offense=settings.start_offense, stash=settings.stash)
    return MixedBuild(exe, game, vanilla_dat, result, log)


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


def install_to(b: MixedBuild, out: str | Path, game_dir: str | Path, cpk: str = "assets/Data_eng.cpk") -> list[str]:
    """Install the built exe and the data file into the game folder (patcher keeps the originals; `patcher.restore` puts them back).
    The game reads stageBase from inside the Data_eng archive, not from a loose file (cpk.py), so the data file is written into the archive in place."""
    out = Path(out)
    log = patcher.install(game_dir, {"DkkStm.exe": out / "DkkStm.exe"})
    offset = cpk_module.locate(Path(game_dir) / cpk, b.vanilla_dat)
    return log + patcher.install_inside(game_dir, cpk, offset, b.vanilla_dat, bytes(b.game.data))
