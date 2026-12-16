"""The loadout stash: gear and magic that a player would lose by receiving a new one is remembered, and the Data screen can swap it back in.
The Battle Skill can be swapped too, among the skills the player has unlocked.

How the game gives equipment (found 2026-12-15 by reading the code that stores the equipment bytes): one routine,
`give(player = rcx, what = dx, ..., changed_flags_out = r9)` at 0x1401F0250, takes `what = (type << 8) | id` and switches on the type:
1 weapon (player + 0xBE), 2 shield (+0xBF), 3 accessory (+0xC0), 4 the fourth mEqList byte (+0xC1), 5 an item for the bag, 6 offensive magic (+0xC2),
7 defensive magic (+0xC3), 8 a spell for the learned list. Whatever the old id was, the store overwrites it, so that is the moment the old one is lost.

Capture: the routine's first instruction (`mov [rsp+0x10], rbx`, exactly five bytes) becomes a call to a stub that does the same move (the call
pushed a return address, so the slot is now [rsp+0x18]) and then, for a human player, a type listed in SLOTS, and a non-zero new id different from a
non-zero old one, sets the old id's bit in that slot's stash bitmap. Granting id 0 (a removal) is not captured, so a break still costs the piece.

Stash bitmaps live in the spare player block that save_stash.py persists (player + BLOCK_AT): bit i of a slot is id i. Ids past the game's own tables
(the SLOTS limit, one past the last id the Data screen accepts) are never captured or equipped, so stray bits in a save do nothing.

Swapping (keyboard only, keys read with USER32!GetKeyState, acted on once per press):
  Data > EQUIP             1 weapon, 2 shield, 3 accessory, 4 offensive magic, 5 defensive magic: wear the next member (in id order, wrapping) of
                           {worn} + {stash}; the one taken off enters the stash.
  Data > STATS, 2nd page   1: the next Battle Skill the player has unlocked. Unlocked = Charge, plus for every class its first skill at job level 1 and
                           its second at job level 3 (read from the class structs, so a shuffled skill tree is followed), plus any skill swapped away
                           from here.
The Field Skill belongs to the class and is not changed.
"""
import struct

from .patcher import PatchSet
from .save_stash import _Asm2

GIVE = 0x1401F0250
GIVE_FIRST = bytes.fromhex("48895C2410")        # mov [rsp+0x10], rbx
BLOCK_AT = 0x338                                # the same block save_stash.py persists
# give type, player byte, offset of the bitmap inside the block, id limit, virtual key on the EQUIP page
SLOTS = ((1, 0xBE, 0, 0x47, 0x31),              # weapon            3 dwords at +0
         (2, 0xBF, 12, 0x2E, 0x32),             # shield            2 dwords at +12
         (3, 0xC0, 20, 0x29, 0x33),             # accessory         2 dwords at +20
         (6, 0xC2, 28, 0x1F, 0x34),             # offensive magic   1 dword  at +28
         (7, 0xC3, 32, 0x1A, 0x35))             # defensive magic   1 dword  at +32
SKILLS_AT = 36                                  # 2 dwords at +36: Battle Skills swapped away from
SKILL_LIMIT = 0x33                              # skill ids 1..0x32
CHARGE = 1
CLASSES = 11                                    # job records of 6 bytes at player + 0x7C: +2 equipped skill, +4 job level
STASH_DWORDS = 11

PAGE_CALL = 0x140239C23                         # `call 0x1402383D0` in the EQUIP page's per-frame function 0x140239BE0 (rbx = the player shown)
PAGE_CALLEE = 0x1402383D0
SKILL_SITE = 0x1402395A9                        # `mov r10, [rip + state]` in the STATS second page 0x140239560 (r9 = the player shown, rcx live)
SKILL_SITE_OLD = bytes.fromhex("4C8B1558EE6600")
STATE_PTR = 0x1408A8408                         # global pointer to the game state (class structs at +0x6070, 0x7B8 each, two genders per class)
CLASS_SKILL_A = 0x6070 + 0x6F8
CLASS_SKILL_B = 0x6070 + 0x6FC
GET_KEY_STATE = 0x14044D698                     # import slot of USER32!GetKeyState

JB, JAE, JZ, JNZ, JA, JS = 0x82, 0x83, 0x84, 0x85, 0x87, 0x88        # second opcode byte of the near conditional jumps


def _new(ps: PatchSet) -> _Asm2:
    a = _Asm2(ps, ps.next_at())
    a.near = []
    return a


def _to(a: _Asm2, opcode: str, target_va: int) -> None:
    """`opcode` + rel32 to an address in the exe (the rel32 must be the last field of the instruction)."""
    a.raw(opcode)
    a.code += bytes(4)
    a.ps.reach(a.at + len(a.code) - 4, target_va)


def _table(ps: PatchSet) -> int:
    """8-byte rows: type, player byte, bitmap offset, limit, key."""
    return ps.place(b"".join(struct.pack("<BBBBB3x", *s) for s in SLOTS), align=8)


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


