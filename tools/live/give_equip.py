"""Call the game's own "give" routine (0x1401F0250) on a player of the RUNNING game, as a shop purchase or a pickup would.

usage: python give_equip.py <pid> PLAYER TYPE ID      TYPE 1 weapon, 2 shield, 3 accessory (4 the +0xC1 byte, 5 a bag item, 6/7 magic slots, 8 a spell)
       python give_equip.py <pid> clear                zero the stash bitmaps of all four players
       python give_equip.py <pid> show                 each human player's worn ids and the equipment stash bitmaps (needs the equip_stash exe)
Runs the routine on a short-lived thread of the game (a stub is written to a fresh page and called with player, (TYPE << 8) | ID, 0, &flags), so
the equipment stash hook (dokapon_rando/equip_stash.py) sees it exactly like a real grant. Use it while the board is idle (your own turn banner or
the command ring), never during a fight or a menu transition. Written 2026-12-15 to test the capture without walking to a weapon shop.
"""
import ctypes
import ctypes.wintypes as wt
import struct
import sys
import time

pid, action = sys.argv[1], sys.argv[2]
rest = [int(a, 0) for a in sys.argv[2:] if a not in ("show", "clear")]
sys.argv = ["players.py", pid, "dump"]
exec(open(__file__.rsplit("give_equip.py", 1)[0] + "players.py", encoding="utf-8").read().split("cal = calendar()")[0])
b = find_base()
GIVE_RVA = 0x1F0250
BLOCK_AT = 0x338


def stash(n):
    d = struct.unpack("<11I", read(player_addr(b, n) + BLOCK_AT, 44))
    out = []
    for kind, lo, hi in (("weapons", 0, 3), ("shields", 3, 5), ("accessories", 5, 7), ("attack magic", 7, 8), ("defense magic", 8, 9), ("skills", 9, 11)):
        bits = [i * 32 + k for i, w in enumerate(d[lo:hi]) for k in range(32) if w >> k & 1]
        out.append(f"{kind} {bits}")
    return "; ".join(out)


def show():
    for n in range(4):
        ctrl = struct.unpack("<I", read(player_addr(b, n) + 0x70, 4))[0]
        if ctrl:
            continue
        w, s, a, _, om, dm = read(player_addr(b, n) + 0xBE, 6)
        cls = struct.unpack("<I", read(player_addr(b, n) + 0x64, 4))[0]
        skill = read(player_addr(b, n) + 0x7E + 6 * cls, 1)[0]
        print(f"player {n}: worn weapon {w:#04x} shield {s:#04x} accessory {a:#04x} magic {om:#04x}/{dm:#04x} class {cls} skill {skill} | stash {stash(n)}")


if action == "show":
    show()
    raise SystemExit
if action == "clear":
    for n in range(4):
        write(player_addr(b, n) + BLOCK_AT, bytes(44))
    show()
    raise SystemExit

player, typ, ident = rest
k = ctypes.WinDLL("kernel32", use_last_error=True)
k.OpenProcess.restype = wt.HANDLE
k.VirtualAllocEx.restype = ctypes.c_void_p
k.VirtualAllocEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_size_t, wt.DWORD, wt.DWORD]
k.WriteProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
k.CreateRemoteThread.restype = wt.HANDLE
k.CreateRemoteThread.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_void_p, wt.DWORD, ctypes.c_void_p]
k.WaitForSingleObject.argtypes = [wt.HANDLE, wt.DWORD]
k.VirtualFreeEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_size_t, wt.DWORD]
h = k.OpenProcess(0x1F0FFF, False, int(pid))
func = exe_base() + GIVE_RVA
stub = (bytes.fromhex("4883EC38")                                   # sub rsp,0x38
        + bytes.fromhex("48B9") + struct.pack("<Q", player_addr(b, player))       # mov rcx, player
        + bytes.fromhex("BA") + struct.pack("<I", (typ << 8) | ident)             # mov edx, what
        + bytes.fromhex("4531C0")                                                # xor r8d, r8d
        + bytes.fromhex("4C8D4C2420 41C70100000000".replace(" ", ""))            # lea r9,[rsp+0x20]; mov dword [r9],0
        + bytes.fromhex("48B8") + struct.pack("<Q", func)                         # mov rax, func
        + bytes.fromhex("FFD0 4883C438 31C0 C3".replace(" ", "")))               # call rax; add rsp,0x38; xor eax,eax; ret
page = k.VirtualAllocEx(h, None, 0x1000, 0x3000, 0x40)
n = ctypes.c_size_t()
assert k.WriteProcessMemory(h, page, stub, len(stub), ctypes.byref(n))
before = read(player_addr(b, player) + 0xBE, 3)
t = k.CreateRemoteThread(h, None, 0, page, None, 0, None)
assert t, ctypes.get_last_error()
r = k.WaitForSingleObject(t, 5000)
k.VirtualFreeEx(h, page, 0, 0x8000)
time.sleep(0.2)
after = read(player_addr(b, player) + 0xBE, 3)
print(f"wait result {r}; worn before {before.hex()} after {after.hex()}")
show()
