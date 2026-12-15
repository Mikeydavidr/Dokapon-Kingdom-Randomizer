import re
import unittest

from dokapon_rando import cross_kind as ck

try:
    import capstone
except ImportError:                                     # pragma: no cover
    capstone = None

BASE = 0x7000_0000          # where the helper blob is "loaded"
ACTION, WEAPON, SHIELD, ACCESSORY = 0x1000, 0x2000, 0x3000, 0x4000
CHANCE = 0x139


def run_odds(helper: ck.Helper, shape_b: bool, shield: tuple[int, int], weapon: tuple[int, int] | None, accessory: tuple[int, int] | None,
             roll: int) -> bool:
    """Execute odds_a / odds_b on fake structs; each item is (id, chance byte). Returns True when the roll procs (cx < chance, the jb the game takes)."""
    mem = {BASE + i: b for i, b in enumerate(helper.blob)}

    def put(addr, value, size=1):
        for i in range(size):
            mem[addr + i] = (value >> (8 * i)) & 0xFF

    put(SHIELD + ck.SHIELD_ID_OFFSET, shield[0])
    put(SHIELD + CHANCE, shield[1])
    put(ACTION + 0x98, SHIELD, 8)
    put(ACTION + ck.ACTION_WEAPON, WEAPON if weapon else 0, 8)
    put(ACTION + ck.ACTION_ACCESSORY, ACCESSORY if accessory else 0, 8)
    if weapon:
        put(WEAPON + ck.WEAPON_ID_OFFSET, weapon[0])
        put(WEAPON + CHANCE, weapon[1])
    if accessory:
        put(ACCESSORY + ck.ACCESSORY_ID_OFFSET, accessory[0])
        put(ACCESSORY + CHANCE, accessory[1])
    reg = {"rax": 0, "rcx": roll, "rdx": 0xABCD, "r8": ACTION, "r9": 0, "r11": 0xDEAD}
    md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)
    insns = {i.address: i for i in md.disasm(helper.code, BASE)}
    stack, rip, zf, cf, steps = [], BASE + (helper.odds_b_at if shape_b else helper.odds_a_at), False, False, 0
    saved = {k: reg[k] for k in ("rdx", "r11")}

    def ea(op):
        m = re.search(r"\[(\w+)(?: \+ (\w+))?(?: \+ (0x[0-9a-f]+))?\]", op)
        base = reg[m[1]]
        idx = reg[m[2]] if m[2] and not m[2].startswith("0x") else 0
        disp = int(m[3], 16) if m[3] else (int(m[2], 16) if m[2] and m[2].startswith("0x") else 0)
        return base + idx + disp

    def val(a):
        return reg[{"eax": "rax", "ecx": "rcx", "edx": "rdx", "cx": "rcx", "dx": "rdx", "r9d": "r9"}.get(a, a)]

    while True:
        steps += 1
        assert steps < 400
        ins = insns[rip]
        nxt = rip + ins.size
        m, ops = ins.mnemonic, ins.op_str
        if m == "push":
            stack.append(reg[ops])
        elif m == "pop":
            reg[ops] = stack.pop()
        elif m == "sub":
            reg["rcx"] = (reg["rcx"] - reg["rax"]) & 0xFFFFFFFF
        elif m == "mov" and "ptr" not in ops:
            dst, src = [x.strip() for x in ops.split(",")]
            reg[{"eax": "rax"}.get(dst, dst)] = val(src)
        elif m == "movzx":
            dst, src = [x.strip() for x in ops.split(",")]
            reg["rax" if dst == "eax" else "rdx" if dst == "edx" else dst] = mem.get(ea(src), 0)
        elif m == "mov":
            dst, src = [x.strip() for x in ops.split(",")]
            a = ea(src)
            reg[dst] = sum(mem.get(a + i, 0) << (8 * i) for i in range(8))
        elif m == "lea":
            dst, src = [x.strip() for x in ops.split(",")]
            reg[dst] = nxt + int(re.search(r"rip \+ (0x[0-9a-f]+)", src)[1], 16)
        elif m == "test":
            zf = val(ops.split(",")[0].strip()) == 0
        elif m == "cmp":
            a, b = [x.strip() for x in ops.split(",")]
            cf = (val(a) & 0xFFFF) < (val(b) & 0xFFFF)
        elif m == "jne":
            nxt = int(ops, 16) if not zf else nxt
        elif m == "je":
            nxt = int(ops, 16) if zf else nxt
        elif m == "call":
            stack.append(nxt)
            nxt = int(ops, 16)
        elif m == "ret":
            if not stack:
                break
            nxt = stack.pop()
        else:
            raise AssertionError(f"unsupported {m} {ops}")
        rip = nxt
    assert not stack and all(reg[k] == saved[k] for k in saved), "registers not restored"
    return cf


