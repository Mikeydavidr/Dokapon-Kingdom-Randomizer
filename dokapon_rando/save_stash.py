"""Persist a block of spare bytes of each player in the save file (the storage side of a stash, see docs/randomizer-design.md, "Save loader hook test").

What it adds to the game:
  * a WRITER hook at the end of the player save routine (0x1400A9F50..., the call of the stack-cookie check at 0x1400AB745): for every dword i in
    0..COUNT-1 of the player's spare block (player + BLOCK_AT) that is not zero, it adds the int key "mSNN" (NN = i in two digits) to the player's
    dictionary, built the way the game builds its own int fields (an int node of 0x18 bytes, a 0x10-byte reference holder, the key string, the
    dictionary's insert, release of the old slot, release of the local holder).
  * a READER hook at the end of the player load routine (the cookie check at 0x1400ACF2D): for every i it looks "mSNN" up in the dictionary and, when
    it is an int, stores the low dword at player + BLOCK_AT + 4*i of the parsed player. The game's own copy of the whole player array
    (a memcpy of 0x1890 bytes to B+0x24A0) then carries the block into the live players (verified for markers in save_probe.py).
BLOCK_AT 0x338, COUNT 72 covers 0x338..0x457: zero in every player seen and untouched by fights and turn changes; whether it survives a whole day
or week is not tested yet.
"""
import struct

from .patcher import PatchSet
from .save_probe import DICT_INDEX, STRING_ASSIGN, STRING_FREE, _Asm

BLOCK_AT, COUNT = 0x338, 72
READER_TAIL, WRITER_TAIL, COOKIE_CHECK = 0x1400ACF2D, 0x1400AB745, 0x1403F5710
ALLOC, DICT_INSERT, RELEASE = 0x1403F5730, 0x140030A50, 0x1402E0FA0
INT_NODE_VTABLE = 0x1404BCD18                  # the vtable the int writers store in a new node (lea at 0x1400A9FA3 + 0x412D6E)
KEY = b"mS00\0"


class _Asm2(_Asm):
    def jcc_near(self, op: int, label: str) -> None:
        """0F op rel32 to a label (defined before or after)."""
        self.code += bytes([0x0F, op]) + bytes(4)
        self.near.append((len(self.code) - 4, label))

    def lea_text(self, regop: str, target_va: int) -> None:
        """lea reg, [rip + target in .text]; `regop` = the 3 opcode bytes (REX.W 8D modrm)."""
        self.code += bytes.fromhex(regop) + bytes(4)
        self.ps.reach(self.at + len(self.code) - 4, target_va)

    def finish(self) -> bytes:
        for pos, name in self.near:
            struct.pack_into("<i", self.code, pos, self.labels[name] - (pos + 4))
        return super().finish()


def _new_asm(ps: PatchSet) -> _Asm2:
    a = _Asm2(ps, ps.next_at())
    a.near = []
    return a


def _key(a: _Asm2, key_at: int) -> None:
    """Build the key string "mSNN" in [rsp+0x20] for the index in ebx."""
    a.raw("31C0 4889442420 4889442430 48C7442438 0F000000")                  # xor eax,eax; size 0 and the first 8 bytes 0; SSO capacity 15
    a.raw("488D4C2420")                                                       # lea rcx,[rsp+0x20]
    a.rip("488D15", key_at)                                                   # lea rdx,[rip+template]
    a.raw("41B804000000")                                                     # mov r8d,4
    a.call(STRING_ASSIGN)
    a.raw("89D8 31D2 B90A000000 F7F1")                                        # mov eax,ebx; xor edx,edx; mov ecx,10; div ecx  -> eax tens, edx ones
    a.raw("0430 88442422 80C230 88542423")                                    # add al,'0'; mov [rsp+0x22],al; add dl,'0'; mov [rsp+0x23],dl


def _frame_in(a: _Asm2) -> None:
    a.raw("51 53 56 57 4154 4883EC50")                                        # push rcx,rbx,rsi,rdi,r12; sub rsp,0x50 (shadow + key string + a local holder)


