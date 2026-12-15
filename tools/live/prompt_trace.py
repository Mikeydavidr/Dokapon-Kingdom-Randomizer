"""Find the code that reads a piece of text (a prompt, a menu label) in the RUNNING game, and the chain of calls above it.

usage: python prompt_trace.py <pid> <seconds> "text to find" [--max N] [--out FILE]
Searches the game's memory for the text (ASCII), puts a hardware READ watchpoint on the first byte of up to 4 copies (the copies in the heap, not the
.rdata ones in the exe), attaches as a debugger for <seconds>, and for every hit prints the instruction after the read (exe-relative) and the return-address
candidates found on the stack (qwords that point into the exe's .text), nearest first. Detaches cleanly at the end; keep <seconds> short, each hit stops the game
for a moment. Written 2026-12-15 to find which code shows a prompt (see docs/randomizer-design.md, "Inventory research").
"""
import argparse
import collections
import ctypes
import ctypes.wintypes as wt
import struct
import sys
import time

ap = argparse.ArgumentParser()
ap.add_argument("pid", type=int)
ap.add_argument("seconds", type=float)
ap.add_argument("text")
ap.add_argument("--max", type=int, default=4)
ap.add_argument("--out", default=None)
opts = ap.parse_args()
pid = opts.pid

k = ctypes.WinDLL("kernel32", use_last_error=True)
psapi = ctypes.WinDLL("psapi", use_last_error=True)
k.OpenProcess.restype = wt.HANDLE
k.VirtualQueryEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t]
k.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
psapi.EnumProcessModules.argtypes = [wt.HANDLE, ctypes.POINTER(wt.HMODULE), wt.DWORD, ctypes.POINTER(wt.DWORD)]


class MBI(ctypes.Structure):
    _fields_ = [("Base", ctypes.c_void_p), ("AllocBase", ctypes.c_void_p), ("AllocProt", wt.DWORD), ("pad", wt.DWORD), ("Size", ctypes.c_size_t),
                ("State", wt.DWORD), ("Protect", wt.DWORD), ("Type", wt.DWORD), ("pad2", wt.DWORD)]


h = k.OpenProcess(0x0410, False, pid)
mods = (wt.HMODULE * 1)()
need = wt.DWORD()
psapi.EnumProcessModules(h, mods, ctypes.sizeof(mods), ctypes.byref(need))
exe = mods[0]
EXE_SIZE = 0x4B0000


def read(addr, size):
    buf = ctypes.create_string_buffer(size)
    n = ctypes.c_size_t()
    k.ReadProcessMemory(h, ctypes.c_void_p(addr), buf, size, ctypes.byref(n))
    return buf.raw[:n.value]


pat = opts.text.encode()
found = []
a, mbi = 0, MBI()
while a < 0x7FFFFFFFFFFF and k.VirtualQueryEx(h, ctypes.c_void_p(a), ctypes.byref(mbi), ctypes.sizeof(mbi)):
    if mbi.State == 0x1000 and mbi.Protect in (0x02, 0x04, 0x20, 0x40) and mbi.Size < (1 << 31) and not (exe <= mbi.Base < exe + 0x1000000):
        raw = read(mbi.Base, mbi.Size)
        i = raw.find(pat)
        while i >= 0:
            found.append(mbi.Base + i)
            i = raw.find(pat, i + 1)
    a = (mbi.Base or 0) + mbi.Size
if not found:
    raise SystemExit("text not found in the heap")
targets = [(f"text@{x:#x}", x) for x in found[:opts.max]]
print("watching " + ", ".join(f"{n}" for n, _ in targets), f"(of {len(found)} copies)", flush=True)

k.DebugActiveProcess.argtypes = [wt.DWORD]
k.OpenThread.restype = wt.HANDLE
k.GetThreadContext.argtypes = [wt.HANDLE, ctypes.c_void_p]
k.SetThreadContext.argtypes = [wt.HANDLE, ctypes.c_void_p]
k.SuspendThread.argtypes = [wt.HANDLE]
k.ResumeThread.argtypes = [wt.HANDLE]
k.CreateToolhelp32Snapshot.restype = wt.HANDLE
CTX_SIZE, CTX_DEBUG = 1232, 0x100000 | 0x10 | 0x1 | 0x2     # + CONTEXT_INTEGER for rsp


def context():
    raw = ctypes.create_string_buffer(CTX_SIZE + 16)
    addr = (ctypes.addressof(raw) + 15) & ~15
    ctypes.memset(addr, 0, CTX_SIZE)
    struct.pack_into("<I", (ctypes.c_char * 4).from_address(addr + 0x30), 0, CTX_DEBUG)
    return raw, addr