def run(helper: ck.Helper, shield_id: int, weapon_id: int | None, accessory_id: int | None) -> tuple[int, dict]:
    """Execute the helper on fake structs and return (eax, registers at the end). Understands only the instructions the helper uses."""
    mem = {}
    for i, b in enumerate(helper.blob):
        mem[BASE + i] = b

    def put(addr, value, size=1):
        for i in range(size):
            mem[addr + i] = (value >> (8 * i)) & 0xFF

    put(SHIELD + ck.SHIELD_ID_OFFSET, shield_id)
    put(ACTION + ck.ACTION_WEAPON, WEAPON if weapon_id is not None else 0, 8)
    put(ACTION + 0x98, SHIELD, 8)
    put(ACTION + ck.ACTION_ACCESSORY, ACCESSORY if accessory_id is not None else 0, 8)
    if weapon_id is not None:
        put(WEAPON + ck.WEAPON_ID_OFFSET, weapon_id)
    if accessory_id is not None:
        put(ACCESSORY + ck.ACCESSORY_ID_OFFSET, accessory_id)

    reg = {"rax": SHIELD, "r8": ACTION, "r11": 0xDEAD_BEEF}
    stack = []
    saved_r11 = reg["r11"]
    md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)
    insns = {i.address: i for i in md.disasm(helper.code, BASE)}
    zf, rip, steps = False, BASE, 0

    def ea(op: str) -> int:
        m = re.search(r"\[(\w+)(?: \+ (\w+))?(?: \+ (0x[0-9a-f]+))?\]", op)
        base = reg[m[1]] if m[1] != "rip" else None
        idx = reg[m[2]] if m[2] and not m[2].startswith("0x") else 0
        disp = int(m[3], 16) if m[3] else (int(m[2], 16) if m[2] and m[2].startswith("0x") else 0)
        return base + idx + disp

    while True:
        steps += 1
        assert steps < 200, "runaway"
        ins = insns[rip]
        nxt = rip + ins.size
        m, ops = ins.mnemonic, ins.op_str
        if m == "push":
            stack.append(reg[ops])
        elif m == "pop":
            reg[ops] = stack.pop()
        elif m == "movzx":
            dst, src = [s.strip() for s in ops.split(",")]
            reg["rax" if dst == "eax" else dst] = mem.get(ea(src), 0)
        elif m == "lea":
            dst, src = [s.strip() for s in ops.split(",")]
            disp = int(re.search(r"rip \+ (0x[0-9a-f]+)", src)[1], 16)
            reg[dst] = nxt + disp
        elif m == "mov":
            dst, src = [s.strip() for s in ops.split(",")]
            addr = ea(src)
            reg[dst] = sum(mem.get(addr + i, 0) << (8 * i) for i in range(8))
        elif m == "test":
            a = ops.split(",")[0].strip()
            zf = reg["rax" if a == "eax" else a] == 0
        elif m == "jne":
            if not zf:
                nxt = int(ops, 16)
        elif m == "je":
            if zf:
                nxt = int(ops, 16)
        elif m == "ret":
            break
        else:
            raise AssertionError(f"unsupported {m} {ops}")
        rip = nxt
    assert not stack and reg["r11"] == saved_r11, "registers not restored"
    return reg["rax"], reg


