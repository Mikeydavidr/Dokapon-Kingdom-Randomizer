"""The attack-hook helper, run on fake structs by a tiny x86 interpreter (only the instructions the helper uses)."""
import re

import pytest

from dokapon_rando import attack_kind as ak

capstone = pytest.importorskip("capstone")
BASE, CHAR, WEAPON, SHIELD, ACCESSORY = 0x7000_0000, 0x1000, 0x2000, 0x3000, 0x4000
REG32 = {"eax": "rax", "ecx": "rcx", "edx": "rdx", "cx": "rcx", "dx": "rdx"}


def _run(h: ak.AttackHelper, entry: int, regs: dict, items: dict[str, tuple[int, int] | None]):
    """items: kind -> (id, chance byte) or None. Returns the register file after the ret."""
    mem = {BASE + i: b for i, b in enumerate(h.blob)}

    def put(addr, value, size=1):
        for i in range(size):
            mem[addr + i] = (value >> (8 * i)) & 0xFF

    for kind, ptr_off, id_off, addr in (("weapon", ak.CHAR_WEAPON, 0x14A, WEAPON), ("shield", ak.CHAR_SHIELD, 0x148, SHIELD), ("accessory", ak.CHAR_ACCESSORY, 0x140, ACCESSORY)):
        it = items.get(kind)
        put(CHAR + ptr_off, addr if it else 0, 8)
        if it:
            put(addr + id_off, it[0])
            put(addr + ak.CHANCE_OFFSET, it[1])
    reg = dict(regs)
    md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)
    insns = {i.address: i for i in md.disasm(h.blob[:h.weapon_at], BASE)}

    def ea(op):
        m = re.search(r"\[(\w+)(?: \+ (\w+))?(?: \+ (0x[0-9a-f]+))?\]", op)
        base = reg[m[1]] if m[1] != "rip" else 0
        idx = reg[m[2]] if m[2] and not m[2].startswith("0x") else 0
        disp = int(m[3], 16) if m[3] else (int(m[2], 16) if m[2] and m[2].startswith("0x") else 0)
        return base + idx + disp

    def val(a):
        return reg[REG32.get(a, a)] if a in REG32 or a in reg else int(a, 0)

    stack, rip, flags, steps = [], BASE + entry, {"zf": False, "sf": False, "cf": False}, 0
    while True:
        steps += 1
        assert steps < 300
        ins = insns[rip]
        nxt = rip + ins.size
        m, ops = ins.mnemonic, ins.op_str
        parts = [x.strip() for x in ops.split(",")]
        if m == "push":
            stack.append(reg[ops])
        elif m == "pop":
            reg[ops] = stack.pop()
        elif m == "sub":
            reg["rcx"] = (reg["rcx"] - reg["rax"]) & 0xFFFFFFFF
        elif m == "dec":
            r = REG32[ops]
            reg[r] = (reg[r] - 1) & 0xFFFFFFFF
            flags["sf"], flags["zf"] = bool(reg[r] & 0x80000000), reg[r] == 0
        elif m == "movzx":
            reg[REG32[parts[0]]] = mem.get(ea(parts[1]), 0)
        elif m == "lea":
            reg[parts[0]] = nxt + int(re.search(r"rip \+ (0x[0-9a-f]+)", parts[1])[1], 16)
        elif m == "mov" and "ptr" in ops:
            a = ea(parts[1])
            reg[parts[0]] = sum(mem.get(a + i, 0) << (8 * i) for i in range(8))
        elif m == "mov":
            reg[REG32[parts[0]]] = int(parts[1], 0)
        elif m == "test":
            flags["zf"] = (reg[REG32.get(parts[0], parts[0])] & 0xFFFFFFFFFFFFFFFF if parts[0].startswith("r") else reg[REG32[parts[0]]] & 0xFFFFFFFF) == 0
        elif m == "cmp" and "ptr" in ops:
            flags["zf"] = mem.get(ea(parts[0]), 0) == int(parts[1], 0)
        elif m == "cmp":
            flags["cf"] = (reg[REG32[parts[0]]] & 0xFFFF) < (reg[REG32[parts[1]]] & 0xFFFF)
        elif m == "jne":
            nxt = int(ops, 16) if not flags["zf"] else nxt
        elif m == "je":
            nxt = int(ops, 16) if flags["zf"] else nxt
        elif m == "jns":
            nxt = int(ops, 16) if not flags["sf"] else nxt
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
    assert not stack
    return reg, flags


