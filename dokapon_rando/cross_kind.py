"""Cross-kind effect lookup for the `defend` hook: a weapon or an accessory can carry a shield effect.

Today the shield dispatcher (0x1401786D0) reads the defender's shield id and switches on `table[id]` (see shield_effects.py). This helper replaces
that one read at site A (0x1401786E6). It returns the effect id for the defender by asking the three equipped items in a fixed priority:
the shield's own table entry, else the weapon's, else the accessory's; the first non-zero id wins (0 = no effect). The battle action
struct supplies the pointers (r8): defender's weapon `[r8+0x90]`, shield `[r8+0x98]` (rax on entry, as the original read), accessory
`[r8+0xA0]`. The weapon id sits at `+0x14A` of its record struct and the accessory id at `+0x140` (docs/item-records-and-effects.md section 3).

STATUS: generated and unit-tested only (decoded with capstone and run through a tiny interpreter in the tests). The `[r8+0x90]` and `[r8+0xA0]`
offsets are inferred from the action struct constructor, not yet seen in play, and no site is patched to call this. It is also too big for
the 128 bytes of slack left in .text (code ~100 bytes + tables ~160 bytes): it needs the extra section (tools/testpatch/add_section.py).
"""
import struct
from dataclasses import dataclass

SHIELD_ID_OFFSET, WEAPON_ID_OFFSET, ACCESSORY_ID_OFFSET = 0x148, 0x14A, 0x140
ACTION_WEAPON, ACTION_ACCESSORY = 0x90, 0xA0            # defender's weapon / accessory struct pointers in the action (r8)
SHIELD_TABLE_SIZE, WEAPON_TABLE_SIZE, ACCESSORY_TABLE_SIZE = 48, 68, 40   # shield ids 0..47 (as shield_effects), weapon ids 0..67, accessory ids 0..39


@dataclass
class Helper:
    code: bytes
    shield_at: int        # offsets of the three tables inside `blob`
    weapon_at: int
    accessory_at: int
    blob: bytes           # code followed by the three tables, ready to write at `base`


def _lea(code_at: int, table_at: int) -> bytes:
    """lea r11, [rip + table]; `code_at` = offset of this lea inside the blob."""
    return b"\x4C\x8D\x1D" + struct.pack("<i", table_at - (code_at + 7))


def build_helper(shield: list[int] | bytes, weapon: list[int] | bytes, accessory: list[int] | bytes) -> Helper:
    """Tables map an item id to a shield-dispatcher effect id (0 = none). Sizes are fixed (see the *_TABLE_SIZE constants)."""
    for name, table, size in (("shield", shield, SHIELD_TABLE_SIZE), ("weapon", weapon, WEAPON_TABLE_SIZE), ("accessory", accessory, ACCESSORY_TABLE_SIZE)):
        if len(table) != size or any(not 0 <= v < 256 for v in table):
            raise ValueError(f"{name} table must be {size} bytes")
    # The code is built in two passes: first with placeholder table offsets to learn its length, then for real.
    def code(shield_at: int, weapon_at: int, accessory_at: int) -> bytes:
        out = bytearray()
        out += b"\x41\x53"                                                    # push r11
        out += bytes.fromhex("0F B6 80") + struct.pack("<i", SHIELD_ID_OFFSET)  # movzx eax, byte [rax+0x148]       (the original read)
        out += _lea(len(out), shield_at)                                      # lea r11, [shield table]
        out += bytes.fromhex("41 0F B6 04 03")                                # movzx eax, byte [r11+rax]
        out += bytes.fromhex("85 C0")                                         # test eax, eax
        jne_shield = len(out); out += b"\x75\x00"                             # jne done
        out += bytes.fromhex("4D 8B 98") + struct.pack("<i", ACTION_WEAPON)   # mov r11, [r8+0x90]                 (defender's weapon)
        out += bytes.fromhex("4D 85 DB")                                      # test r11, r11
        je_weapon = len(out); out += b"\x74\x00"                              # je accessory
        out += bytes.fromhex("41 0F B6 83") + struct.pack("<i", WEAPON_ID_OFFSET)   # movzx eax, byte [r11+0x14A]
        out += _lea(len(out), weapon_at)                                      # lea r11, [weapon table]
        out += bytes.fromhex("41 0F B6 04 03")                                # movzx eax, byte [r11+rax]
        out += bytes.fromhex("85 C0")                                         # test eax, eax
        jne_weapon = len(out); out += b"\x75\x00"                             # jne done
        acc = len(out)
        out += bytes.fromhex("4D 8B 98") + struct.pack("<i", ACTION_ACCESSORY)  # mov r11, [r8+0xA0]                (defender's accessory)
        out += bytes.fromhex("4D 85 DB")                                      # test r11, r11
        je_acc = len(out); out += b"\x74\x00"                                 # je done (eax is 0 here)
        out += bytes.fromhex("41 0F B6 83") + struct.pack("<i", ACCESSORY_ID_OFFSET)  # movzx eax, byte [r11+0x140]
        out += _lea(len(out), accessory_at)                                   # lea r11, [accessory table]
        out += bytes.fromhex("41 0F B6 04 03")                                # movzx eax, byte [r11+rax]
        done = len(out)
        out += b"\x41\x5B\xC3"                                                # pop r11 ; ret
        out[je_weapon + 1] = acc - (je_weapon + 2)
        for at in (jne_shield, jne_weapon, je_acc):
            out[at + 1] = done - (at + 2)
        return bytes(out)

    n = len(code(0, 0, 0))
    shield_at, weapon_at = (n + 15) & ~15, 0
    weapon_at = shield_at + SHIELD_TABLE_SIZE
    accessory_at = weapon_at + WEAPON_TABLE_SIZE
    real = code(shield_at, weapon_at, accessory_at)
    assert len(real) == n
    blob = real.ljust(shield_at, b"\xCC") + bytes(shield) + bytes(weapon) + bytes(accessory)
    return Helper(real, shield_at, weapon_at, accessory_at, blob)


def identity_shield_table() -> bytes:
    """Every shield id maps to itself, as the vanilla dispatcher reads it. NOT what the priority rule wants: ids that have no effect
    must be 0 or they would always beat the weapon and accessory tables. Use vanilla_shield_table() for the helper."""
    return bytes(range(SHIELD_TABLE_SIZE))


def vanilla_shield_table() -> bytes:
    """Shield id -> its own effect id when it has one (15, 20, 21, 30, 31, 32, 36, 38, 39), else 0 (no effect)."""
    from . import shield_effects
    table = bytearray(SHIELD_TABLE_SIZE)
    for sid, eff in shield_effects.vanilla_assignment().items():
        table[sid] = eff
    return bytes(table)
