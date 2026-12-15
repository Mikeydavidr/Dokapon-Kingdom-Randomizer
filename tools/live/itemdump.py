"""List the game's item table from the RUNNING game: id, flags, use type, name (the bag item records), and optionally put items into a player's bag.

usage: python itemdump.py <pid> list [FIRST LAST]            the item records (0x130 bytes each, table at exe global RVA 0x8A8408 -> +0x3D580)
       python itemdump.py <pid> bag                          every human player's bag ids (-v: the whole 12-byte slots) (player struct +0xC4)
       python itemdump.py <pid> raw PLAYER OFFSET COUNT             bytes of a player struct
       python itemdump.py <pid> give PLAYER ID [ID ...]      write item ids into the first slots (slot stride 12) of a player's bag (0-based player)
Found 2026-12-15: the bag is 12 slots of 12 bytes from player +0xC4 (byte 0 of a slot = item id, 0 = empty; the list code steps 0xC); an item record is 0x130 bytes with the name at +0x14.
"""
import struct
import sys

ARGS = sys.argv[1:]
pid, action = int(ARGS[0]), ARGS[1]
sys.argv = ["players.py", str(pid), "dump"]
exec(open(__file__.rsplit("itemdump.py", 1)[0] + "players.py", encoding="utf-8").read().split("cal = calendar()")[0])
base = find_base()
RVA_GLOBAL, TABLE, STRIDE, COUNT, SLOT = 0x8A8408, 0x3D580, 0x130, 0xED, 12


def record(i: int) -> bytes:
    return read(base + TABLE + i * STRIDE, STRIDE)


if action == "list":
    first = int(ARGS[2], 0) if len(ARGS) > 2 else 0
    last = int(ARGS[3], 0) if len(ARGS) > 3 else COUNT
    for i in range(first, last + 1):
        r = record(i)
        name = r[0x14:0x14 + 24].split(b"\0")[0].decode("ascii", "replace")
        print(f"{i:3d} {i:#04x} flags {r[0]:#04x} w2 {struct.unpack_from('<H', r, 2)[0]:5d} type {r[0x12]:2d}  {name}")
elif action == "bag":
    for n in range(8):
        p = read(player_addr(base, n), PLAYER_STRIDE)
        if len(p) < PLAYER_STRIDE or struct.unpack_from("<I", p, 0x70)[0] != 0:
            continue
        print(f"player {n}: bag ids", [p[0xC4 + i * SLOT] for i in range(12)])
        if "-v" in ARGS:
            for i in range(12):
                print("   slot", i, " ".join(f"{b:02x}" for b in p[0xC4 + i * SLOT:0xC4 + (i + 1) * SLOT]))
elif action == "give":
    n = int(ARGS[2])
    ids = [int(a, 0) for a in ARGS[3:]]
    for i in range(12):
        write(player_addr(base, n) + 0xC4 + i * SLOT, bytes([ids[i] if i < len(ids) else 0]) + bytes(SLOT - 1))
    print("player", n, "bag ids now", [read(player_addr(base, n) + 0xC4 + i * SLOT, 1)[0] for i in range(12)])
elif action == "raw":                                          # raw PLAYER OFFSET COUNT: bytes of a player struct
    n, off, cnt = int(ARGS[2]), int(ARGS[3], 0), int(ARGS[4], 0)
    d = read(player_addr(base, n) + off, cnt)
    for i in range(0, len(d), 16):
        print(f"+{off + i:#05x}  " + " ".join(f"{b:02x}" for b in d[i:i + 16]))
