"""Read the game's UI-state ints from the RUNNING game (candidates found by diffing the exe's global data between screens).

usage: python ui_state.py <pid>
Prints the two small ints at exe RVA 0x8A8A7C and 0x8A8A94. Seen so far on the Player 2 command menu: 2 and 6; after pressing I (the View Space / Speed Up / Map
menu): 4 and 7; back on the command menu again: 2 and 6. They are candidates, not a verified state machine; see docs/randomizer-design.md (test harness).
"""
import ctypes
import ctypes.wintypes as wt
import struct
import sys

RVAS = (0x8A8A7C, 0x8A8A94)
k = ctypes.WinDLL("kernel32", use_last_error=True)
psapi = ctypes.WinDLL("psapi", use_last_error=True)
k.OpenProcess.restype = wt.HANDLE
k.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
psapi.EnumProcessModules.argtypes = [wt.HANDLE, ctypes.POINTER(wt.HMODULE), wt.DWORD, ctypes.POINTER(wt.DWORD)]


def read_ui(pid: int) -> tuple[int, ...]:
    h = k.OpenProcess(0x0410, False, pid)
    if not h:
        raise SystemExit(f"cannot open process {pid}")
    mods = (wt.HMODULE * 1)()
    need = wt.DWORD()
    psapi.EnumProcessModules(h, mods, ctypes.sizeof(mods), ctypes.byref(need))
    out = []
    for rva in RVAS:
        buf = ctypes.create_string_buffer(4)
        n = ctypes.c_size_t()
        k.ReadProcessMemory(h, ctypes.c_void_p(mods[0] + rva), buf, 4, ctypes.byref(n))
        out.append(struct.unpack("<i", buf.raw)[0])
    return tuple(out)


if __name__ == "__main__":
    print(*read_ui(int(sys.argv[1])))