def _equip_swap(ps: PatchSet, table_at: int, prev_at: int) -> bytes:
    a = _new(ps)
    a.raw("4883EC48")                                   # sub rsp,0x48          [rsp+0x30] = slot index; stays 16-aligned for calls
    a.call(PAGE_CALLEE)                                 # the instruction this stub replaced (arguments are still in place)
    a.raw("837B7000")                                   # cmp dword [rbx+0x70],0
    a.jcc_near(JNZ, "done")
    a.raw("C744243000000000")                           # mov dword [rsp+0x30],0
    a.label("loop")
    a.raw("8B442430")                                   # mov eax,[rsp+0x30]
    a.rip("4C8D05", table_at)                           # lea r8,[rip+table]
    a.raw("410FB64CC004")                               # movzx ecx, byte [r8+rax*8+4]     the key
    _to(a, "FF15", GET_KEY_STATE)
    a.raw("6685C0")                                     # test ax,ax
    a.jcc_near(JS, "down")
    a.raw("8B442430")                                   # key is up: forget it
    a.rip("0FB305", prev_at)                            # btr [rip+prev], eax
    a.raw("31C0 85C0")                                  # (set ZF)
    a.jcc_near(JZ, "next")
    a.label("down")
    a.raw("8B442430")
    a.rip("0FAB05", prev_at)                            # bts [rip+prev], eax
    a.jcc_near(JB, "next")                              # it was already down
    a.rip("4C8D05", table_at)
    a.raw("4D8D04C0")                                   # lea r8,[r8+rax*8]     the slot entry
    a.raw("410FB64001")                                 # movzx eax, byte [r8+1]           the player byte
    a.raw("440FB61403")                                 # movzx r10d, byte [rbx+rax]       the one worn
    a.raw("450FB64803")                                 # movzx r9d, byte [r8+3]           the limit
    a.raw("410FB65002")                                 # movzx edx, byte [r8+2]
    a.raw("4C8D8413" + struct.pack("<I", BLOCK_AT).hex())    # lea r8,[rbx+rdx+BLOCK_AT]   the bitmap
    a.raw("4489D2 4589CB")                              # mov edx,r10d; mov r11d,r9d       candidate, iteration budget
    a.label("scan")
    a.raw("41FFCB")                                     # dec r11d
    a.jcc_near(JZ, "next")                              # every other id visited, none in the stash
    a.raw("FFC2 4439CA")                                # inc edx; cmp edx,r9d
    a.jcc_near(JB, "check")
    a.raw("BA01000000")                                 # mov edx,1             wrap (id 0 is never one)
    a.label("check")
    a.raw("4439D2")                                     # cmp edx,r10d
    a.jcc_near(JZ, "next")                              # back at the worn one
    a.raw("410FA310")                                   # bt [r8],edx
    a.jcc_near(JAE, "scan")
    a.raw("410FB310")                                   # btr [r8],edx          the chosen one leaves the stash
    a.raw("4585D2")                                     # test r10d,r10d
    a.jcc_near(JZ, "wear")
    a.raw("4539CA")                                     # cmp r10d,r9d
    a.jcc_near(JAE, "wear")
    a.raw("450FAB10")                                   # bts [r8],r10d         the old one enters it
    a.label("wear")
    a.raw("881403")                                     # mov [rbx+rax],dl
    a.label("next")
    a.raw("FF442430 837C2430" + f"{len(SLOTS):02X}")    # inc dword [rsp+0x30]; cmp dword [rsp+0x30],count
    a.jcc_near(JB, "loop")
    a.label("done")
    a.raw("4883C448 C3")
    return a.finish()


