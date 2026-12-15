"""Write test values into the spare stash block (player +0x338 .. +0x457) of the live players, or read them back.

usage: python stash_poke.py <pid> write      P0: dword0=0x11111111, dword 32 (+0x3B8)=0x22222222, dword 71 (+0x454)=0x33333333; P1: dword 2=0xAABBCCDD; P3: dword 5=0x7FFFFFFF
       python stash_poke.py <pid> read       print every nonzero dword of the block for the four players
"""
import struct
import sys

pid, action = sys.argv[1], sys.argv[2]
sys.argv = ["players.py", pid, "dump"]
exec(open(__file__.rsplit("stash_poke.py", 1)[0] + "players.py", encoding="utf-8").read().split("cal = calendar()")[0])
b = find_base()
AT, COUNT = 0x338, 72
if action == "write":
    for n, i, v in ((0, 0, 0x11111111), (0, 32, 0x22222222), (0, 71, 0x33333333), (1, 2, 0xAABBCCDD), (3, 5, 0x7FFFFFFF)):
        write(player_addr(b, n) + AT + 4 * i, struct.pack("<I", v))
for n in range(4):
    blk = read(player_addr(b, n) + AT, COUNT * 4)
    print(n, {i: hex(v) for i, v in enumerate(struct.unpack(f"<{COUNT}I", blk)) if v})
