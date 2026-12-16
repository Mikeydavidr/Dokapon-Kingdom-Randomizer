"""Equipment stash, capture side: gear that a player would lose by receiving a new piece is remembered instead.

How the game gives equipment (found 2026-12-15 by reading the code that stores the equipment bytes): one routine,
`give(player = rcx, what = dx, ..., changed_flags_out = r9)` at 0x1401F0250, takes `what = (type << 8) | id` and switches on the type:
1 weapon (player + 0xBE), 2 shield (+0xBF), 3 accessory (+0xC0), 4 the fourth mEqList byte (+0xC1), 5 an item for the bag, 6 and 7 the two magic slots
(+0xC2, +0xC3), 8 a learned spell. For humans it also ORs the id into global "ever obtained" bitsets (state + 0x3D8C weapons, +0x3D98 shields,
+0x3DA0 accessories). Whatever the old id was, the store overwrites it, so that is the moment the old piece is lost.

The hook replaces the routine's first instruction (`mov [rsp+0x10], rbx`, exactly five bytes) with a call to a stub that does the same move (the
call pushed a return address, so the slot is now [rsp+0x18]) and then, for a human player and type 1..3 with a non-zero new id that differs from a
non-zero old id, sets the old id's bit in the player's stash bitmap. Granting id 0 (a removal) is not captured, so a break still costs the piece.

Stash bitmap: inside the spare player block that save_stash.py persists, starting at player + BLOCK_AT: weapons 96 bits (3 dwords), shields 64 bits
(2 dwords), accessories 64 bits (2 dwords), 7 dwords in all (EQUIP_DWORDS). Bit i of a kind is equipment id i. Ids at or above the limit are ignored.
"""
from .patcher import PatchSet
from .save_probe import _Asm

GIVE = 0x1401F0250
GIVE_FIRST = bytes.fromhex("48895C2410")        # mov [rsp+0x10], rbx
BLOCK_AT = 0x338                                # the same block save_stash.py persists
OFFSETS = (0, 12, 20)                           # byte offsets of the weapon, shield and accessory bitmaps inside the block
LIMITS = (96, 64, 64)                           # ids that fit
EQUIP_DWORDS = 7


class _Asm3(_Asm):
    """Short conditional jumps by opcode (0x73 jae, 0x74 je, 0x77 ja ...) and jmp (0xEB)."""

    def jcc(self, op: int, label: str) -> None:
        self.code += bytes([op, 0])
        self.jumps.append((len(self.code) - 1, label))


def _stub(ps: PatchSet) -> bytes:
    a = _Asm3(ps, ps.next_at())
    a.raw("48895C2418")                    # mov [rsp+0x18], rbx      the displaced first instruction (the call moved rsp by 8)
    a.raw("0FB6C6")                        # movzx eax, dh            the type
    a.raw("FFC8")                          # dec eax                  type - 1
    a.raw("83F802")                        # cmp eax, 2
    a.jcc(0x77, "done")                    # ja done                  not weapon / shield / accessory
    a.raw("83797000")                      # cmp dword [rcx+0x70], 0
    a.jcc(0x75, "done")                    # jne done                 not a human
    a.raw("80B9A604000000")                # cmp byte [rcx+0x4A6], 0
    a.jcc(0x77, "done")                    # ja done                  a special player (the routine ignores them too)
    a.raw("440FB6D2")                      # movzx r10d, dl           the new id
    a.raw("4585D2")                        # test r10d, r10d
    a.jcc(0x74, "done")                    # jz done                  removing: not kept
    a.raw("440FB69C01BE000000")            # movzx r11d, byte [rcx+rax+0xBE]   the id worn now
    a.raw("4585DB")                        # test r11d, r11d
    a.jcc(0x74, "done")                    # jz done                  nothing worn
    a.raw("4539D3")                        # cmp r11d, r10d
    a.jcc(0x74, "done")                    # je done                  same piece
    a.raw("4C8D91" + (BLOCK_AT).to_bytes(4, "little").hex())     # lea r10, [rcx+BLOCK_AT]
    a.raw("83F801")                        # cmp eax, 1
    a.jcc(0x74, "shield")                  # je shield
    a.jcc(0x77, "acc")                     # ja acc
    a.raw("4183FB" + f"{LIMITS[0]:02X}")   # cmp r11d, 96             weapon
    a.jcc(0x73, "done")                    # jae done
    a.jcc(0xEB, "set")
    a.label("shield")
    a.raw("4983C2" + f"{OFFSETS[1]:02X}")  # add r10, 12
    a.jcc(0xEB, "lim64")
    a.label("acc")
    a.raw("4983C2" + f"{OFFSETS[2]:02X}")  # add r10, 20
    a.label("lim64")
    a.raw("4183FB" + f"{LIMITS[1]:02X}")   # cmp r11d, 64
    a.jcc(0x73, "done")                    # jae done
    a.label("set")
    a.raw("450FAB1A")                      # bts dword [r10], r11d    a bit string: the offset may run past the first dword
    a.label("done")
    a.raw("C3")                            # ret
    return a.finish()


def apply_equipment_stash(ps: PatchSet) -> None:
    """Add the capture hook to `ps` (a vanilla-exe patch set; needs the writable section only if save_stash is also applied)."""
    at = ps.next_at()
    code = _stub(ps)
    assert ps.place(code) == at
    ps.call(GIVE, GIVE_FIRST, at)
