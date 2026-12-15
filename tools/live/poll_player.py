"""Poll a few bytes of the live player 0 and print every change with a timestamp (to see when and in what order a load fills a player).

usage: python poll_player.py <pid> <seconds> [OFFSET ...]      default offsets: 0x7b 0x4e0 0x1fc 0xc4
"""
import struct
import sys
import time

pid, secs = sys.argv[1], float(sys.argv[2])
offs = [int(x, 0) for x in sys.argv[3:]] or [0x7B, 0x4E0, 0x1FC, 0xC4]
sys.argv = ["players.py", pid, "dump"]
exec(open(__file__.rsplit("poll_player.py", 1)[0] + "players.py", encoding="utf-8").read().split("cal = calendar()")[0])
b = struct.unpack("<Q", read(exe_base() + RVA_STATE, 8))[0]          # the live state: the exe global (find_base can return a stale copy after a load)
a = player_addr(b, 0)
last, t0 = None, time.time()
while time.time() - t0 < secs:
    cur = tuple(read(a + o, 4) for o in offs)
    if cur != last:
        print(f"{time.time() - t0:6.2f}s " + " ".join(f"+{o:#x}={v.hex()}" for o, v in zip(offs, cur)))
        last = cur
    time.sleep(0.02)
