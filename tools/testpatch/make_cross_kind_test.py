"""Build a test exe where the KNIFE (weapon id 1) carries a shield effect (default Binder, 21: reflect an attack's damage) via the cross-kind helper.

usage: python make_cross_kind_test.py <vanilla DkkStm.exe> --out <patched exe> [--effect ID] [--hex FILE]
The exe gets a new section holding dokapon_rando/cross_kind.py's helper plus its tables, and the shield-id read at 0x1401786E6 (site A of the
shield dispatcher) becomes a call into it. Run it on the VANILLA exe only (the shield effects patch also uses site A). Shield effect ids are the
vanilla shield ids: 15 Warrior, 20 Mirror, 21 Binder, 30 Metal Guard, 31 Sun, 32 Cursed, 36 Athena's, 38 Dark, 39 Dokapon. Odds stay the compiled
ones (Binder 25%): they are not read from the weapon.
Test: have a player with a Knife and a shield with NO effect (the Wooden Shield) get hit by an attack a few times: about a quarter of hits
should be reflected, exactly as if they wore a Binder. With the vanilla exe no hit is ever reflected.
"""
import argparse
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1]))
import add_section as sec                                           # noqa: E402
from dokapon_rando import cross_kind as ck                          # noqa: E402
from dokapon_rando.shield_effects import ID_OLD_A, ID_SITE_A       # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("exe")
ap.add_argument("--out", required=True)
ap.add_argument("--effect", type=int, default=21)
ap.add_argument("--hex", default=None)
a = ap.parse_args()

vanilla = Path(a.exe).read_bytes()
weapon = bytearray(ck.WEAPON_TABLE_SIZE)
weapon[1] = a.effect                                                # weapon id 1 = Knife
helper = ck.build_helper(ck.vanilla_shield_table(), weapon, bytes(ck.ACCESSORY_TABLE_SIZE))
patched, rva = sec.build(vanilla, helper.blob)
o = ID_SITE_A - sec.BASE - 0x1000 + 0x400
assert bytes(patched[o:o + 7]) == ID_OLD_A, "site A is not vanilla"
patched[o:o + 7] = b"\xE8" + struct.pack("<i", (sec.BASE + rva) - (ID_SITE_A + 5)) + b"\x66\x90"   # call helper ; 2-byte nop
Path(a.out).write_bytes(patched)
print(f"wrote {a.out}: helper at RVA {rva:#x} ({len(helper.blob)} bytes), Knife carries shield effect {a.effect}")
if a.hex:
    data, n = sec.hex_edits(vanilla, patched)
    Path(a.hex).write_bytes(data)
    print(f"wrote {a.hex}: {n} edits")
