"""Build a hex mod that changes the offense magic every new player starts with (default Pickpocket 0x16; Rust is 23).

usage: python make_start_abilities.py <mod folder> [vanilla DkkStm.exe] [--spell ID]
Writes <mod>/Hex/start_abilities.hex (eight one-byte edits). Install with Connect Mod Installer like the other hex mods.
See dokapon_rando/start_abilities.py for what it changes; the offense-magic slot is verified live, the start-of-game fill is not yet tested.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from dokapon_rando.exe import Exe
from dokapon_rando.patcher import PatchSet
from dokapon_rando.start_abilities import RUST, apply_start_abilities

ap = argparse.ArgumentParser()
ap.add_argument("mod")
ap.add_argument("exe", nargs="?", default=r"G:\Programming\Dokapon-Workspace\ActualGame\DkkStm.exe.vanilla")
ap.add_argument("--spell", type=int, default=RUST)
a = ap.parse_args()
mod = PatchSet("start abilities")
apply_start_abilities(Exe(Path(a.exe).read_bytes()), mod, a.spell)
out = mod.write(Path(a.mod) / "Hex" / "start_abilities.hex")
print(f"wrote {out} ({len(mod.edits)} edits)")
