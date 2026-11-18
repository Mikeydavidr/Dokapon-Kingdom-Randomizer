"""Snapshot and diff the game-state block (B .. B + SIZE) of the RUNNING game, to find which bytes an in-game action changes.

usage: python snap.py <pid> saveimg NAME                  same, for the exe's own WRITABLE sections (.data/.bss: the game's global variables); offsets are RVAs
       python snap.py <pid> diffimg A B                     diff two image snapshots; add --noise X Y (two idle snapshots) to ignore what changes by itself
       python snap.py <pid> save NAME              write snap_NAME.bin next to this script (B-relative bytes)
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


def save_image(pid: int, name: str) -> None:
    import struct
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    k.OpenProcess.restype = wt.HANDLE
    k.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
    psapi.EnumProcessModules.argtypes = [wt.HANDLE, ctypes.POINTER(wt.HMODULE), wt.DWORD, ctypes.POINTER(wt.DWORD)]
    h = k.OpenProcess(0x0410, False, pid)
    if not h:
        raise SystemExit(f"cannot open process {pid}")

    def read(addr: int, size: int) -> bytes:
        buf = ctypes.create_string_buffer(size)
        n = ctypes.c_size_t()
        k.ReadProcessMemory(h, ctypes.c_void_p(addr), buf, size, ctypes.byref(n))
        return buf.raw[:n.value]

    mods = (wt.HMODULE * 1)()
    need = wt.DWORD()
    psapi.EnumProcessModules(h, mods, ctypes.sizeof(mods), ctypes.byref(need))
    base = mods[0]
    hdr = read(base, 0x1000)
    pe = struct.unpack_from("<I", hdr, 0x3C)[0]
    nsec = struct.unpack_from("<H", hdr, pe + 6)[0]
    opt = struct.unpack_from("<H", hdr, pe + 20)[0]
    out = bytearray()
    parts = []
    for i in range(nsec):
        o = pe + 24 + opt + 40 * i
        vsize, rva = struct.unpack_from("<II", hdr, o + 8)
        chars = struct.unpack_from("<I", hdr, o + 36)[0]
        if chars & 0x80000000 and not chars & 0x20000000:           # writable, not code
            data = read(base + rva, vsize)
            parts.append((rva, len(data)))
            out += data
    head = struct.pack("<I", len(parts)) + b"".join(struct.pack("<II", r, n) for r, n in parts)
    snap_path(name).write_bytes(head + bytes(out))
    print(f"exe base {base:#x}; {len(parts)} writable sections, {sum(n for _, n in parts):#x} bytes saved to {snap_path(name).name}")


def diff_image(a: str, b: str, ignore: list[tuple[int, int]]) -> None:
    import struct

    def load(name):
        d = snap_path(name).read_bytes()
        n = struct.unpack_from("<I", d, 0)[0]
        parts = [struct.unpack_from("<II", d, 4 + 8 * i) for i in range(n)]
        at, out = 4 + 8 * n, {}
        for rva, size in parts:
            out[rva] = d[at:at + size]
            at += size
        return out
    da, db = load(a), load(b)
    total = 0
    for rva, x in da.items():
        y = db.get(rva, b"")
        i, n = 0, min(len(x), len(y))
        while i < n:
            if x[i] != y[i] and not any(lo <= rva + i < hi for lo, hi in ignore):
                j = last = i
                while j < n and j - last <= 4:
                    if x[j] != y[j]:
                        last = j
                    j += 1
                total += 1
                print(f"RVA {rva + i:#09x}..{rva + last + 1:#09x}  {x[i:last + 1].hex(' ')[:48]}  ->  {y[i:last + 1].hex(' ')[:48]}")
                i = last + 1
            else:
                i += 1
    print(f"{total} ranges differ")


if __name__ == "__main__":
    if len(sys.argv) >= 4 and sys.argv[2] == "saveimg":
        save_image(int(sys.argv[1]), sys.argv[3])
    elif len(sys.argv) >= 5 and sys.argv[2] == "diffimg":
        ignore = []
        if "--noise" in sys.argv:                                       # two snapshots taken with nothing happening: what changed there is ignored (+-32 bytes)
            import io
            from contextlib import redirect_stdout
            x, y = sys.argv[sys.argv.index("--noise") + 1:sys.argv.index("--noise") + 3]
            buf = io.StringIO()
            with redirect_stdout(buf):
                diff_image(x, y, [])
            for line in buf.getvalue().splitlines():
                if line.startswith("RVA"):
                    lo, hi = (int(t, 16) for t in line.split()[1].split(".."))
                    ignore.append((lo - 32, hi + 32))
        diff_image(sys.argv[3], sys.argv[4], ignore)
    elif len(sys.argv) >= 4 and sys.argv[2] == "save":
        save(int(sys.argv[1]), sys.argv[3])
    elif len(sys.argv) >= 5 and sys.argv[2] == "diff":
        diff(sys.argv[3], sys.argv[4])
    else:
        raise SystemExit(__doc__)
