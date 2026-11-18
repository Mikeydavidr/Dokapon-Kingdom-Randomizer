import unittest
from pathlib import Path

from dokapon_rando import start_abilities as sa
from dokapon_rando.exe import Exe, foff
from dokapon_rando.patcher import PatchSet

EXE = Path(r"G:\Programming\Dokapon-Workspace\ActualGame\DkkStm.exe.vanilla")


class StartAbilitiesTest(unittest.TestCase):
    def test_id_checked(self):
        with self.assertRaises(ValueError):
            sa.apply_start_abilities(None, PatchSet(), 0)         # rejected before the exe is touched

    @unittest.skipUnless(EXE.exists(), "needs the vanilla game exe")
    def test_applies_to_exe(self):
        exe = Exe(EXE.read_bytes())
        mod = PatchSet()
        sa.apply_start_abilities(exe, mod, sa.RUST)
        patched = mod.apply(exe.data)
        for va, old in zip(sa.OFFENSE_SITES, sa.OFFENSE_OLD):
            o = foff(va)
            self.assertEqual(bytes(patched[o:o + 6]), old[:6])                  # only the id byte changed
            self.assertEqual(patched[o + 6], sa.RUST)
        self.assertEqual(len(patched), len(exe.data))

    @unittest.skipUnless(EXE.exists(), "needs the vanilla game exe")
    def test_patched_code_disassembles(self):
        try:
            import capstone
        except ImportError:
            self.skipTest("no capstone")
        exe = Exe(EXE.read_bytes())
        mod = PatchSet()
        sa.apply_start_abilities(exe, mod, 30)
        patched = mod.apply(exe.data)
        md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)
        for va in sa.OFFENSE_SITES:
            ins = next(md.disasm(bytes(patched[foff(va):foff(va) + 7]), va))
            self.assertTrue(ins.op_str.endswith("+ 0xc2], 0x1e"), ins.op_str)


if __name__ == "__main__":
    unittest.main()
