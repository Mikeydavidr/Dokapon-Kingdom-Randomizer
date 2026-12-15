"""Dump the game's class structs (the per-class, per-gender records the job code reads) from the RUNNING game.

usage: python classdump.py <pid> [OUT.bin]
Found 2026-12-15 (see docs/randomizer-design.md, "Skill tree"): for a human player the function at 0x1401F0650 returns
`[exe global RVA 0x8A8408] + 0x6070 + (gender + 2 * class) * 0x7B8` (gender = player+0x60, class = player+0x64); byte +0x6F7 of that struct is the number
of wins one job level needs. Writes 24 structs (12 classes x 2 genders) back to back to OUT.bin and prints each one's name and a few fields.
"""
import ctypes
import ctypes.wintypes as wt
import struct
import sys

pid = int(sys.argv[1])
k = ctypes.WinDLL("kernel32", use_last_error=True)
psapi = ctypes.WinDLL("psapi", use_last_error=True)
k.OpenProcess.restype = wt.HANDLE
k.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
psapi.EnumProcessModules.argtypes = [wt.HANDLE, ctypes.POINTER(wt.HMODULE), wt.DWORD, ctypes.POINTER(wt.DWORD)]
h = k.OpenProcess(0x0410, False, pid)
mods = (wt.HMODULE * 1)()
need = wt.DWORD()
psapi.EnumProcessModules(h, mods, ctypes.sizeof(mods), ctypes.byref(need))


def read(addr: int, size: int) -> bytes:
    buf = ctypes.create_string_buffer(size)
    n = ctypes.c_size_t()
    k.ReadProcessMemory(h, ctypes.c_void_p(addr), buf, size, ctypes.byref(n))
    return buf.raw[:n.value]


state = struct.unpack("<Q", read(mods[0] + 0x8A8408, 8))[0]
STRIDE = 0x7B8
blob = read(state + 0x6070, 24 * STRIDE)
if len(blob) < 24 * STRIDE:
    raise SystemExit("could not read all 24 structs")
for i in range(24):
    s = blob[i * STRIDE:(i + 1) * STRIDE]
    print(f"class {i // 2} gender {i % 2}: name {s[:16].split(b'\0')[0].decode(errors='replace')!r}  +0x6F7={s[0x6F7]}")
if len(sys.argv) > 2:
    open(sys.argv[2], "wb").write(blob)
    print("wrote", sys.argv[2])