def set_debug_regs(tid, on):
    th = k.OpenThread(0x1FFFFF, False, tid)
    if not th:
        return True
    k.SuspendThread(th)
    ok = False
    raw, addr = context()
    if k.GetThreadContext(th, addr):
        dr7 = 0
        if on:
            for i, (_, x) in enumerate(targets):
                ctypes.c_uint64.from_address(addr + 0x48 + 8 * i).value = x
                dr7 |= (1 << (2 * i)) | (3 << (16 + 4 * i))
        ctypes.c_uint64.from_address(addr + 0x70).value = dr7
        ctypes.c_uint64.from_address(addr + 0x68).value = 0
        if k.SetThreadContext(th, addr):
            raw2, addr2 = context()
            ok = bool(k.GetThreadContext(th, addr2)) and (ctypes.c_uint64.from_address(addr2 + 0x70).value ^ dr7) & 0xFFFF00FF == 0
    k.ResumeThread(th)
    k.CloseHandle(th)
    return ok


def thread_ids():
    class TE(ctypes.Structure):
        _fields_ = [("size", wt.DWORD), ("usage", wt.DWORD), ("tid", wt.DWORD), ("owner", wt.DWORD), ("pri", wt.LONG), ("dpri", wt.LONG), ("flags", wt.DWORD)]
    snap = k.CreateToolhelp32Snapshot(4, 0)
    te, out = TE(), []
    te.size = ctypes.sizeof(te)
    ok = k.Thread32First(snap, ctypes.byref(te))
    while ok:
        if te.owner == pid:
            out.append(te.tid)
        ok = k.Thread32Next(snap, ctypes.byref(te))
    k.CloseHandle(snap)
    return out


class DebugEvent(ctypes.Structure):
    _fields_ = [("code", wt.DWORD), ("pid", wt.DWORD), ("tid", wt.DWORD), ("pad", wt.DWORD), ("u", ctypes.c_byte * 160)]


if not k.DebugActiveProcess(pid):
    raise SystemExit("cannot attach")
k.DebugSetProcessKillOnExit(False)
tids = set(thread_ids())
for t in tids:
    set_debug_regs(t, True)
hits = collections.OrderedDict()
t0 = time.time()
ev = DebugEvent()
try:
    while time.time() - t0 < opts.seconds:
        if not k.WaitForDebugEvent(ctypes.byref(ev), 200):
            continue
        status = 0x00010002
        if ev.code in (2, 3):
            set_debug_regs(ev.tid, True)
        elif ev.code == 1:
            exc = struct.unpack_from("<I", bytes(ev.u), 0)[0]
            if exc == 0x80000004:
                th = k.OpenThread(0x1FFFFF, False, ev.tid)
                raw, addr = context()
                if th and k.GetThreadContext(th, addr):
                    dr6 = ctypes.c_uint64.from_address(addr + 0x68).value
                    rip = ctypes.c_uint64.from_address(addr + 0xF8).value
                    rsp = ctypes.c_uint64.from_address(addr + 0x98).value
                    if dr6 & 0xF:
                        stack = read(rsp, 0x800)
                        rets = []
                        for j in range(0, len(stack) - 7, 8):
                            v = struct.unpack_from("<Q", stack, j)[0]
                            if exe + 0x1000 <= v < exe + 0x45C000:
                                rets.append(v - exe)
                        key = (rip - exe, tuple(rets[:8]))
                        hits.setdefault(key, [0, time.time() - t0])
                        hits[key][0] += 1
                    ctypes.c_uint64.from_address(addr + 0x68).value = 0
                    ctypes.c_uint32.from_address(addr + 0x44).value |= 0x10000
                    k.SetThreadContext(th, addr)
                if th:
                    k.CloseHandle(th)
            elif exc != 0x80000003:
                status = 0x80010001
        k.ContinueDebugEvent(ev.pid, ev.tid, status)
finally:
    left = set(thread_ids()) | tids
    for _ in range(10):
        left = {t for t in left if not set_debug_regs(t, False)}
        while k.WaitForDebugEvent(ctypes.byref(ev), 0):
            k.ContinueDebugEvent(ev.pid, ev.tid, 0x00010002 if ev.code != 1 or struct.unpack_from("<I", bytes(ev.u), 0)[0] in (0x80000003, 0x80000004) else 0x80010001)
        if not left:
            break
    if left:
        print(f"WARNING: could not clear the watchpoints of threads {sorted(left)}", file=sys.stderr)
    k.DebugActiveProcessStop(pid)

lines = []
for (rip, rets), (n, first) in hits.items():
    lines.append(f"read by exe+{rip:#x} (VA {0x140000000 + rip:#x}) x{n}, first {first:.1f}s; stack: " + " ".join(f"{0x140000000 + r:#x}" for r in rets))
text = "\n".join(lines) or "no hits"
print(text)
if opts.out:
    open(opts.out, "w").write(text + "\n")
