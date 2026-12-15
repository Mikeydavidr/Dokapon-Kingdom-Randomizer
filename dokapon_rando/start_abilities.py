"""Change the offense magic every new player starts with (default Pickpocket; for example Rust, the spell that breaks equipment).

What the game does (see docs/randomizer-design.md): a player holds the equipped offense magic as an id byte at player+0xC2 and the defense magic at
+0xC3 (the save loader's keys are mOffnsMgc and mDffnsMgc). Verified in play by poking 23 (Rust) into +0xC2: the panel showed Rust.
Where a new game fills them (found 2025-12-15, after the first install left Pickpocket in place): the new-player setup near 0x1402A1C60, which branches on
the starting level (1, 10, 20, 30, 40, 50; jump table at 0x1402A1DD4), writes both bytes at once as one word, `mov word [rbx+0xC2], 0xDDOO`
(offense OO, defense DD): level 1 is 0x116 (Pickpocket, M Guard), level 10 0x401, 20 0x504, 30 0x902, 40 0x305, 50 0xB03. The offense byte is the
8th byte of each 9-byte instruction. The older fill at 0x1401105C4 and 0x140110B34 (`mov byte [reg+0xC2], 0x16`, only for a human whose slot is
still empty) is a fallback that a normal new game never reaches, but it is patched as well.
Not changed: the starting defense magic and the starting Battle Skill (a per-class byte near player+0x7C; see the skill-tree item in the design doc).
"""
from .exe import Exe
from .patcher import PatchSet

OFFENSE_SITES = (0x1401105C4, 0x140110B34)                  # VA of each `mov byte [reg+0xC2], 0x16`
OFFENSE_OLD = bytes.fromhex("C6 83 C2 00 00 00 16"), bytes.fromhex("C6 81 C2 00 00 00 16")
# the new-player setup by starting level: VA of each `mov word [rbx+0xC2], DDOO` and its old word (offense, defense)
LEVEL_SITES = {1: (0x1402A1CC9, 0x16, 0x01), 10: (0x1402A1CED, 0x01, 0x04), 20: (0x1402A1D11, 0x04, 0x05),
               30: (0x1402A1D32, 0x02, 0x09), 40: (0x1402A1D53, 0x05, 0x03), 50: (0x1402A1D74, 0x03, 0x0B)}
LEVEL_PREFIX = bytes.fromhex("66 C7 83 C2 00 00 00")
PICKPOCKET, RUST = 0x16, 23                                 # ids in the offense-magic slot (Rust confirmed live)


def apply_start_abilities(exe: Exe, mod: PatchSet, spell: int = RUST) -> None:
    """Add the one-byte edits to `mod`: the offense byte of each starting level's word, and the two fallback fills."""
    if not 1 <= spell < 256:
        raise ValueError("the equipped offense magic is one byte")
    for va, old in zip(OFFENSE_SITES, OFFENSE_OLD):
        mod.replace(va + len(old) - 1, old[-1:], bytes([spell]))
    for va, offense, _ in LEVEL_SITES.values():
        mod.replace(va + len(LEVEL_PREFIX), bytes([offense]), bytes([spell]))
