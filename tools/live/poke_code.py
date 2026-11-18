"""Write bytes into the exe's code in the RUNNING game (live patch, lost on exit).

usage: python poke_code.py <pid> VA HEXBYTES      e.g. python poke_code.py 1234 0x14017883F 65   (Sun Shield's proc roll "cmp cx, 0xc" -> 0x65: always procs)
Shield proc odds are the imm8 of a `cmp cx, imm8` (the roll is 0..100): Sun 0x14017883C+3 (0x0C = 12%), Binder 0x140178983+3 (0x19 = 25%), Mirror 0x140178A57,
Metal Guard 0x1401789EB, Dokapon 0x1401788B0, Cursed 0x140178795 (see dokapon_rando/shield_effects.py). The page is made writable for the write and restored.
"""
import ctypes
import ctypes.wintypes as wt
import sys

pid, va, data = int(sys.argv[1]), int(sys.argv[2], 0), bytes.fromhex(sys.argv[3])
k = ctypes.WinDLL("kernel32", use_last_error=True)
psapi = ctypes.WinDLL("psapi", use_last_error=True)
k.OpenProcess.restype = wt.HANDLE
k.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
k.WriteProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
k.VirtualProtectEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_size_t, wt.DWORD, ctypes.POINTER(wt.DWORD)]
psapi.EnumProcessModules.argtypes = [wt.HANDLE, ctypes.POINTER(wt.HMODULE), wt.DWORD, ctypes.POINTER(wt.DWORD)]
h = k.OpenProcess(0x0438 | 0x0008, False, pid)
mods = (wt.HMODULE * 1)()
psapi.EnumProcessModules(h, mods, ctypes.sizeof(mods), ctypes.byref(wt.DWORD()))
addr = mods[0] + (va - 0x140000000)


def read(n):
    b = ctypes.create_string_buffer(n)
    c = ctypes.c_size_t()
    k.ReadProcessMemory(h, ctypes.c_void_p(addr), b, n, ctypes.byref(c))
    return b.raw[:c.value]


old = read(len(data))
prot = wt.DWORD()
k.VirtualProtectEx(h, ctypes.c_void_p(addr), len(data), 0x40, ctypes.byref(prot))
ok = k.WriteProcessMemory(h, ctypes.c_void_p(addr), data, len(data), ctypes.byref(ctypes.c_size_t()))
k.VirtualProtectEx(h, ctypes.c_void_p(addr), len(data), prot.value, ctypes.byref(wt.DWORD()))
print(f"{va:#x}: {old.hex(' ')} -> {read(len(data)).hex(' ')} ({'ok' if ok else 'failed'})")
