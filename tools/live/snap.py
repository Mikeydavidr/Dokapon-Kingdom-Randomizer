"""Snapshot and diff the game-state block (B .. B + SIZE) of the RUNNING game, to find which bytes an in-game action changes.

usage: python snap.py <pid> save NAME              write snap_NAME.bin next to this script (B-relative bytes)
       python snap.py <pid> diff A B [--min N]      list byte ranges that differ between snap_A.bin and snap_B.bin (no process needed; pid ignored)
Offsets are B-relative. Players are at 0x24A0 + n * 0x508, weapons 0x2B5C0, shields 0x31A80, accessories 0x35598. Take one snapshot right
before the action and one right after, and change nothing else in between (menus are fine, fights are noisy).
"""
import ctypes
import ctypes.wintypes as wt
import sys
from pathlib import Path

SIZE = 0xA0000
HERE = Path(__file__).resolve().parent
NAME_AT = 0x31A80 + 0x150 + 0x14


def snap_path(name: str) -> Path:
    return HERE / f"snap_{name}.bin"


def diff(a: str, b: str, min_gap: int = 4) -> None:
    da, db = snap_path(a).read_bytes(), snap_path(b).read_bytes()
    n = min(len(da), len(db))
    i, ranges = 0, []
    while i < n:
        if da[i] != db[i]:
            j = i
            last = i
            while j < n and j - last <= min_gap:
                if da[j] != db[j]:
                    last = j
                j += 1
            ranges.append((i, last + 1))
            i = last + 1
        else:
            i += 1
    for s, e in ranges:
        print(f"B+{s:#07x}..{e:#07x}  {da[s:e].hex(' ')}  ->  {db[s:e].hex(' ')}")
    print(f"{len(ranges)} ranges differ")


def save(pid: int, name: str) -> None:
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype = wt.HANDLE
    k.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
    k.VirtualQueryEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t]

    class MBI(ctypes.Structure):
        _fields_ = [("Base", ctypes.c_void_p), ("AllocBase", ctypes.c_void_p), ("AllocProt", wt.DWORD), ("pad", wt.DWORD), ("Size", ctypes.c_size_t),
                    ("State", wt.DWORD), ("Protect", wt.DWORD), ("Type", wt.DWORD), ("pad2", wt.DWORD)]

    h = k.OpenProcess(0x0410, False, pid)
    if not h:
        raise SystemExit(f"cannot open process {pid}")

    def read(addr: int, size: int) -> bytes:
        buf = ctypes.create_string_buffer(size)
        n = ctypes.c_size_t()
        k.ReadProcessMemory(h, ctypes.c_void_p(addr), buf, size, ctypes.byref(n))
        return buf.raw[:n.value]

    needle, a, mbi, base = b"Wooden Shield\0", 0, MBI(), None
    while base is None and a < 0x7FFFFFFFFFFF and k.VirtualQueryEx(h, ctypes.c_void_p(a), ctypes.byref(mbi), ctypes.sizeof(mbi)):
        b, size = mbi.Base or 0, mbi.Size
        if mbi.State == 0x1000 and mbi.Protect in (0x04, 0x40) and mbi.Type != 0x1000000 and size < 1 << 30:
            d, i = read(b, size), -1
            while (i := d.find(needle, i + 1)) >= 0:
                cand = b + i - NAME_AT
                if i >= NAME_AT and read(cand + 0x31A80 + 0x150 + 0x148, 1) == b"\x01":
                    base = cand
                    break
        a = b + size
        if a <= b:
            break
    if base is None:
        raise SystemExit("game state not found: is a board loaded?")
    data = read(base, SIZE)
    snap_path(name).write_bytes(data)
    print(f"B = {base:#x}; saved {len(data):#x} bytes to {snap_path(name).name}")


if __name__ == "__main__":
    if len(sys.argv) >= 4 and sys.argv[2] == "save":
        save(int(sys.argv[1]), sys.argv[3])
    elif len(sys.argv) >= 5 and sys.argv[2] == "diff":
        diff(sys.argv[3], sys.argv[4])
    else:
        raise SystemExit(__doc__)
