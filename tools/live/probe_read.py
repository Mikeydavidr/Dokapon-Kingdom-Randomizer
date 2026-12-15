"""Read the data block of the save-loader read probe (dokapon_rando/save_probe.py) from the RUNNING game.

usage: python probe_read.py <pid>
Finds the marker DKSTASHPROBE in the game's memory and prints, per probed key, what the loader's dictionary returned:
type (2 = int, 3 = double, 0xFFFFFFFF = nothing found), stage (1 key built, 2 lookup returned, 3 a value node exists), the value, and how often the hook ran.
"""
import ctypes
import ctypes.wintypes as wt
import struct
import sys

pid = int(sys.argv[1])
k = ctypes.WinDLL("kernel32", use_last_error=True)
k.OpenProcess.restype = wt.HANDLE
k.VirtualQueryEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t]
k.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]


class MBI(ctypes.Structure):
    _fields_ = [("Base", ctypes.c_void_p), ("AllocBase", ctypes.c_void_p), ("AllocProt", wt.DWORD), ("pad", wt.DWORD), ("Size", ctypes.c_size_t),
                ("State", wt.DWORD), ("Protect", wt.DWORD), ("Type", wt.DWORD), ("pad2", wt.DWORD)]


h = k.OpenProcess(0x0410, False, pid)
a, mbi, MARK = 0, MBI(), b"DKSTASHPROBE\0\0\0\0"
found = False
while a < 0x7FFFFFFFFFFF and k.VirtualQueryEx(h, ctypes.c_void_p(a), ctypes.byref(mbi), ctypes.sizeof(mbi)):
    if mbi.State == 0x1000 and mbi.Type == 0x1000000 and mbi.Size < 1 << 30:        # an image section
        buf, n = ctypes.create_string_buffer(mbi.Size), ctypes.c_size_t()
        if k.ReadProcessMemory(h, ctypes.c_void_p(mbi.Base), buf, mbi.Size, ctypes.byref(n)):
            i = buf.raw[:n.value].find(MARK)
            if i >= 0:
                found = True
                print(f"marker at {mbi.Base + i:#x}")
                counter = struct.unpack_from("<I", buf.raw, i + 16)[0]
                print(f"  hook ran {counter} times; the last calls (player struct pointer, gold):")
                for c in range(max(0, counter - 24), counter):
                    r14, gold = struct.unpack_from("<QI", buf.raw, i + 32 + 16 * (c % 128))
                    print(f"    #{c:3d} {r14:#x} gold {gold}")
                for slot, name in enumerate(("mGold", "mStashT")):
                    typ, stage, val, calls = struct.unpack_from("<IIQI", buf.raw, i + 32 + 128 * 16 + 32 * slot)
                    print(f"  {name:8s} type {typ:#x} stage {stage} value {val} calls {calls}")
    a = (mbi.Base or 0) + mbi.Size
    if a <= (mbi.Base or 0):
        break
if not found:
    print("marker not found (is the probe exe running?)")
