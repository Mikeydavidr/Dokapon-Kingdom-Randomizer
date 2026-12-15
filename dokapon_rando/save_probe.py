"""Experiment: a hook in the save LOADER that reads extra keys from a player's save record (the first step toward a stash that is saved with the game).

What the loader looks like (docs/randomizer-design.md, "Player struct, by save key"): for each player it reads int fields by name from a dictionary
(`r15` = a shared pointer to the player's dict, `r14` = the player struct). The int read is always the same shape:
    std::string key (SSO, 32 bytes) built by 0x14002DCD0(&key, "name", len)
    slot = 0x140030970([[r15] + 0x10], &key)          (the dictionary's operator[]: a pointer to a pointer to the value node)
    node = [[slot]]; type = [node+8] (2 = int, 3 = double); value = [node+0x10]
    key destroyed with 0x14002DC70(&key)
The hook replaces the `mov [r14+0x1FC], eax` (the mGold store, 7 bytes, at 0x1400AC10B) with a call into the new section. The routine does the store, then
runs the same read for two keys and records what it found in a data block in the section (type, how far the lookup got, the value, a call counter):
  * "mGold"   - a key every save has: proves the routine really reads the dictionary (expect type 2 and the player's gold)
  * "mStashT" - a key no save has: shows what the loader's dictionary does for a missing key (a crash, a null node, or a default)
The data block starts with the marker DKSTASHPROBE so it can be found in the running game's memory (tools/live/probe_read.py).
"""
import struct

from .patcher import PatchSet

HOOK = 0x1400AC10B                                         # mov dword [r14+0x1fc], eax    (the mGold store)
HOOK_OLD = bytes.fromhex("41 89 86 FC 01 00 00")
TAIL_HOOK, COOKIE_CHECK = 0x1400ACF2D, 0x1403F5710           # `call 0x1403F5710` just before the reader's epilogue (rcx = the cookie to compare)
STRING_ASSIGN = 0x14002DCD0                                # (string*, const char*, length)
DICT_INDEX = 0x140030970                                   # (map*, key string*) -> pointer to the value slot
STRING_FREE = 0x14002DC70
MARKER = b"DKSTASHPROBE\0\0\0\0"
SLOT = 32                                                  # data block: marker (16), counter (16), a ring of RING entries (r14, gold), then one 32-byte slot per key
RING = 128                                                 # the ring remembers the last 128 calls: (player struct pointer r14 u64, gold u32, pad u32)
SLOTS_AT = 16 + 16 + RING * 16
KEYS = (b"mGold", b"mStashT")
CARRY_SPOTS = (0x270, 0x340, 0x400, 0x220, 0x4E0)          # candidate free spots in the player struct (zero in every player seen); marker = 0x5A7A5B00 + index
CARRY_MARK = 0x5A7A5B00


class _Asm:
    """Just enough x86-64 to write the routine: bytes plus labels, rip-relative references into the section, and calls out to .text."""

    def __init__(self, ps: PatchSet, at: int) -> None:
        self.ps, self.at, self.code = ps, at, bytearray()
        self.labels: dict[str, int] = {}
        self.jumps: list[tuple[int, str]] = []

    def raw(self, hexs: str) -> None:
        self.code += bytes.fromhex(hexs)

    def rip(self, opcode: str, section_target: int, imm: bytes = b"") -> None:
        """`opcode` + rel32 to an offset in the section + an immediate (rip is the end of the whole instruction)."""
        self.code += bytes.fromhex(opcode)
        end = self.at + len(self.code) + 4 + len(imm)
        self.code += struct.pack("<i", section_target - end) + imm

    def call(self, target_va: int) -> None:
        self.code += b"\xE8" + bytes(4)
        self.ps.reach(self.at + len(self.code) - 4, target_va)

    def jz(self, label: str) -> None:
        self.code += b"\x74\x00"
        self.jumps.append((len(self.code) - 1, label))

    def jne(self, label: str) -> None:
        self.code += b"\x75\x00"
        self.jumps.append((len(self.code) - 1, label))

    def label(self, name: str) -> None:
        self.labels[name] = len(self.code)

    def finish(self) -> bytes:
        for pos, name in self.jumps:
            rel = self.labels[name] - (pos + 1)
            assert 0 <= rel < 128, (name, rel)
            self.code[pos] = rel
        return bytes(self.code)


