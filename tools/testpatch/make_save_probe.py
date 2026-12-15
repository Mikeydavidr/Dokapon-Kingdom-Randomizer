"""Build the exe for the save-loader read probe (dokapon_rando/save_probe.py): the vanilla exe plus a .dkmod section and one hook in the loader.

usage: python make_save_probe.py OUT.exe [vanilla DkkStm.exe] [--listing]
--listing prints the routine's disassembly. Install by hand (patcher.install) after `restore`; read the result with tools/live/probe_read.py.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from dokapon_rando.patcher import PatchSet
from dokapon_rando.save_probe import apply_reader_probe

ap = argparse.ArgumentParser()
ap.add_argument("out")
ap.add_argument("exe", nargs="?", default=r"G:\Programming\Dokapon-Workspace\ActualGame\DkkStm.exe.vanilla")
ap.add_argument("--listing", action="store_true")
a = ap.parse_args()
ps = PatchSet("save reader probe")
data_at = apply_reader_probe(ps)
out = ps.apply(Path(a.exe).read_bytes())
Path(a.out).write_bytes(out)
print(f"wrote {a.out}: section {len(ps.section)} bytes, data block at section offset {data_at:#x}")
if a.listing:
    import capstone
    md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)
    base = 0x140000000 + (len(out) and 0)
    sec = bytes(ps.section)
    start = sec.rfind(b"\x41\x89\x86\xFC\x01\x00\x00\x53")
    # the section's address: the last section header's RVA
    import struct
    pe = struct.unpack_from("<I", out, 0x3C)[0]
    nsec = struct.unpack_from("<H", out, pe + 6)[0]
    table = pe + 24 + struct.unpack_from("<H", out, pe + 20)[0]
    rva = struct.unpack_from("<I", out, table + 40 * (nsec - 1) + 12)[0]
    for i in md.disasm(sec[start:], 0x140000000 + rva + start):
        print(f"{i.address:#x}  {i.bytes.hex():24s} {i.mnemonic} {i.op_str}")
