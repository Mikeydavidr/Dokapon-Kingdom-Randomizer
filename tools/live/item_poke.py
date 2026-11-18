"""Write bytes into an item's struct in the RUNNING game (chance byte, stats), see docs/item-records-and-effects.md section 3.

usage: python item_poke.py <pid> weapon|shield|accessory ITEM_ID OFFSET VALUE [SIZE]       (SIZE 1 or 2 bytes, default 1)
       python item_poke.py <pid> weapon|shield|accessory ITEM_ID show OFFSET [COUNT]
Struct bases: weapons B+0x2B5C0 stride 0x170, shields B+0x31A80 stride 0x150 (slot = id), accessories B+0x35598 stride 0x148 (the slot holding that id).
Useful offsets: +0x139 chance byte, +0x120 ATK/DEF/MAG/SPD as u16 (a shield's HP at +0x128).
"""
import struct
import sys

ARGS = sys.argv[1:]
pid, kind, item = int(ARGS[0]), ARGS[1], int(ARGS[2], 0)
sys.argv = ["players.py", str(pid), "dump"]
exec(open(__file__.rsplit("item_poke.py", 1)[0] + "players.py", encoding="utf-8").read().split("cal = calendar()")[0])
base = find_base()
if kind == "weapon":
    addr = base + 0x2B5C0 + item * 0x170
elif kind == "shield":
    addr = base + 0x31A80 + item * 0x150
else:
    slots = acc_slots(base)
    if item not in slots:
        raise SystemExit(f"no accessory slot holds id {item}")
    addr = slots[item]
if ARGS[3] == "show":
    off, count = int(ARGS[4], 0), int(ARGS[5], 0) if len(ARGS) > 5 else 1
    print(f"{kind} {item} +{off:#x}:", " ".join(f"{b:02x}" for b in read(addr + off, count)))
else:
    off, val = int(ARGS[3], 0), int(ARGS[4], 0)
    size = int(ARGS[5], 0) if len(ARGS) > 5 else 1
    old = read(addr + off, size)
    write(addr + off, val.to_bytes(size, "little"))
    print(f"{kind} {item} +{off:#x}: {old.hex()} -> {read(addr + off, size).hex()}")