def _frame_out(a: _Asm2) -> None:
    a.raw("4883C450 415C 5F 5E 5B 59")                                        # add rsp,0x50; pop r12,rdi,rsi,rbx,rcx
    a.code += b"\xE9" + bytes(4)                                              # jmp cookie check (returns to the routine's caller path as before)
    a.ps.reach(a.at + len(a.code) - 4, COOKIE_CHECK)


def _writer(ps: PatchSet, key_at: int) -> bytes:
    a = _new_asm(ps)
    _frame_in(a)
    a.raw("31DB")                                                             # xor ebx,ebx
    a.label("loop")
    a.raw("418B849D" + struct.pack("<I", BLOCK_AT).hex())                     # mov eax,[r13+rbx*4+BLOCK_AT]   (r13 = the player)
    a.raw("85C0")
    a.jcc_near(0x84, "next")                                                  # jz next
    a.raw("4C63E0")                                                           # movsxd r12,eax
    a.raw("B918000000")
    a.call(ALLOC)
    a.raw("4889C7 4889442440")                                                # mov rdi,rax; mov [rsp+0x40],rax
    a.lea_text("488D05", INT_NODE_VTABLE)                                     # lea rax,[rip+int vtable]
    a.raw("488907 4C896710 C7470802000000")                                   # [rdi]=rax; [rdi+0x10]=r12; dword [rdi+8]=2
    a.raw("B910000000")
    a.call(ALLOC)
    a.raw("4889C6 4889442440 488938 C7400801000000")                          # mov rsi,rax; mov [rsp+0x40],rax; [rax]=rdi; dword [rax+8]=1
    _key(a, key_at)
    a.raw("488D542420 4C89F9")                                                # lea rdx,[rsp+0x20]; mov rcx,r15   (r15 = the dictionary)
    a.call(DICT_INSERT)
    a.raw("4989C4 4889C1")                                                    # mov r12,rax (the slot); mov rcx,rax
    a.call(RELEASE)
    a.raw("49893424 FF4608")                                                  # mov [r12],rsi; inc dword [rsi+8]
    a.raw("488D4C2420")
    a.call(STRING_FREE)
    a.raw("488D4C2440")
    a.call(RELEASE)                                                           # release the local holder (the reference count goes back to 1)
    a.label("next")
    a.raw("FFC3 83FB" + f"{COUNT:02X}")                                       # inc ebx; cmp ebx,COUNT
    a.jcc_near(0x82, "loop")                                                  # jb loop
    _frame_out(a)
    return a.finish()


def _reader(ps: PatchSet, key_at: int) -> bytes:
    a = _new_asm(ps)
    _frame_in(a)
    a.raw("31DB")
    a.label("loop")
    _key(a, key_at)
    a.raw("498B07 488B08 4883C110 488D542420")                                # rax=[r15]; rcx=[rax]+0x10; rdx=&key   (r15 = a reference to the dictionary)
    a.call(DICT_INDEX)
    a.raw("4885C0")
    a.jcc_near(0x84, "skip")
    a.raw("488B08 4885C9")
    a.jcc_near(0x84, "skip")
    a.raw("488B01 4885C0")
    a.jcc_near(0x84, "skip")
    a.raw("837808 02")                                                        # cmp dword [rax+8],2
    a.jcc_near(0x85, "skip")
    a.raw("8B4010")                                                           # mov eax,[rax+0x10]
    a.raw("4189849E" + struct.pack("<I", BLOCK_AT).hex())                     # mov [r14+rbx*4+BLOCK_AT],eax   (r14 = the parsed player)
    a.label("skip")
    a.raw("488D4C2420")
    a.call(STRING_FREE)
    a.raw("FFC3 83FB" + f"{COUNT:02X}")
    a.jcc_near(0x82, "loop")
    _frame_out(a)
    return a.finish()


def apply_stash_persistence(ps: PatchSet) -> None:
    """Add the writer and reader hooks to `ps` (a vanilla-exe patch set; needs the writable section)."""
    ps.writable = True
    key_at = ps.place(KEY, align=4)
    cookie_old = lambda va: bytes.fromhex("E8") + struct.pack("<i", COOKIE_CHECK - (va + 5))
    for hook, build in ((WRITER_TAIL, _writer), (READER_TAIL, _reader)):
        at = ps.next_at()
        code = build(ps, key_at)
        assert ps.place(code) == at
        ps.call(hook, cookie_old(hook), at)
