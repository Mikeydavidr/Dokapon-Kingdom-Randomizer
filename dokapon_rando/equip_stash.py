"""The loadout stash, capture side: gear and magic that a player would lose by receiving a new one is remembered. stash_tab.py shows it as a tab of
the item bag and swaps it back in.

How the game gives equipment (found 2026-12-15 by reading the code that stores the equipment bytes): one routine,
`give(player = rcx, what = dx, ..., changed_flags_out = r9)` at 0x1401F0250, takes `what = (type << 8) | id` and switches on the type:
1 weapon (player + 0xBE), 2 shield (+0xBF), 3 accessory (+0xC0), 4 the fourth mEqList byte (+0xC1), 5 an item for the bag, 6 offensive magic (+0xC2),
7 defensive magic (+0xC3), 8 a spell for the learned list. Whatever the old id was, the store overwrites it, so that is the moment the old one is lost.

Capture: the routine's first instruction (`mov [rsp+0x10], rbx`, exactly five bytes) becomes a call to a stub that does the same move (the call
pushed a return address, so the slot is now [rsp+0x18]) and then, for a human player, a type listed in SLOTS, and a non-zero new id different from a
non-zero old one, sets the old id's bit in that slot's stash bitmap. Granting id 0 (a removal) is not captured, so a break still costs the piece.

Stash bitmaps live in the spare player block that save_stash.py persists (player + BLOCK_AT): bit i of a slot is id i. Ids past the game's own tables
(the SLOTS limit, one past the last id the Data screen accepts) are never captured or shown, so stray bits in a save do nothing.
"""
import struct

from .patcher import PatchSet
from .save_stash import _Asm2

GIVE = 0x1401F0250
GIVE_FIRST = bytes.fromhex("48895C2410")        # mov [rsp+0x10], rbx
BLOCK_AT = 0x338                                # the same block save_stash.py persists
# give type, player byte, offset of the bitmap inside the block, id limit
SLOTS = ((1, 0xBE, 0, 0x47),                    # weapon            3 dwords at +0
         (2, 0xBF, 12, 0x2E),                   # shield            2 dwords at +12
         (3, 0xC0, 20, 0x29),                   # accessory         2 dwords at +20
         (6, 0xC2, 28, 0x1F),                   # offensive magic   1 dword  at +28
         (7, 0xC3, 32, 0x1A))                   # defensive magic   1 dword  at +32
SKILLS_AT = 36                                  # 2 dwords at +36: Battle Skills swapped away from
SKILL_LIMIT = 0x33                              # skill ids 1..0x32
CHARGE = 1
CLASSES = 11                                    # job records of 6 bytes at player + 0x7C: +2 equipped skill, +4 job level
STASH_DWORDS = 11
STATE_PTR = 0x1408A8408                         # global pointer to the game state (class structs at +0x6070, 0x7B8 each, two genders per class)
CLASS_SKILL_A = 0x6070 + 0x6F8
CLASS_SKILL_B = 0x6070 + 0x6FC

JB, JAE, JZ, JNZ, JA = 0x82, 0x83, 0x84, 0x85, 0x87             # second opcode byte of the near conditional jumps


def _new(ps: PatchSet) -> _Asm2:
    a = _Asm2(ps, ps.next_at())
    a.near = []
    return a


def _table(ps: PatchSet) -> int:
    """8-byte rows: type, player byte, bitmap offset, limit."""
    return ps.place(b"".join(struct.pack("<BBBB4x", *s) for s in SLOTS), align=8)


def _capture(ps: PatchSet, table_at: int) -> bytes:
    """Only rax, r10 and r11 are changed: rcx, rdx, r8 and r9 are the routine's arguments."""
    a = _new(ps)
    a.raw("48895C2418")                    # mov [rsp+0x18], rbx        the displaced first instruction
    a.raw("83797000")                      # cmp dword [rcx+0x70], 0
    a.jcc_near(JNZ, "done")                # not a human
    a.raw("80B9A604000000")                # cmp byte [rcx+0x4A6], 0
    a.jcc_near(JA, "done")                 # a special player
    a.raw("84D2")                          # test dl, dl
    a.jcc_near(JZ, "done")                 # removing: not kept
    a.raw("0FB6C6 4189C3")                 # movzx eax, dh; mov r11d, eax        the type
    a.rip("4C8D15", table_at)              # lea r10, [rip+table]
    a.raw("B8" + struct.pack("<I", len(SLOTS)).hex())       # mov eax, count
    a.label("find")
    a.raw("45381A")                        # cmp byte [r10], r11b
    a.jcc_near(JZ, "found")
    a.raw("4983C208 FFC8")                 # add r10, 8; dec eax
    a.jcc_near(JNZ, "find")
    a.raw("C3")                            # not a kept type
    a.label("found")
    a.raw("410FB64201")                    # movzx eax, byte [r10+1]    the player byte
    a.raw("440FB61C01")                    # movzx r11d, byte [rcx+rax] the id worn now
    a.raw("4585DB")                        # test r11d, r11d
    a.jcc_near(JZ, "done")                 # nothing worn
    a.raw("4138D3")                        # cmp r11b, dl
    a.jcc_near(JZ, "done")                 # the same one
    a.raw("453A5A03")                      # cmp r11b, byte [r10+3]
    a.jcc_near(JAE, "done")                # past the table
    a.raw("410FB64202")                    # movzx eax, byte [r10+2]    the bitmap inside the block
    a.raw("4C8D9401" + struct.pack("<I", BLOCK_AT).hex())   # lea r10, [rcx+rax+BLOCK_AT]
    a.raw("450FAB1A")                      # bts dword [r10], r11d      a bit string: the offset may run past the first dword
    a.label("done")
    a.raw("C3")
    return a.finish()


def apply_equipment_stash(ps: PatchSet) -> None:
    """Add the capture hook to `ps` (a vanilla-exe patch set)."""
    table_at = _table(ps)
    at = ps.next_at()
    code = _capture(ps, table_at)
    assert ps.place(code) == at
    ps.call(GIVE, GIVE_FIRST, at)
