"""Cross-kind effect lookup for the `defend` hook: a weapon or an accessory can carry a shield effect, with its own proc odds.

Today the shield dispatcher (0x1401786D0) reads the defender's shield id and switches on `table[id]` (see shield_effects.py). The helpers built
here replace two kinds of instruction in it:
  * the shield-id read at site A (0x1401786E6): `lookup` returns the effect id for the defender by asking the three equipped items in a fixed
    priority: the shield's own table entry, else the weapon's, else the accessory's; the first non-zero id wins (0 = no effect). The battle
    action struct supplies the pointers (r8): defender's weapon `[r8+0x90]`, shield `[r8+0x98]` (rax on entry, as the original read), accessory
    `[r8+0xA0]`. The weapon id sits at `+0x14A` of its record struct and the accessory id at `+0x140` (docs/item-records-and-effects.md section 3).
  * the proc roll's compare (`sub ecx,eax; cmp cx,imm8` shape A, or `mov eax,r9d; cmp cx,imm8` shape B, see shield_effects.py): `odds_a` /
    `odds_b` compare the roll against the chance byte (`+0x139`) of the item that supplied the effect, found again with the same priority search.
    The randomizer writes that byte (a roll is 0..100 and procs when below the chance, so 101 means "always").

STATUS: the lookup is proven in play (Dark and Sun carried by a Knife, Dark by Power Gloves; docs/randomizer-design.md section 3.0). The odds
routines are generated and unit-tested only. Everything lives in the extra section built by tools/testpatch/add_section.py (about 460 bytes).
"""
import struct
from dataclasses import dataclass

SHIELD_ID_OFFSET, WEAPON_ID_OFFSET, ACCESSORY_ID_OFFSET = 0x148, 0x14A, 0x140
ACTION_WEAPON, ACTION_ACCESSORY = 0x90, 0xA0            # defender's weapon / accessory struct pointers in the action (r8)
SHIELD_TABLE_SIZE, WEAPON_TABLE_SIZE, ACCESSORY_TABLE_SIZE = 48, 68, 40   # shield ids 0..47 (as shield_effects), weapon ids 0..67, accessory ids 0..39

PUSH_RAX_R11 = bytes([0x50, 0x41, 0x53])
POP_R11_RAX_RET = bytes([0x41, 0x5B, 0x58, 0xC3])
POP_R11_RET = bytes([0x41, 0x5B, 0xC3])
JNE, JE = 0x75, 0x74
MOVZX_BYTE_R11_RAX = bytes([0x41, 0x0F, 0xB6, 0x04, 0x03])    # movzx eax, byte [r11 + rax]
TEST_EAX_EAX = bytes([0x85, 0xC0])


@dataclass
class Helper:
    code: bytes
    shield_at: int        # offsets inside `blob`: the three tables ...
    weapon_at: int
    accessory_at: int
    lookup_at: int        # ... and the routines (lookup = the shield-id read replacement; odds_a / odds_b replace the proc roll's compare)
    odds_a_at: int
    odds_b_at: int
    blob: bytes           # routines followed by the three tables, ready to write at `base`
    dokapon_at: int = 0   # the Dokapon check (replaces `cmp byte [rax+0x148], 0x27` at 0x140175405, see _dokapon_check)


def _lea(code_at: int, table_at: int) -> bytes:
    """lea r11, [rip + table]; `code_at` = offset of this lea inside the blob."""
    return bytes([0x4C, 0x8D, 0x1D]) + struct.pack("<i", table_at - (code_at + 7))


def _lookup(origin: int, shield_at: int, weapon_at: int, accessory_at: int, want_source: bool) -> bytes:
    """The priority search (shield, then weapon, then accessory). `origin` = offset of this routine in the blob.
    want_source False: eax = the effect id (the replacement for the shield-id read; r11 kept).
    want_source True : rdx = the struct of the item that supplied the effect (rax and r11 are kept), for the odds."""
    out = bytearray()
    done_jumps = []
    if want_source:
        out += PUSH_RAX_R11
        out += bytes.fromhex("498B9098000000")                                    # mov rdx, [r8+0x98]   (the defender's shield)
        out += bytes.fromhex("0FB682") + struct.pack("<i", SHIELD_ID_OFFSET)      # movzx eax, byte [rdx+0x148]
        reg_load, reg_test, id_load = "498B90", "4885D2", "0FB682"                # mov rdx,[r8+d] / test rdx,rdx / movzx eax,[rdx+d]
    else:
        out += bytes([0x41, 0x53])                                                # push r11
        out += bytes.fromhex("0FB680") + struct.pack("<i", SHIELD_ID_OFFSET)      # movzx eax, byte [rax+0x148]   (the original read)
        reg_load, reg_test, id_load = "4D8B98", "4D85DB", "410FB683"              # mov r11,[r8+d] / test r11,r11 / movzx eax,[r11+d]
    out += _lea(origin + len(out), shield_at)
    out += MOVZX_BYTE_R11_RAX
    out += TEST_EAX_EAX
    done_jumps.append(len(out))
    out += bytes([JNE, 0])                                                        # jne done
    out += bytes.fromhex(reg_load) + struct.pack("<i", ACTION_WEAPON)             # the defender's weapon struct
    out += bytes.fromhex(reg_test)
    je_weapon = len(out)
    out += bytes([JE, 0])                                                         # je accessory
    out += bytes.fromhex(id_load) + struct.pack("<i", WEAPON_ID_OFFSET)
    out += _lea(origin + len(out), weapon_at)
    out += MOVZX_BYTE_R11_RAX
    out += TEST_EAX_EAX
    done_jumps.append(len(out))
    out += bytes([JNE, 0])                                                        # jne done
    accessory = len(out)
    out += bytes.fromhex(reg_load) + struct.pack("<i", ACTION_ACCESSORY)          # the defender's accessory struct
    out += bytes.fromhex(reg_test)
    done_jumps.append(len(out))
    out += bytes([JE, 0])                                                         # je done (no accessory: eax is 0 / rdx is 0)
    if not want_source:
        out += bytes.fromhex(id_load) + struct.pack("<i", ACCESSORY_ID_OFFSET)
        out += _lea(origin + len(out), accessory_at)
        out += MOVZX_BYTE_R11_RAX
    done = len(out)
    out += POP_R11_RAX_RET if want_source else POP_R11_RET
    out[je_weapon + 1] = accessory - (je_weapon + 2)
    for at in done_jumps:
        out[at + 1] = done - (at + 2)
    return bytes(out)


