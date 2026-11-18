"""Cross-kind effect lookup for the `attack` hook: a shield or an accessory can carry a weapon effect, with its own proc odds.

The weapon-effect function (0x140178C50, docs/item-records-and-effects.md section 5) gets the attacker's battle character in rcx
(rsi afterwards): weapon struct `[+0x18]`, shield `[+0x20]`, accessory `[+0x28]`. It reads the weapon id, bails out when there is no
weapon, and switches through a byte table (id 13..67 -> case 0..22, 22 = no effect) and a jump table of cases.
This module builds, for an added section:
  * `lookup`: replaces the whole "weapon present? read its id, range-check it, index the table" head (0x140178CA1..CB0, CB5..CC0 and the
    table read at CD2, see mixed.py for the exact patch). It returns eax = the effect case (0..22) by asking the three equipped items in the
    priority weapon, shield, accessory; the first with a non-zero table entry wins (a table byte is case + 1, 0 = none); 22 when nobody has one.
  * `odds`: replaces "sub ecx,eax; cmp cx,imm8" at each effect's first roll: compares the roll against the chance byte (+0x139) of the item
    that supplied the effect. The randomizer writes that byte (a roll is 0..100, 101 = always).
The three tables are indexed by the item's id (weapon 0..67, shield 0..47, accessory 0..39).
"""
import struct
from dataclasses import dataclass

from .cross_kind import ACCESSORY_ID_OFFSET, ACCESSORY_TABLE_SIZE, SHIELD_ID_OFFSET, SHIELD_TABLE_SIZE, WEAPON_ID_OFFSET, WEAPON_TABLE_SIZE

NO_CASE = 22
CHAR_WEAPON, CHAR_SHIELD, CHAR_ACCESSORY = 0x18, 0x20, 0x28      # item struct pointers inside the battle character
CHANCE_OFFSET = 0x139
_BASE_RM = {"rcx": 0x41, "rsi": 0x46}                            # modrm of "mov r64, [base + disp8]" for reg field 0 (rax)


@dataclass
class AttackHelper:
    weapon_at: int
    shield_at: int
    accessory_at: int
    lookup_at: int
    odds_at: int
    blob: bytes


def _lea_r11(code_at: int, table_at: int) -> bytes:
    return bytes([0x4C, 0x8D, 0x1D]) + struct.pack("<i", table_at - (code_at + 7))


def _load(base: str, disp: int, dst: str) -> bytes:
    """mov dst, [base + disp8] with dst rax or rdx."""
    return bytes([0x48, 0x8B, _BASE_RM[base] | (0x10 if dst == "rdx" else 0), disp])


def _search(origin: int, tables: tuple[int, int, int], base: str, want_struct: bool) -> bytes:
    """The priority search. want_struct False: eax = case (the lookup). True: rdx = the supplying item's struct (for the odds); the
    caller has saved rax, rdx and r11."""
    out = bytearray()
    jumps = []                                     # (offset of the rel8 byte, target label)
    labels = {}
    reg, test = ("rdx", bytes.fromhex("4885D2")) if want_struct else ("rax", bytes.fromhex("4885C0"))
    id_load = {"rax": 0x80, "rdx": 0x82}[reg]
    for n, (ptr, id_off, table) in enumerate(zip((CHAR_WEAPON, CHAR_SHIELD, CHAR_ACCESSORY), (WEAPON_ID_OFFSET, SHIELD_ID_OFFSET, ACCESSORY_ID_OFFSET), tables)):
        labels[f"item{n}"] = len(out)
        out += _load(base, ptr, reg) + test
        last = n == 2
        jumps.append((len(out) + 1, "done" if last else f"item{n + 1}"))
        out += bytes([0x74, 0])                    # je next item (or done: the register is 0)
        out += bytes([0x0F, 0xB6, id_load]) + struct.pack("<i", id_off)     # movzx eax, byte [reg + id offset]
        out += _lea_r11(origin + len(out), table)
        if want_struct:
            if not last:
                out += bytes.fromhex("41803C0300")                          # cmp byte [r11 + rax], 0
                jumps.append((len(out) + 1, "done"))
                out += bytes([0x75, 0])                                     # jne done
        else:
            out += bytes.fromhex("410FB60403")                              # movzx eax, byte [r11 + rax]
            if not last:
                out += bytes.fromhex("85C0")
                jumps.append((len(out) + 1, "done"))
                out += bytes([0x75, 0])
    labels["done"] = len(out)
    for at, name in jumps:
        out[at] = labels[name] - (at + 1)
    return bytes(out)


def build_attack_helper(weapon: list[int] | bytes, shield: list[int] | bytes, accessory: list[int] | bytes) -> AttackHelper:
    """Tables map an item id to (attack effect case + 1), 0 = none. Sizes as in cross_kind."""
    for name, table, size in (("weapon", weapon, WEAPON_TABLE_SIZE), ("shield", shield, SHIELD_TABLE_SIZE), ("accessory", accessory, ACCESSORY_TABLE_SIZE)):
        if len(table) != size or any(not 0 <= v <= NO_CASE for v in table):
            raise ValueError(f"{name} table must be {size} bytes of case + 1 (0..{NO_CASE})")

    def routines(tables):
        lookup = bytes([0x41, 0x53]) + _search(2, tables, "rcx", False)                      # push r11
        lookup += bytes.fromhex("FFC8") + bytes([0x79, 5]) + bytes([0xB8]) + struct.pack("<I", NO_CASE)   # dec eax; jns ok; mov eax, 22
        lookup += bytes.fromhex("415BC3")                                                       # ok: pop r11; ret
        src_at = (len(lookup) + 15) & ~15
        src = _search(src_at, tables, "rsi", True) + bytes([0xC3])
        odds_at = (src_at + len(src) + 15) & ~15
        odds = bytes.fromhex("2BC8" "50" "52" "4153")                                           # sub ecx,eax; push rax; push rdx; push r11
        odds += bytes([0xE8]) + struct.pack("<i", src_at - (odds_at + len(odds) + 5))
        odds += bytes.fromhex("0FB692") + struct.pack("<i", CHANCE_OFFSET) + bytes.fromhex("6639D1")   # movzx edx,[rdx+0x139]; cmp cx,dx
        odds += bytes.fromhex("415B5A58C3")                                                     # pop r11; pop rdx; pop rax; ret
        end = (odds_at + len(odds) + 15) & ~15
        blob = bytearray(b"\xCC" * end)
        for at, code in ((0, lookup), (src_at, src), (odds_at, odds)):
            blob[at:at + len(code)] = code
        return bytes(blob), odds_at

    n = len(routines((0, 0, 0))[0])
    weapon_at = n
    shield_at = weapon_at + WEAPON_TABLE_SIZE
    accessory_at = shield_at + SHIELD_TABLE_SIZE
    code, odds_at = routines((weapon_at, shield_at, accessory_at))
    assert len(code) == n
    return AttackHelper(weapon_at, shield_at, accessory_at, 0, odds_at, code + bytes(weapon) + bytes(shield) + bytes(accessory))


def vanilla_weapon_table() -> bytes:
    """Weapon id -> case + 1 as the game's own table has it (0 = no effect)."""
    from . import weapon_effects
    table = bytearray(WEAPON_TABLE_SIZE)
    for wid, case in weapon_effects.vanilla_assignment().items():
        table[wid] = 0 if case == weapon_effects.NO_EFFECT else case + 1
    return bytes(table)