def _read_key(a: _Asm, key_at: int, key_len: int, slot_at: int) -> None:
    a.raw("31DB 48895C2420 48895C2430 48C7442438 0F000000")    # key string: empty, SSO capacity 15
    a.raw("488D4C2420")                                                                        # lea rcx, [rsp+0x20]
    a.rip("488D15", key_at)                                                                    # lea rdx, [rip + key]
    a.raw("41B8" + struct.pack("<I", key_len).hex())                                           # mov r8d, len
    a.call(STRING_ASSIGN)
    a.rip("C705", slot_at, struct.pack("<I", 0xFFFFFFFF))                                      # type = -1 (nothing found)
    a.rip("48C705", slot_at + 8, struct.pack("<I", 0))                                         # value = 0
    a.rip("C705", slot_at + 4, struct.pack("<I", 1))                                           # stage 1: key built
    a.raw("498B07 488B08 4883C110 488D542420")                                                 # rax=[r15]; rcx=[rax]+0x10; rdx=&key
    a.call(DICT_INDEX)
    a.rip("C705", slot_at + 4, struct.pack("<I", 2))                                           # stage 2: the lookup returned
    a.raw("4885C0")
    a.jz("done" + str(slot_at))
    a.raw("488B08 4885C9")                                                                     # rcx = [rax]
    a.jz("done" + str(slot_at))
    a.raw("488B01 4885C0")                                                                     # rax = [rcx] (the value node)
    a.jz("done" + str(slot_at))
    a.rip("C705", slot_at + 4, struct.pack("<I", 3))                                           # stage 3: a node exists
    a.raw("8B4808")                                                                            # ecx = type
    a.rip("890D", slot_at)                                                                     # [slot] = type
    a.raw("83F902")
    a.jne("done" + str(slot_at))
    a.raw("488B4010")                                                                          # rax = [rax+0x10]
    a.rip("488905", slot_at + 8)                                                               # [slot+8] = value
    a.label("done" + str(slot_at))
    a.rip("FF05", slot_at + 16)                                                                # calls += 1
    a.raw("488D4C2420")
    a.call(STRING_FREE)


def apply_reader_probe(ps: PatchSet) -> int:
    """Add the probe to `ps`; returns the section offset of the data block."""
    ps.writable = True
    key_at = {}
    for k in KEYS:
        key_at[k] = ps.place(k + b"\0", align=4)
    data_at = ps.place(MARKER + bytes(16 + RING * 16 + SLOT * len(KEYS)), align=16)
    a = _Asm(ps, ps.next_at())
    a.raw("418986FC010000")                                                                    # the original store
    a.raw("53 4883EC50")                                                                       # push rbx; sub rsp, 0x50 (shadow space + the key string)
    a.rip("8B1D", data_at + 16)                                                                # ebx = counter
    a.raw("89D9 83E17F C1E104")                                                                # ecx = (counter & 127) * 16
    a.rip("488D15", data_at + 32)                                                              # rdx = ring
    a.raw("4801CA 4C8932 894208")                                                              # add rdx, rcx; [rdx] = r14; [rdx+8] = eax (the gold)
    a.raw("FFC3")
    a.rip("891D", data_at + 16)                                                                # counter += 1
    for i, k in enumerate(KEYS):
        _read_key(a, key_at[k], len(k), data_at + SLOTS_AT + SLOT * i)
    a.raw("4883C450 5B C3")
    code = a.finish()
    at = ps.place(code)
    assert at == a.at
    # the fixups were registered with offsets computed from a.at, which is where the code was placed
    ps.call(HOOK, HOOK_OLD, at, bytes.fromhex("6690"))
    # the tail hook: the stack-cookie check at the end of the reader (every path reaches it), so the markers are written after every field was parsed
    tail = bytearray(b"\x51")                                                                   # push rcx (the cookie value)
    for i, spot in enumerate(CARRY_SPOTS):
        tail += bytes.fromhex("41C786") + struct.pack("<II", spot, CARRY_MARK + i)              # mov dword [r14+spot], marker
    tail += b"\x59\xE9" + bytes(4)                                                              # pop rcx; jmp cookie check (it returns to the reader's caller path as before)
    tail_at = ps.place(bytes(tail))
    ps.reach(tail_at + len(tail) - 4, COOKIE_CHECK)
    ps.call(TAIL_HOOK, bytes.fromhex("E8") + struct.pack("<i", COOKIE_CHECK - (TAIL_HOOK + 5)), tail_at)
    return data_at