@unittest.skipUnless(capstone, "needs capstone")
class CrossKindTest(unittest.TestCase):
    def helper(self, **kw):
        shield = bytearray(ck.identity_shield_table())
        weapon = bytearray(ck.WEAPON_TABLE_SIZE)
        accessory = bytearray(ck.ACCESSORY_TABLE_SIZE)
        for k, v in kw.get("shield", {}).items():
            shield[k] = v
        for k, v in kw.get("weapon", {}).items():
            weapon[k] = v
        for k, v in kw.get("accessory", {}).items():
            accessory[k] = v
        return ck.build_helper(shield, weapon, accessory)

    def test_shield_effect_wins(self):
        h = self.helper(weapon={5: 20}, accessory={3: 31})
        self.assertEqual(run(h, 21, 5, 3)[0], 21)             # Binder's own effect, even if the weapon and accessory carry others

    def test_weapon_effect_when_the_shield_has_none(self):
        h = self.helper(shield={1: 0}, weapon={5: 20}, accessory={3: 31})
        self.assertEqual(run(h, 1, 5, 3)[0], 20)

    def test_accessory_effect_last(self):
        h = self.helper(shield={1: 0}, weapon={5: 0}, accessory={3: 31})
        self.assertEqual(run(h, 1, 5, 3)[0], 31)
        self.assertEqual(run(h, 1, None, 3)[0], 31)           # no weapon at all

    def test_nothing_anywhere_is_zero(self):
        h = self.helper(shield={1: 0})
        self.assertEqual(run(h, 1, 5, 3)[0], 0)
        self.assertEqual(run(h, 1, None, None)[0], 0)

    def test_vanilla_equals_identity(self):
        h = self.helper()
        for sid in range(ck.SHIELD_TABLE_SIZE):
            self.assertEqual(run(h, sid, 7, 2)[0], sid)       # with empty weapon/accessory tables nothing changes

    def test_vanilla_shield_table_lets_the_weapon_through(self):
        shield = ck.vanilla_shield_table()
        self.assertEqual(shield[1], 0)                       # Wooden Shield has no effect
        self.assertEqual(shield[21], 21)                     # Binder keeps its own
        h = ck.build_helper(shield, bytes([0, 21] + [0] * 66), bytes(ck.ACCESSORY_TABLE_SIZE))
        self.assertEqual(run(h, 1, 1, None)[0], 21)          # Wooden Shield + a weapon (id 1) that carries Binder
        self.assertEqual(run(h, 1, 2, None)[0], 0)
        self.assertEqual(run(h, 20, 1, None)[0], 20)         # a real shield effect still wins

    def test_odds_follow_the_item_that_supplies_the_effect(self):
        h = ck.build_helper(ck.vanilla_shield_table(), bytes([0, 31] + [0] * 66), bytes(ck.ACCESSORY_TABLE_SIZE))       # weapon id 1 carries Sun
        for shape_b in (False, True):
            # Wooden Shield (id 1, no effect, chance byte 77) with the Sun Knife (chance 12): the Knife's byte decides
            self.assertTrue(run_odds(h, shape_b, (1, 77), (1, 12), None, roll=11))
            self.assertFalse(run_odds(h, shape_b, (1, 77), (1, 12), None, roll=12))
            self.assertTrue(run_odds(h, shape_b, (1, 77), (1, 101), None, roll=100))        # 101 = always
            self.assertFalse(run_odds(h, shape_b, (1, 77), (1, 0), None, roll=0))           # 0 = never
        shield_with_effect = ck.build_helper(ck.vanilla_shield_table(), bytes([0, 31] + [0] * 66), bytes(ck.ACCESSORY_TABLE_SIZE))
        # a real Sun Shield (id 31) with chance 50: the shield's byte, not the weapon's
        self.assertTrue(run_odds(shield_with_effect, False, (31, 50), (1, 5), None, roll=40))
        self.assertFalse(run_odds(shield_with_effect, False, (31, 50), (1, 5), None, roll=60))

    def test_odds_from_an_accessory(self):
        acc = bytearray(ck.ACCESSORY_TABLE_SIZE)
        acc[3] = 38
        h = ck.build_helper(ck.vanilla_shield_table(), bytes(ck.WEAPON_TABLE_SIZE), bytes(acc))
        self.assertTrue(run_odds(h, True, (1, 90), (1, 90), (3, 30), roll=29))
        self.assertFalse(run_odds(h, True, (1, 90), (1, 90), (3, 30), roll=30))

    def test_dokapon_check_asks_the_lookup(self):
        """site B (`cmp byte [rax+0x148], 0x27`) becomes: push r8; mov r8,rbx; call lookup; cmp eax,0x27; pop r8; ret."""
        h = self.helper()
        md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)
        got = [(i.mnemonic, i.op_str) for i in md.disasm(h.blob[h.dokapon_at:h.dokapon_at + 16], BASE + h.dokapon_at)]
        self.assertEqual(got[:2], [("push", "r8"), ("mov", "r8, rbx")])
        self.assertEqual(got[2], ("call", hex(BASE + h.lookup_at)))
        self.assertEqual(got[3:], [("cmp", "eax, 0x27"), ("pop", "r8"), ("ret", "")])
        self.assertEqual(h.dokapon_at % 16, 0)
        self.assertLessEqual(h.dokapon_at + 16, h.shield_at)

    def test_layout(self):
        h = self.helper()
        self.assertEqual(h.shield_at % 16, 0)
        self.assertEqual(h.blob[h.shield_at:h.shield_at + ck.SHIELD_TABLE_SIZE], ck.identity_shield_table())
        self.assertEqual(len(h.blob), h.accessory_at + ck.ACCESSORY_TABLE_SIZE)

    def test_bad_table_rejected(self):
        with self.assertRaises(ValueError):
            ck.build_helper(b"\0" * 3, b"\0" * ck.WEAPON_TABLE_SIZE, b"\0" * ck.ACCESSORY_TABLE_SIZE)


if __name__ == "__main__":
    unittest.main()