def table(**kw):
    t = {"weapon": bytearray(ak.WEAPON_TABLE_SIZE), "shield": bytearray(ak.SHIELD_TABLE_SIZE), "accessory": bytearray(ak.ACCESSORY_TABLE_SIZE)}
    for kind, entries in kw.items():
        for i, case in entries.items():
            t[kind][i] = case + 1
    return ak.build_attack_helper(t["weapon"], t["shield"], t["accessory"])


def lookup(h, **items):
    reg, _ = _run(h, h.lookup_at, {"rax": 0xAAAA, "rcx": CHAR, "r11": 0xDEAD, "rdx": 7}, items)
    assert reg["r11"] == 0xDEAD and reg["rdx"] == 7 and reg["rcx"] == CHAR
    return reg["rax"]


def procs(h, roll, **items):
    reg, flags = _run(h, h.odds_at, {"rax": 5, "rcx": roll + 5, "r11": 0xDEAD, "rdx": 7, "rsi": CHAR}, items)
    assert reg["r11"] == 0xDEAD and reg["rdx"] == 7 and reg["rax"] == 5
    return flags["cf"]


def test_weapon_first_then_shield_then_accessory():
    h = table(weapon={13: 0}, shield={2: 5}, accessory={4: 9})
    items = dict(weapon=(13, 0), shield=(2, 0), accessory=(4, 0))
    assert lookup(h, **items) == 0
    assert lookup(h, weapon=(14, 0), shield=(2, 0), accessory=(4, 0)) == 5
    assert lookup(h, weapon=(14, 0), shield=(3, 0), accessory=(4, 0)) == 9


def test_nothing_is_case_22_and_missing_items_are_fine():
    h = table(shield={2: 5})
    assert lookup(h, weapon=(1, 0), shield=(1, 0), accessory=(1, 0)) == 22
    assert lookup(h) == 22
    assert lookup(h, shield=(2, 0)) == 5
    assert lookup(h, accessory=(2, 0)) == 22         # accessory 2 is not in the accessory table


def test_case_zero_is_distinct_from_none():
    h = table(accessory={7: 0})
    assert lookup(h, accessory=(7, 0)) == 0


def test_vanilla_weapon_table_matches_the_games_own_table():
    from dokapon_rando import weapon_effects as we
    t = ak.vanilla_weapon_table()
    assert t[13] == 1 and t[1] == 0 and t[67] == 22 and len(t) == 68
    h = ak.build_attack_helper(t, bytes(48), bytes(40))
    for wid, case in we.vanilla_assignment().items():
        assert lookup(h, weapon=(wid, 0)) == case


def test_odds_follow_the_supplying_item():
    h = table(weapon={13: 0}, shield={2: 5}, accessory={4: 9})
    # weapon supplies: its chance byte (50) decides, the others' bytes are ignored
    assert procs(h, 49, weapon=(13, 50), shield=(2, 0), accessory=(4, 0))
    assert not procs(h, 50, weapon=(13, 50), shield=(2, 100), accessory=(4, 100))
    # shield supplies (weapon has no effect)
    assert procs(h, 99, weapon=(1, 0), shield=(2, 100))
    assert not procs(h, 0, weapon=(1, 100), shield=(2, 0))
    # accessory supplies; 101 = always
    assert procs(h, 100, accessory=(4, 101))
    assert not procs(h, 100, accessory=(4, 100))