def _odds(origin: int, source_at: int, shape_b: bool) -> bytes:
    """Replaces "sub ecx,eax; cmp cx,imm8" (shape A) or "mov eax,r9d; cmp cx,imm8" (shape B): the roll in cx is compared against the chance
    byte (+0x139) of the item that supplies the effect. Flags survive the pop and the ret; rdx is kept."""
    out = bytearray(bytes.fromhex("418BC1") if shape_b else bytes.fromhex("2BC8"))
    out += bytes([0x52])                                                          # push rdx
    out += bytes([0xE8]) + struct.pack("<i", source_at - (origin + len(out) + 5))   # call the source lookup -> rdx
    out += bytes.fromhex("0FB692") + struct.pack("<i", 0x139)                     # movzx edx, byte [rdx+0x139]
    out += bytes.fromhex("6639D1")                                                # cmp cx, dx
    out += bytes([0x5A, 0xC3])                                                    # pop rdx ; ret
    return bytes(out)


def _dokapon_check(origin: int, lookup_at: int) -> bytes:
    """Replaces `cmp byte [rax + 0x148], 0x27` (the Dokapon Shield's second half, in the damage function where rbx = the battle action struct
    and rax = its defender's shield): sets ZF as that compare did, but for the effect the lookup finds, so a weapon or an accessory that carries
    Dokapon also reduces the damage. r8 is kept; the lookup keeps r11 and returns the effect id in eax."""
    out = bytearray(bytes.fromhex("4150 4C8BC3"))                                  # push r8 ; mov r8, rbx   (the lookup wants the action in r8)
    out += bytes([0xE8]) + struct.pack("<i", lookup_at - (origin + len(out) + 5))  # call lookup  -> eax
    out += bytes.fromhex("83F827 4158 C3")                                          # cmp eax, 0x27 ; pop r8 (flags survive) ; ret
    return bytes(out)


def build_helper(shield: list[int] | bytes, weapon: list[int] | bytes, accessory: list[int] | bytes) -> Helper:
    """Tables map an item id to a shield-dispatcher effect id (0 = none). Sizes are fixed (see the *_TABLE_SIZE constants)."""
    for name, table, size in (("shield", shield, SHIELD_TABLE_SIZE), ("weapon", weapon, WEAPON_TABLE_SIZE), ("accessory", accessory, ACCESSORY_TABLE_SIZE)):
        if len(table) != size or any(not 0 <= v < 256 for v in table):
            raise ValueError(f"{name} table must be {size} bytes")

    def routines(shield_at: int, weapon_at: int, accessory_at: int):
        lookup = _lookup(0, shield_at, weapon_at, accessory_at, False)
        src_at = (len(lookup) + 15) & ~15
        src = _lookup(src_at, shield_at, weapon_at, accessory_at, True)
        a_at = (src_at + len(src) + 15) & ~15
        a = _odds(a_at, src_at, False)
        b_at = (a_at + len(a) + 15) & ~15
        b = _odds(b_at, src_at, True)
        d_at = (b_at + len(b) + 15) & ~15
        d = _dokapon_check(d_at, 0)
        end = (d_at + len(d) + 15) & ~15
        blob = bytearray(b"\xCC" * end)
        for at, code in ((0, lookup), (src_at, src), (a_at, a), (b_at, b), (d_at, d)):
            blob[at:at + len(code)] = code
        return bytes(blob), a_at, b_at, d_at

    n = len(routines(0, 0, 0)[0])
    shield_at = n
    weapon_at = shield_at + SHIELD_TABLE_SIZE
    accessory_at = weapon_at + WEAPON_TABLE_SIZE
    code, a_at, b_at, d_at = routines(shield_at, weapon_at, accessory_at)
    assert len(code) == n
    blob = code + bytes(shield) + bytes(weapon) + bytes(accessory)
    return Helper(code, shield_at, weapon_at, accessory_at, 0, a_at, b_at, blob, d_at)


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
