"""Dump the board-event definition table of the RUNNING game (usage: python evdump.py <pid> [OUT.bin]).

Found 2026-12-15 from the turn-event dispatcher at 0x1400B4140: with the event object B (the state base players.py finds), event id = [B+0x48] (< 0x6F), and
the id's definition is the 24-byte entry at B + 0x18F8 + id * 24 whose first byte (0x41..0x79) picks one of 57 handler types through a jump table.
"""
import ctypes, ctypes.wintypes as wt, struct, sys
pid=int(sys.argv[1])
sys.argv=[sys.argv[0],str(pid),"show"]
src=open(__file__.replace("evdump.py","players.py")).read().split("cal = calendar()")[0]
exec(src)
base=find_base()
blob=read(base+0x18F8,111*24)
print(f"B = {base:#x}; event id now = {struct.unpack('<i',read(base+0x48,4))[0]}")
for i in range(111):
    e=blob[i*24:(i+1)*24]
    print(f"{i:3d} {e[0]:#04x} {chr(e[0]) if 32<=e[0]<127 else '?'}  {e[1:].hex(' ')}")