def _skill_swap(ps: PatchSet, prev_at: int) -> bytes:
    a = _new(ps)
    a.raw("51 4151 4883EC38")                           # push rcx; push r9; sub rsp,0x38     r9 at [rsp+0x38]; 16-aligned for the call
    a.raw("4183797000")                                 # cmp dword [r9+0x70],0
    a.jcc_near(JNZ, "out")
    a.raw("4180B9A604000000")                           # cmp byte [r9+0x4A6],0
    a.jcc_near(JA, "out")
    a.raw("B9" + struct.pack("<I", SLOTS[0][4]).hex())  # mov ecx,'1'
    _to(a, "FF15", GET_KEY_STATE)
    a.raw("4C8B4C2438")                                 # mov r9,[rsp+0x38]
    a.raw("6685C0")
    a.jcc_near(JS, "down")
    a.rip("8325", prev_at, b"\x00")                     # and dword [rip+prev],0
    a.raw("31C0 85C0")
    a.jcc_near(JZ, "out")
    a.label("down")
    a.rip("0FBA2D", prev_at, b"\x00")                   # bts dword [rip+prev],0
    a.jcc_near(JB, "out")                               # already down
    a.raw("418B4164")                                   # mov eax,[r9+0x64]     the class
    a.raw("83F8" + f"{CLASSES:02X}")
    a.jcc_near(JAE, "out")
    a.raw("6BC006")                                     # imul eax,eax,6
    a.raw("4D8D44017E")                                 # lea r8,[r9+rax+0x7E]  the equipped skill of this class
    a.raw("41BA" + struct.pack("<I", 1 << CHARGE).hex())    # mov r10d, bit(Charge)        r10 = the set of skill ids
    _to(a, "4C8B1D", STATE_PTR)                         # mov r11,[rip+state]
    a.raw("31C9")                                       # xor ecx,ecx           class k
    a.label("class")
    a.raw("6BC106")                                     # imul eax,ecx,6
    a.raw("410FB6940180000000")                         # movzx edx, byte [r9+rax+0x80]    its job level
    a.raw("85D2")
    a.jcc_near(JZ, "nextclass")
    for offset, level in ((CLASS_SKILL_A, 1), (CLASS_SKILL_B, 3)):
        if level > 1:
            a.raw("83FA" + f"{level:02X}")              # cmp edx,level
            a.jcc_near(JB, "nextclass")
        a.raw("69C1" + struct.pack("<I", 2 * 0x7B8).hex())                  # imul eax,ecx,0xF70
        a.raw("410FB68403" + struct.pack("<I", offset).hex())               # movzx eax, byte [r11+rax+offset]
        a.raw("83F8" + f"{SKILL_LIMIT:02X}")
        a.jcc_near(JAE, f"past{level}")
        a.raw("490FABC2")                               # bts r10,rax
        a.label(f"past{level}")
    a.label("nextclass")
    a.raw("FFC1 83F9" + f"{CLASSES:02X}")               # inc ecx; cmp ecx,CLASSES
    a.jcc_near(JB, "class")
    a.raw("498B81" + struct.pack("<I", BLOCK_AT + SKILLS_AT).hex())     # mov rax,[r9+stashed skills]
    a.raw("4909C2 490FBAF200")                          # or r10,rax; btr r10,0
    a.raw("410FB600")                                   # movzx eax, byte [r8]  the current skill
    a.raw("89C2 B9" + struct.pack("<I", SKILL_LIMIT).hex())             # mov edx,eax; mov ecx,limit
    a.label("scan")
    a.raw("FFC9")                                       # dec ecx
    a.jcc_near(JZ, "out")
    a.raw("FFC2 83FA" + f"{SKILL_LIMIT:02X}")           # inc edx; cmp edx,limit
    a.jcc_near(JB, "check")
    a.raw("BA01000000")
    a.label("check")
    a.raw("39C2")                                       # cmp edx,eax
    a.jcc_near(JZ, "out")
    a.raw("490FA3D2")                                   # bt r10,rdx
    a.jcc_near(JAE, "scan")
    a.raw("85C0")                                       # remember the one swapped away from (when it is a real id)
    a.jcc_near(JZ, "set")
    a.raw("83F8" + f"{SKILL_LIMIT:02X}")
    a.jcc_near(JAE, "set")
    a.raw("490FAB81" + struct.pack("<I", BLOCK_AT + SKILLS_AT).hex())   # bts qword [r9+stashed skills],rax
    a.label("set")
    a.raw("418810")                                     # mov [r8],dl
    a.label("out")
    a.raw("4883C438 4159 59")                           # add rsp,0x38; pop r9; pop rcx
    _to(a, "4C8B15", STATE_PTR)                         # mov r10,[rip+state]   the displaced instruction
    a.raw("C3")
    return a.finish()


def apply_equipment_stash(ps: PatchSet) -> None:
    """Add the capture hook to `ps` (a vanilla-exe patch set)."""
    table_at = _table(ps)
    at = ps.next_at()
    code = _capture(ps, table_at)
    assert ps.place(code) == at
    ps.call(GIVE, GIVE_FIRST, at)


def apply_equipment_swap(ps: PatchSet) -> None:
    """Add the swap keys to the Data > EQUIP page (needs the writable section for the key edge detector)."""
    ps.writable = True
    table_at = _table(ps)
    prev_at = ps.place(bytes(4), align=4)
    at = ps.next_at()
    code = _equip_swap(ps, table_at, prev_at)
    assert ps.place(code) == at
    ps.call(PAGE_CALL, b"\xE8" + struct.pack("<i", PAGE_CALLEE - (PAGE_CALL + 5)), at)


def apply_skill_swap(ps: PatchSet) -> None:
    """Add the Battle Skill key to the second STATS page (needs the writable section)."""
    ps.writable = True
    prev_at = ps.place(bytes(4), align=4)
    at = ps.next_at()
    code = _skill_swap(ps, prev_at)
    assert ps.place(code) == at
    ps.call(SKILL_SITE, SKILL_SITE_OLD, at)


def apply_all(ps: PatchSet) -> None:
    """Capture and both swap pages (add save_stash.apply_stash_persistence so it survives a save)."""
    apply_equipment_stash(ps)
    apply_equipment_swap(ps)
    apply_skill_swap(ps)
