"""Where the players stand on the board, teleport them, and end a walk early, in the RUNNING game (no reinstall).

usage: python board.py <pid> where                      every human player's space index and the space's kind and position
       python board.py <pid> goto PLAYER SPACE          write a player's space (PLAYER 0-based, SPACE the board index); takes effect at the next turn start / fight
       python board.py <pid> land                       after at least one step of a walk: end the walk on the space you stand on (a plain space starts a monster fight)

Found 2026-12-15 (see docs/randomizer-design.md, "Board position"):
- A player's board position is the u16 at player struct +0x3E (struct at B + 0x24A0 + n * 0x508): the index of the space record (the 192-byte
  per-space records, index u16 at record +0x12, x/y/z floats at +0x00, kind at +0x18). Empty slots hold 0xFFFF. The game writes it when a walk
  ends (code at RVA 0x266E75: `mov rax,[rdi+0x140]; movzx ecx,word [rax+0x12]; mov [r14+0x3e],cx`). Writing it moves the piece at the next turn
  start and picks the battle terrain, so `goto` is a real teleport. It does not trigger a landing.
- The exe global at RVA 0x8A81C0 is a pointer into one space record (the turn's starting space, not the walking piece).
- While a walk is in progress a small struct sits in the heap: u32 total, u32 start space, u32 steps done, 4 bytes pad, then the pointers of the
  records walked so far (start first). Setting total = steps done makes the game ask "Move to this space?" at once. Setting steps done past the
  steps really taken crashes the game (the landing code reads a null record pointer). `land` does the safe one.
"""
import argparse
import ctypes
import ctypes.wintypes as wt
import struct

ap = argparse.ArgumentParser()
ap.add_argument("pid", type=int)
ap.add_argument("action", choices=["where", "goto", "land"])
ap.add_argument("a", nargs="?", type=lambda s: int(s, 0))
ap.add_argument("b", nargs="?", type=lambda s: int(s, 0))
args = ap.parse_args()

PLAYERS, STRIDE, POS = 0x24A0, 0x508, 0x3E
RVA_CURRENT_SPACE = 0x8A81C0
NAME_AT = 0x31A80 + 0x150 + 0x14
RECORD, RECORDS = 192, 337
k = ctypes.WinDLL("kernel32", use_last_error=True)
psapi = ctypes.WinDLL("psapi", use_last_error=True)
k.OpenProcess.restype = wt.HANDLE
k.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
k.WriteProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
k.VirtualQueryEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t]
psapi.EnumProcessModules.argtypes = [wt.HANDLE, ctypes.POINTER(wt.HMODULE), wt.DWORD, ctypes.POINTER(wt.DWORD)]


class MBI(ctypes.Structure):
    _fields_ = [("Base", ctypes.c_void_p), ("AllocBase", ctypes.c_void_p), ("AllocProt", wt.DWORD), ("pad", wt.DWORD), ("Size", ctypes.c_size_t),
                ("State", wt.DWORD), ("Protect", wt.DWORD), ("Type", wt.DWORD), ("pad2", wt.DWORD)]


h = k.OpenProcess(0x0438 if args.action != "where" else 0x0410, False, args.pid)
if not h:
    raise SystemExit(f"cannot open process {args.pid}")
mods, need = (wt.HMODULE * 1)(), wt.DWORD()
psapi.EnumProcessModules(h, mods, ctypes.sizeof(mods), ctypes.byref(need))
base = mods[0]


def read(addr: int, size: int) -> bytes:
    buf = ctypes.create_string_buffer(size)
    n = ctypes.c_size_t()
    k.ReadProcessMemory(h, ctypes.c_void_p(addr), buf, size, ctypes.byref(n))
    return buf.raw[:n.value]


def write(addr: int, data: bytes) -> None:
    n = ctypes.c_size_t()
    if not k.WriteProcessMemory(h, ctypes.c_void_p(addr), data, len(data), ctypes.byref(n)):
        raise SystemExit(f"write at {addr:#x} failed: {ctypes.get_last_error()}")


def regions():
    a, mbi = 0, MBI()
    while a < 0x7FFFFFFFFFFF and k.VirtualQueryEx(h, ctypes.c_void_p(a), ctypes.byref(mbi), ctypes.sizeof(mbi)):
        b, s = mbi.Base or 0, mbi.Size
        if mbi.State == 0x1000 and not (mbi.Protect & 0x101) and mbi.Protect & 0x44 and s < 1 << 30:
            yield b, s
        a = b + s
        if a <= b:
            break


def state_block() -> int:
    """B: the game-state block, found by the Wooden Shield's name (the anchor players.py uses)."""
    needle, a, mbi = b"Wooden Shield\0", 0, MBI()
    while a < 0x7FFFFFFFFFFF and k.VirtualQueryEx(h, ctypes.c_void_p(a), ctypes.byref(mbi), ctypes.sizeof(mbi)):
        b, size = mbi.Base or 0, mbi.Size
        if mbi.State == 0x1000 and mbi.Protect in (0x04, 0x40) and mbi.Type != 0x1000000 and size < 1 << 30:
            d, i = read(b, size), -1
            while (i := d.find(needle, i + 1)) >= 0:
                if i >= NAME_AT and read(b + i - NAME_AT + 0x31A80 + 0x150 + 0x148, 1) == b"\x01":
                    return b + i - NAME_AT
        a = b + size
        if a <= b:
            break
    raise SystemExit("game state not found: is a board loaded?")


def space_array() -> int:
    p = struct.unpack("<Q", read(base + RVA_CURRENT_SPACE, 8))[0]
    index = struct.unpack("<H", read(p + 0x12, 2))[0]
    return p - RECORD * index


B = state_block()
if args.action == "where":
    arr = space_array()
    for n in range(4):
        pos = struct.unpack("<H", read(B + PLAYERS + n * STRIDE + POS, 2))[0]
        if pos == 0xFFFF:
            continue
        rec = read(arr + RECORD * pos, RECORD)
        x, y, z = struct.unpack("<3f", rec[:12])
        print(f"player {n}: space {pos}  kind {rec[0x18]:#04x} skin {rec[0x1A]:#04x} param {rec[0x14:0x18].hex()}  at ({x:.1f}, {y:.1f}, {z:.1f})")
elif args.action == "goto":
    if args.a is None or args.b is None:
        raise SystemExit("goto needs PLAYER and SPACE")
    write(B + PLAYERS + args.a * STRIDE + POS, struct.pack("<H", args.b))
    print(f"player {args.a} space -> {args.b}")
else:
    arr = space_array()
    # u32 total, u32 start, u32 done, u32 pad + u32 pad, then record pointers (the start space's first); the words before it are 0x3C, <varies>, <varies>
    found = []
    for b, size in regions():
        data = read(b, size)
        for i in range(12, len(data) - 28, 4):
            total, start, done = struct.unpack_from("<3I", data, i)
            if not (1 <= done < total <= 40 and start < RECORDS):
                continue
            if data[i - 12:i - 8] != b"\x3c\x00\x00\x00":
                continue
            if struct.unpack_from("<Q", data, i + 20)[0] == arr + RECORD * start:
                found.append((b + i, total, start, done))
    if len(found) != 1:
        raise SystemExit(f"expected one walk in progress, found {len(found)} {[(hex(a), t, s, d) for a, t, s, d in found]} (take at least one step first)")
    at, total, start, done = found[0]
    write(at, struct.pack("<I", done))
    print(f"walk at {at:#x}: total {total} -> {done} (start space {start})")
