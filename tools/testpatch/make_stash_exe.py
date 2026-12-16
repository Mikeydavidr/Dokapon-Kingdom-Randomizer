"""Build the vanilla exe plus the stash features into one file for in-game tests.

usage: python tools/testpatch/make_stash_exe.py OUT.exe [--listing]
Applies save_stash (persistence of the spare player block) and equip_stash (capture of replaced gear). `--listing` prints the new section's disassembly.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from dokapon_rando.equip_stash import apply_equipment_stash  # noqa: E402
from dokapon_rando.patcher import PatchSet  # noqa: E402
from dokapon_rando.save_stash import apply_stash_persistence  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("out")
ap.add_argument("--exe", default=r"G:\Programming\Dokapon-Workspace\ActualGame\DkkStm.exe.vanilla")
ap.add_argument("--listing", action="store_true")
args = ap.parse_args()

ps = PatchSet()
apply_stash_persistence(ps)
apply_equipment_stash(ps)
out = ps.apply(Path(args.exe).read_bytes())
Path(args.out).write_bytes(out)
print("wrote", args.out, len(out), "bytes")
if args.listing:
    import capstone
    from dokapon_rando.equip_stash import GIVE
    from dokapon_rando.patcher import foff
    md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)
    e8 = out[foff(GIVE):foff(GIVE) + 5]
    print("entry bytes:", e8.hex())
