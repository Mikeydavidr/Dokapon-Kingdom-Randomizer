"""Change the offense magic every new player starts with (default Pickpocket; for example Rust, the spell that breaks equipment).

What the game does (see docs/randomizer-design.md, tested live 2025-11-12): a player holds the equipped offense magic as an id byte at
player+0xC2 and the defense magic at +0xC3 (the save loader's keys are mOffnsMgc and mDffnsMgc). When a new game's player has an empty offense
slot the game fills it with the default 0x16 (Pickpocket), then fills the defense slot with 1 (M Guard). That fill exists twice, at 0x1401105C4
(`mov byte [rbx+0xC2], 0x16`) and 0x140110B34 (`mov byte [rcx+0xC2], 0x16`); the id is the last byte of each 7-byte instruction. Writing another id
into those two bytes changes everyone's starting offense magic (CPU players too). Verified in play by poking 23 (Rust) into +0xC2: the panel showed Rust.
Not changed: the starting Battle Skill (a per-class byte near player+0x7C; see the skill-tree item in the design doc).
"""
from .exe import Exe, HexMod, foff

OFFENSE_SITES = (0x1401105C4, 0x140110B34)                  # VA of each `mov byte [reg+0xC2], 0x16`
OFFENSE_OLD = bytes.fromhex("C6 83 C2 00 00 00 16"), bytes.fromhex("C6 81 C2 00 00 00 16")
PICKPOCKET, RUST = 0x16, 23                                 # ids in the offense-magic slot (Rust confirmed live)


def apply_start_abilities(exe: Exe, mod: HexMod, spell: int = RUST) -> None:
    """Add the two one-byte edits to `mod`."""
    if not 1 <= spell < 256:
        raise ValueError("the equipped offense magic is one byte")
    for va, old in zip(OFFENSE_SITES, OFFENSE_OLD):
        exe.expect(va, old)
        mod.add(foff(va) + len(old) - 1, bytes([spell]))
