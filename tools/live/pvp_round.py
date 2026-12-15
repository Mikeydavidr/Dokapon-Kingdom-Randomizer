"""Run one round of the resumed player-versus-player fight and report both players' HP from memory (no screenshots needed to read damage).

usage: python pvp_round.py <pid> start                       from the board command ring: Q (Move, resumes the fight), E (VS screen), E (pick a card);
                                                             then look at a screenshot to see who attacks (the card pick decides it)
       python pvp_round.py <pid> act ATTACKER_KEY DEFENDER_KEY [--frames N] [--dir D]
                                                             press the attacker's key (q Attack, o Strike, i magic, e skill), then the defender's
                                                             (q Defend, o Counter, i magic, e Give Up), save N frames (default 10, 0.9 s apart) as D/rN_K.png,
                                                             print HP before and after
       python pvp_round.py <pid> next                        from the turn banner after a round (or right after load_autosave.py): E, E, E to the action menu
       python pvp_round.py <pid> hp [HP0 HP1]                print both players' HP; with values, set them (heal between rounds)
       python pvp_round.py <pid> flags                       print player bytes +0x30..+0x80 of both players (status effects change them)
The autosave in the test game resumes a Player 1 / Player 2 fight on space 25 (see docs/randomizer-design.md, "Carried-effect fights").
Player HP is the u16 at struct +0x3C (struct at B + 0x24A0 + n * 0x508).
"""
import argparse
import ctypes
import ctypes.wintypes as wt
import struct
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ap = argparse.ArgumentParser()
ap.add_argument("pid", type=int)
ap.add_argument("action", choices=["start", "next", "act", "hp", "flags"])
ap.add_argument("a", nargs="?")
ap.add_argument("b", nargs="?")
ap.add_argument("--frames", type=int, default=10)
ap.add_argument("--dir", default=str(HERE / "shots"))
args = ap.parse_args()

PLAYERS, STRIDE, NAME_AT = 0x24A0, 0x508, 0x31A80 + 0x150 + 0x14
k = ctypes.WinDLL("kernel32", use_last_error=True)
k.OpenProcess.restype = wt.HANDLE
k.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
k.WriteProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
k.VirtualQueryEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t]


class MBI(ctypes.Structure):
    _fields_ = [("Base", ctypes.c_void_p), ("AllocBase", ctypes.c_void_p), ("AllocProt", wt.DWORD), ("pad", wt.DWORD), ("Size", ctypes.c_size_t),
                ("State", wt.DWORD), ("Protect", wt.DWORD), ("Type", wt.DWORD), ("pad2", wt.DWORD)]


h = k.OpenProcess(0x0438, False, args.pid)
if not h:
    raise SystemExit("cannot open process")


def read(addr: int, size: int) -> bytes:
    buf = ctypes.create_string_buffer(size)
    n = ctypes.c_size_t()
    k.ReadProcessMemory(h, ctypes.c_void_p(addr), buf, size, ctypes.byref(n))
    return buf.raw[:n.value]


def state_block() -> int:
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
    raise SystemExit("game state not found")


def drive(*keys: str, wait: float = 1.0) -> None:
    subprocess.run([sys.executable, str(HERE / "drive.py"), "key", *keys, "--wait", str(wait)], check=True)


def hp(base: int) -> list[int]:
    return [struct.unpack("<H", read(base + PLAYERS + n * STRIDE + 0x3C, 2))[0] for n in (0, 1)]


B = state_block()
if args.action == "hp":
    if args.a is not None and args.b is not None:
        for n, v in enumerate((int(args.a), int(args.b))):
            k.WriteProcessMemory(h, ctypes.c_void_p(B + PLAYERS + n * STRIDE + 0x3C), struct.pack("<H", v), 2, ctypes.byref(ctypes.c_size_t()))
    print("HP  P1(slot0) %d   P2(slot1) %d" % tuple(hp(B)))
elif args.action == "flags":
    for n in (0, 1):
        print(f"slot {n}: {read(B + PLAYERS + n * STRIDE + 0x30, 0x50).hex(' ')}")
elif args.action == "next":
    drive("e", wait=4.0)       # turn banner / message box, VS screen, card pick: three E presses reach the action menu
    drive("e", wait=4.0)
    drive("e", wait=5.0)
    print("HP  P1(slot0) %d   P2(slot1) %d" % tuple(hp(B)))
elif args.action == "start":
    drive("q", wait=3.5)
    drive("e", wait=3.5)
    drive("e", wait=4.0)
    print("HP  P1(slot0) %d   P2(slot1) %d" % tuple(hp(B)))
else:
    if args.a is None or args.b is None:
        raise SystemExit("act needs ATTACKER_KEY and DEFENDER_KEY")
    out = Path(args.dir)
    out.mkdir(exist_ok=True)
    before = hp(B)
    from PIL import ImageChops, ImageGrab

    def strip():
        """The HP-bar strip of the fight screen: it is on screen while a menu waits and gone while an animation plays."""
        return ImageGrab.grab(bbox=(200, 40, 1700, 220)).resize((150, 18)).convert("L")

    ref = strip()
    drive(args.a, wait=10.0)
    for _ in range(16):                                  # the defender's key is dropped until the menu is live: press until the animation starts
        drive(args.b, wait=3.0)
        if sum(ImageChops.difference(ref, strip()).tobytes()) / (150 * 18) > 12:
            break
    stamp = int(time.time())
    for i in range(args.frames):
        subprocess.run([sys.executable, str(HERE / "drive.py"), "shot", str(out / f"r{stamp}_{i:02d}.png"), "--scale", "0.3"], check=True)
        time.sleep(0.8)
    print(f"frames: {out}\\r{stamp}_NN.png")
    print("HP before P1 %d P2 %d   after P1 %d P2 %d" % (*before, *hp(B)))
