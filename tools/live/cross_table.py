"""Change an entry of the cross-kind helper's tables in the RUNNING game (see dokapon_rando/cross_kind.py; needs the cross-kind test exe).

usage: python cross_table.py <pid> weapon|accessory|shield ITEM_ID EFFECT_ID
       python cross_table.py <pid> attack-weapon|attack-shield|attack-accessory ITEM_ID CASE      (the attack hook's tables, dokapon_rando/attack_kind.py;
                                                          CASE is a weapon-effect case 0..21, or -1 for none; the mixed.py layout: defend helper first, then attack)
The tables live in the exe's added .dkmod section (read-only code pages), so the page is made writable for the write and restored. EFFECT_ID is a
shield-dispatcher effect id: 0 none, 15 Warrior, 20 Mirror, 21 Binder, 30 Metal Guard, 31 Sun, 32 Cursed, 36 Athena's, 38 Dark, 39 Dokapon.
"""
import ctypes
import ctypes.wintypes as wt
import struct
import sys

sys.path.insert(0, __file__.rsplit("tools", 1)[0])
from dokapon_rando import attack_kind as ak
from dokapon_rando import cross_kind as ck

pid, which, item, effect = int(sys.argv[1]), sys.argv[2], int(sys.argv[3], 0), int(sys.argv[4], 0)
k = ctypes.WinDLL("kernel32", use_last_error=True)
psapi = ctypes.WinDLL("psapi", use_last_error=True)
k.OpenProcess.restype = wt.HANDLE
k.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
k.WriteProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
k.VirtualProtectEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_size_t, wt.DWORD, ctypes.POINTER(wt.DWORD)]
psapi.EnumProcessModules.argtypes = [wt.HANDLE, ctypes.POINTER(wt.HMODULE), wt.DWORD, ctypes.POINTER(wt.DWORD)]
h = k.OpenProcess(0x0438 | 0x0008, False, pid)          # VM read/write/operation + query
mods = (wt.HMODULE * 1)()
need = wt.DWORD()
psapi.EnumProcessModules(h, mods, ctypes.sizeof(mods), ctypes.byref(need))
base = mods[0]


def read(a, n):
    b = ctypes.create_string_buffer(n)
    c = ctypes.c_size_t()
    k.ReadProcessMemory(h, ctypes.c_void_p(a), b, n, ctypes.byref(c))
    return b.raw[:c.value]


hdr = read(base, 0x400)
pe = struct.unpack_from("<I", hdr, 0x3C)[0]
nsec = struct.unpack_from("<H", hdr, pe + 6)[0]
opt = struct.unpack_from("<H", hdr, pe + 20)[0]
sec_rva = None
for i in range(nsec):
    o = pe + 24 + opt + 40 * i
    if hdr[o:o + 8].rstrip(b"\0") == b".dkmod":
        sec_rva = struct.unpack_from("<I", hdr, o + 12)[0]
if sec_rva is None:
    raise SystemExit("no .dkmod section: this is not the cross-kind test exe")
helper = ck.build_helper(ck.vanilla_shield_table(), bytes(ck.WEAPON_TABLE_SIZE), bytes(ck.ACCESSORY_TABLE_SIZE))
if which.startswith("attack-"):
    attack = ak.build_attack_helper(bytes(ck.WEAPON_TABLE_SIZE), bytes(ck.SHIELD_TABLE_SIZE), bytes(ck.ACCESSORY_TABLE_SIZE))
    start = (len(helper.blob) + 15) & ~15
    at = start + {"attack-weapon": attack.weapon_at, "attack-shield": attack.shield_at, "attack-accessory": attack.accessory_at}[which] + item
    effect = effect + 1 if effect >= 0 else 0
else:
    at = {"shield": helper.shield_at, "weapon": helper.weapon_at, "accessory": helper.accessory_at}[which] + item
addr = base + sec_rva + at
old = read(addr, 1)[0]
prot = wt.DWORD()
k.VirtualProtectEx(h, ctypes.c_void_p(addr), 1, 0x40, ctypes.byref(prot))             # PAGE_EXECUTE_READWRITE
n = ctypes.c_size_t()
ok = k.WriteProcessMemory(h, ctypes.c_void_p(addr), bytes([effect]), 1, ctypes.byref(n))
k.VirtualProtectEx(h, ctypes.c_void_p(addr), 1, prot.value, ctypes.byref(wt.DWORD()))
print(f"{which} table[{item}] {old} -> {read(addr, 1)[0]} ({'ok' if ok else 'write failed'}) at {addr:#x}")
