"""The Stash tab of the item bag: the gear and magic kept by equip_stash.py (and the unlocked Battle Skills) listed after the Items and Magic tabs,
drawn by the bag's own row code and swapped through its own Yes/No box.

How the bag works (read from the code, 2026-12-15). Its per-frame function 0x14022C1D0 keeps a state struct: +0x10 the tab (0 items, 1 magic),
+0x14 the slot being confirmed. The cursor and the number of entries belong to the generic grid node (+0x2E0, +0x2D0). The draw function
0x14022B170 draws the frame, the title and the button hint, then calls the item grid 0x14022D670 or the magic grid 0x14022DC00; the item grid also
draws the "Use the X?" line while the Yes/No box is open. The grid reads, for every row, a record with the icon at +2 and the name at +0x14, and the
weapon, shield, accessory and magic records all have that shape.

So the stash is tab numbers 2 and up (one per page of 12 entries), drawn by the item grid with the record of each row swapped out:
  draw      the dispatcher sends tabs >= 2 to the item grid; hooks give it the stash records, the title, the button hint and the prompt text;
  tabs      the two tab buttons step through Items, Magic, Stash page 1, 2, ...;
  confirm   opens the game's Yes/No box; Yes wears the entry, and what was worn goes into the stash.
An entry is (kind << 8) | id with kind 1 weapon, 2 shield, 3 accessory, 4 offensive magic, 5 defensive magic, 6 Battle Skill.
Battle Skills have no record of the common shape (the name is at +0, no icon), so one is composed in a scratch buffer.
Unlocked Battle Skills = Charge, plus for every class its first skill at job level 1 and its second at job level 3 (read from the class structs,
so a shuffled skill tree is followed), plus any skill swapped away from here. The Field Skill belongs to the class and is not listed.
"""
import struct

from .equip_stash import BLOCK_AT, CHARGE, CLASS_SKILL_A, CLASS_SKILL_B, CLASSES, SKILL_LIMIT, SKILLS_AT, SLOTS, STATE_PTR, apply_equipment_stash
from .patcher import PatchSet
from .save_stash import _Asm2

PER_PAGE = 12
SKILL_KIND = 6
SKILL_ICON = 0x5D
RECORDS = ((0x2B5C0, 0x170), (0x31A80, 0x150), (0x35598, 0x148), (0x4EEE8, 0x138), (0x51378, 0x138))    # record table (from the state), per SLOTS row
BATTLE_SKILLS, BATTLE_SKILL_SIZE = 0x57F90, 0x118

# functions of the game
CURRENT_PLAYER = 0x1401B1450
CLASS_OF = 0x1401F0650
FORMAT_APPEND = 0x14003BB30                     # (text buffer, format, ...)
PLAY_SOUND = 0x1402C6BD0
SOUND_PTR = 0x140AB7BB0
BAG_STATE_PTR = 0x1408A8488                     # global pointer to the bag's state struct (the open function 0x14022AEB0 fills it)
TAB_TITLES = 0x1404B8A10                        # two string pointers: "Item", "Magic"
BUTTON_RIGHT = 0x1404B8A20                      # format of the right tab button's icon
USE_PROMPT = 0x1405A8DC0                        # "Use the {c2}%s{c8}"

JB, JAE, JZ, JNZ, JBE, JA, JS, JG = 0x82, 0x83, 0x84, 0x85, 0x86, 0x87, 0x88, 0x8F


class _Code(_Asm2):
    def jmp(self, label: str) -> None:
        self.code += b"\xE9" + bytes(4)
        self.near.append((len(self.code) - 4, label))

    def to(self, opcode: str, target_va: int) -> None:
        """`opcode` + rel32 to an address in the exe (the rel32 is the last field of the instruction)."""
        self.code += bytes.fromhex(opcode) + bytes(4)
        self.ps.reach(self.at + len(self.code) - 4, target_va)

    def sub(self, section_offset: int) -> None:
        """call a routine placed earlier in the section."""
        self.code += b"\xE8" + struct.pack("<i", section_offset - (self.at + len(self.code) + 5))

    def skip_return(self, extra: int) -> None:
        """add qword [rsp], extra; ret: return `extra` bytes further on than the call."""
        self.code += bytes.fromhex("48830424") + bytes([extra]) + b"\xC3"


def _routine(ps: PatchSet, build) -> int:
    a = _Code(ps, ps.next_at())
    a.near = []
    build(a)
    at = ps.place(a.finish())
    assert at == a.at
    return at


def _u32(v: int) -> str:
    return struct.pack("<I", v & 0xFFFFFFFF).hex()


class _Stash:
    """Everything the tab adds to one patch set. Routines are placed before the stubs that call them."""

    def __init__(self, ps: PatchSet) -> None:
        self.ps = ps
        ps.writable = True
        rows = b"".join(struct.pack("<BBBBII4x", s[0], s[1], s[2], s[3], *r) for s, r in zip(SLOTS, RECORDS))
        self.table = ps.place(rows, align=16)
        # scratch data
        self.pages_var = ps.place(bytes(4), align=4)
        self.prompt_entry = ps.place(bytes(4), align=4)
        self.prompt_player = ps.place(bytes(8), align=8)
        self.page_hint = ps.place(bytes(32), align=8)
        self.prompt = ps.place(bytes(192), align=8)
        self.skill_record = ps.place(bytes(0x80), align=8)
        text = {"stash": "Stash", "swap": "Swap ", "for": " for {c2}%s{c8}", "switch": "Switch to {c2}%s{c8}", "to_stash": "Change to Stash with",
                "to_magic": "Change to Magic with", "page": "Page ", "next": ", next with", "back": ", back with"}
        self.text = {k: ps.place(v.encode("ascii") + b"\0", align=4) for k, v in text.items()}
        self.skills = _routine(ps, self._skills)
        self.entry = _routine(ps, self._entry)
        self.record = _routine(ps, self._record)
        self.pages = _routine(ps, self._pages)
        self.swap = _routine(ps, self._swap)
        self.append = _routine(ps, self._append)
        self.number = _routine(ps, self._number)

    # -- routines --------------------------------------------------------------------------------------------------

    def _skills(self, a: _Code) -> None:
        """rcx = player -> rax = bit set of the skill ids that can be switched to. Keeps rcx."""
        a.raw("8B4164 83F8" + f"{CLASSES:02X}")             # mov eax,[rcx+0x64]; cmp eax,CLASSES
        a.jcc_near(JAE, "none")
        a.raw("6BC006 440FB694017E000000")                  # imul eax,eax,6; movzx r10d, byte [rcx+rax+0x7E]   the current skill
        a.raw("41B9" + _u32(1 << CHARGE))                   # mov r9d, bit(Charge)
        a.to("4C8B1D", STATE_PTR)                           # mov r11,[rip+state]
        a.raw("31D2")                                       # xor edx,edx          class k
        a.label("class")
        a.raw("6BC206 440FB6840180000000 4585C0")           # imul eax,edx,6; movzx r8d, byte [rcx+rax+0x80] (job level); test r8d,r8d
        a.jcc_near(JZ, "next")
        for offset, level in ((CLASS_SKILL_A, 1), (CLASS_SKILL_B, 3)):
            if level > 1:
                a.raw("4183F8" + f"{level:02X}")            # cmp r8d,level
                a.jcc_near(JB, "next")
            a.raw("69C2" + _u32(2 * 0x7B8))                 # imul eax,edx,0xF70
            a.raw("410FB68403" + _u32(offset))              # movzx eax, byte [r11+rax+offset]
            a.raw("83F8" + f"{SKILL_LIMIT:02X}")
            a.jcc_near(JAE, f"past{level}")
            a.raw("490FABC1")                               # bts r9,rax
            a.label(f"past{level}")
        a.label("next")
        a.raw("FFC2 83FA" + f"{CLASSES:02X}")               # inc edx; cmp edx,CLASSES
        a.jcc_near(JB, "class")
        a.raw("4C0B89" + _u32(BLOCK_AT + SKILLS_AT))        # or r9,[rcx+stashed skills]
        a.raw("490FBAF100 4183FA40")                        # btr r9,0; cmp r10d,64
        a.jcc_near(JAE, "done")
        a.raw("4D0FB3D1")                                   # btr r9,r10           not the one in use
        a.label("done")
        a.raw("4C89C8 C3")                                  # mov rax,r9
        a.label("none")
        a.raw("31C0 C3")

    def _entry(self, a: _Code) -> None:
        """rcx = player, edx = index -> eax = entry (0 past the end), r8d = number of entries. Keeps rcx, rbx, rsi, rdi, r12-r14."""
        a.raw("53 56 57 4154 4155 4156")
        a.raw("4189D4 4531ED 4531F6")                       # mov r12d,edx; xor r13d,r13d (count); xor r14d,r14d (result)
        a.raw("83797000")                                   # cmp dword [rcx+0x70],0       humans only
        a.jcc_near(JNZ, "out")
        a.raw("80B9A604000000")                             # cmp byte [rcx+0x4A6],0       not a special player
        a.jcc_near(JA, "out")
        a.rip("488D35", self.table)                         # lea rsi,[rip+table]
        a.raw("31DB")                                       # xor ebx,ebx                  kind
        a.label("kind")
        a.raw("0FB64601 440FB60C01")                        # eax = player byte; r9d = the id worn
        a.raw("440FB65603 0FB64602")                        # r10d = limit; eax = bitmap offset
        a.raw("4C8D9C01" + _u32(BLOCK_AT))                  # lea r11,[rcx+rax+BLOCK_AT]
        a.raw("BA01000000")                                 # mov edx,1
        a.label("id")
        a.raw("410FA313")                                   # bt [r11],edx
        a.jcc_near(JAE, "next")
        a.raw("4439CA")                                     # cmp edx,r9d
        a.jcc_near(JZ, "next")                              # the one worn is not listed
        a.raw("4539E5")                                     # cmp r13d,r12d
        a.jcc_near(JNZ, "count")
        a.raw("8D4301 C1E008 09D0 4189C6")                  # r14d = (kind+1) << 8 | id
        a.label("count")
        a.raw("41FFC5")
        a.label("next")
        a.raw("FFC2 4439D2")                                # inc edx; cmp edx,r10d
        a.jcc_near(JB, "id")
        a.raw("4883C610 FFC3 83FB" + f"{len(SLOTS):02X}")   # add rsi,16; inc ebx; cmp ebx,kinds
        a.jcc_near(JB, "kind")
        a.sub(self.skills)
        a.raw("4989C3 BA01000000")                          # mov r11,rax; mov edx,1
        a.label("skill")
        a.raw("490FA3D3")                                   # bt r11,rdx
        a.jcc_near(JAE, "skill_next")
        a.raw("4539E5")
        a.jcc_near(JNZ, "skill_count")
        a.raw("41BE" + _u32(SKILL_KIND << 8) + "4109D6")    # mov r14d,kind << 8; or r14d,edx
        a.label("skill_count")
        a.raw("41FFC5")
        a.label("skill_next")
        a.raw("FFC2 83FA" + f"{SKILL_LIMIT:02X}")
        a.jcc_near(JB, "skill")
        a.label("out")
        a.raw("4489F0 4589E8")                              # mov eax,r14d; mov r8d,r13d
        a.raw("415E 415D 415C 5F 5E 5B C3")

    def _record(self, a: _Code) -> None:
        """eax = entry -> rax = a record with the icon at +2 and the name at +0x14 (0 for no entry). Keeps rcx."""
        a.raw("85C0")
        a.jcc_near(JZ, "none")
        a.raw("89C2 C1EA08 0FB6C0")                         # mov edx,eax; shr edx,8 (kind); movzx eax,al (id)
        a.to("4C8B05", STATE_PTR)                           # mov r8,[rip+state]
        a.raw("83FA" + f"{SKILL_KIND:02X}")
        a.jcc_near(JZ, "skill")
        a.raw("FFCA C1E204")                                # dec edx; shl edx,4
        a.rip("4C8D0D", self.table)                         # lea r9,[rip+table]
        a.raw("4901D1 410FAF4108 418B5104")                 # add r9,rdx; imul eax,[r9+8]; mov edx,[r9+4]
        a.raw("4801D0 4C01C0 C3")                           # rax = state + table + id * stride
        a.label("skill")
        a.raw("69C0" + _u32(BATTLE_SKILL_SIZE) + "4C01C0 4805" + _u32(BATTLE_SKILLS))       # rax = the skill's name
        a.rip("4C8D0D", self.skill_record)                  # lea r9,[rip+scratch record]
        a.raw("6641C74102" + struct.pack("<H", SKILL_ICON).hex())                           # mov word [r9+2],icon
        a.raw("31D2")
        a.label("copy")
        a.raw("448A0410 4584C0")                            # mov r8b,[rax+rdx]; test r8b,r8b
        a.jcc_near(JZ, "suffix")
        a.raw("4588441114 FFC2 83FA30")                     # mov [r9+rdx+0x14],r8b; inc edx; cmp edx,0x30
        a.jcc_near(JB, "copy")
        a.label("suffix")
        a.raw("49B8" + b" (skill)".hex() + "4D89441114")    # mov r8," (skill)"; mov [r9+rdx+0x14],r8
        a.raw("41C644111C00 4C89C8 C3")                     # terminate; mov rax,r9
        a.label("none")
        a.raw("31C0 C3")

    def _pages(self, a: _Code) -> None:
        """rcx = player -> eax = stash pages (at least 1), r8d = number of entries. Keeps rcx."""
        a.raw("51 31D2")
        a.sub(self.entry)
        a.raw("418D40" + f"{PER_PAGE - 1:02X}" + "31D2 B9" + _u32(PER_PAGE) + "F7F1 85C0")     # eax = ceil(r8d / 12)
        a.jcc_near(JNZ, "done")
        a.raw("B801000000")
        a.label("done")
        a.raw("59 C3")

    def _swap(self, a: _Code) -> None:
        """rcx = player, eax = entry: wear it; what was worn enters the stash."""
        a.raw("89C2 C1EA08 0FB6C0")                         # edx = kind, eax = id
        a.raw("83FA" + f"{SKILL_KIND:02X}")
        a.jcc_near(JZ, "skill")
        a.raw("FFCA C1E204")
        a.rip("4C8D05", self.table)                         # lea r8,[rip+table]
        a.raw("4901D0 410FB65002")                          # add r8,rdx; edx = bitmap offset
        a.raw("4C8D8C11" + _u32(BLOCK_AT))                  # lea r9,[rcx+rdx+BLOCK_AT]
        a.raw("410FB65001 440FB61411")                      # edx = player byte; r10d = the id worn
        a.raw("410FB301 4585D2")                            # btr [r9],eax; test r10d,r10d
        a.jcc_near(JZ, "wear")
        a.raw("453A5003")                                   # cmp r10b,[r8+3]
        a.jcc_near(JAE, "wear")
        a.raw("450FAB11")                                   # bts [r9],r10d
        a.label("wear")
        a.raw("880411 C3")                                  # mov [rcx+rdx],al
        a.label("skill")
        a.raw("8B5164 83FA" + f"{CLASSES:02X}")             # mov edx,[rcx+0x64]
        a.jcc_near(JAE, "done")
        a.raw("6BD206 4C8D44117E 410FB610")                 # r8 = the class's equipped skill byte; edx = its value
        a.raw("448D4AFF 4183F9" + f"{SKILL_LIMIT - 1:02X}")     # lea r9d,[rdx-1]; cmp r9d,limit-1
        a.jcc_near(JAE, "set")
        a.raw("480FAB91" + _u32(BLOCK_AT + SKILLS_AT))      # bts qword [rcx+stashed skills],rdx
        a.label("set")
        a.raw("418800")                                     # mov [r8],al
        a.label("done")
        a.raw("C3")

    def _append(self, a: _Code) -> None:
        """Copy the string at r10 to r9 (without the terminator); r9 ends after it. Uses al."""
        a.label("loop")
        a.raw("418A02 84C0")
        a.jcc_near(JZ, "done")
        a.raw("418801 49FFC2 49FFC1")
        a.jmp("loop")
        a.label("done")
        a.raw("C3")

    def _number(self, a: _Code) -> None:
        """Write eax (below 100) in decimal at r9."""
        a.raw("31D2 B90A000000 F7F1 85C0")
        a.jcc_near(JZ, "ones")
        a.raw("0430 418801 49FFC1")
        a.label("ones")
        a.raw("80C230 418811 49FFC1 C3")

    def _if_stash(self, a: _Code, label: str) -> None:
        """Jump to `label` when the bag shows a stash tab. For the item grid, which is not given the bag state: r11 = the state afterwards."""
        a.to("4C8B1D", BAG_STATE_PTR)                       # mov r11,[rip+bag state]
        a.raw("41837B1002")                                 # cmp dword [r11+0x10],2
        a.jcc_near(JAE, label)

    def _text(self, a: _Code, lea: str, name: str) -> None:
        a.rip(lea, self.text[name])

    # -- stubs, each one in place of instructions of the bag -----------------------------------------------------------

    def _row(self, a: _Code) -> None:
        """Item grid, start of a row (r15 = player, r14d = row): for a stash tab, rcx = the row's record."""
        self._if_stash(a, "stash")
        a.raw("4180BFA604000000")                           # the displaced test of a special player
        a.jcc_near(JA, "empty")
        a.skip_return(5)
        a.label("empty")
        a.skip_return(0x5B)                                 # 0x14022D800: an empty row
        a.label("stash")
        a.raw("4C89F9 418B5310 83EA02 6BD20C 4401F2")       # rcx = player; edx = (tab-2)*12 + row
        a.sub(self.entry)
        a.sub(self.record)
        a.raw("4885C0")
        a.jcc_near(JZ, "empty")
        a.raw("4889C1")
        a.skip_return(0x33)                                 # 0x14022D7D8: draw the record in rcx

    def _usable(self, a: _Code) -> None:
        """Entry of the "can this slot be used" function (rcx = bag state, edx = slot): a stash entry can, an empty stash row cannot."""
        a.raw("83791002")
        a.jcc_near(JAE, "stash")
        a.raw("48895C2410 C3")                              # the displaced mov [rsp+8],rbx
        a.label("stash")
        a.raw("52 51 4883EC20")                             # push rdx; push rcx; sub rsp,0x20
        a.to("E8", CURRENT_PLAYER)
        a.raw("4889C1 4C8B442420 418B5010 83EA02 6BD20C 03542428")      # rcx = player; edx = (tab-2)*12 + slot
        a.raw("837C24280C")
        a.jcc_near(JAE, "no")
        a.sub(self.entry)
        a.raw("85C0")
        a.jcc_near(JZ, "no")
        a.raw("31C0")
        a.jmp("done")
        a.label("no")
        a.raw("B801000000")
        a.label("done")
        a.raw("4883C430 4883C408 C3")                       # drop the frame and the return into the function: back to its caller

    def _prompt_record(self, a: _Code) -> None:
        """Item grid, before the prompt: for a stash tab, rsi = the record under the cursor."""
        self._if_stash(a, "stash")
        a.raw("4863442458 C3")                              # the displaced movsxd rax, the cursor
        a.label("stash")
        a.raw("8B442458 83F80C")
        a.jcc_near(JAE, "none")
        a.raw("418B5310 83EA02 6BD20C 01C2 488B4C2460")     # edx = index; rcx = player
        a.sub(self.entry)
        a.rip("8905", self.prompt_entry)
        a.rip("48890D", self.prompt_player)
        a.sub(self.record)
        a.raw("4885C0")
        a.jcc_near(JZ, "none")
        a.raw("4889C6")
        a.skip_return(0x41)                                 # 0x14022D929: go on to the prompt
        a.label("none")
        a.raw("48810424" + _u32(0x14022DBAB - 0x14022D8E8) + "C3")

    def _flag(self, a: _Code) -> None:
        """Item grid: the special description of some items (test byte [rax],2; je) is never taken for a stash tab."""
        self._if_stash(a, "plain")
        a.raw("F60002")
        a.jcc_near(JZ, "plain")
        a.raw("C3")
        a.label("plain")
        a.skip_return(0x3B)

    def _format(self, a: _Code) -> None:
        """Item grid: rdx = the prompt's format. r8 (the name of the entry) is kept."""
        self._if_stash(a, "stash")
        a.to("488D15", USE_PROMPT)
        a.raw("C3")
        a.label("stash")
        a.rip("8B05", self.prompt_entry)                    # mov eax, entry
        a.rip("4C8B0D", self.prompt_player)                 # mov r9, player
        a.to("4C8B15", STATE_PTR)                           # mov r10, state
        a.raw("89C2 C1EA08 4531DB")                         # edx = kind; r11 = name of what is worn now, or 0
        a.raw("83FA" + f"{SKILL_KIND:02X}")
        a.jcc_near(JZ, "skill")
        a.raw("FFCA C1E204")
        a.rip("488D05", self.table)
        a.raw("4801D0 0FB65001 410FB61411 85D2")            # rax = table row; edx = the id worn
        a.jcc_near(JZ, "compose")
        a.raw("3A5003")
        a.jcc_near(JAE, "compose")
        a.raw("0FAF5008 448B5804 4901D3 4D01D3 4983C314")   # r11 = state + table + id * stride + 0x14
        a.jmp("compose")
        a.label("skill")
        a.raw("418B4164 83F8" + f"{CLASSES:02X}")
        a.jcc_near(JAE, "compose")
        a.raw("6BC006 410FB644017E 8D50FF 83FA" + f"{SKILL_LIMIT - 1:02X}")
        a.jcc_near(JAE, "compose")
        a.raw("69C0" + _u32(BATTLE_SKILL_SIZE) + "4C01D0 4C8D98" + _u32(BATTLE_SKILLS))
        a.label("compose")
        a.rip("488D15", self.prompt)                        # rdx = the buffer
        a.rip("4C8D0D", self.prompt)                        # r9 = write position
        a.raw("4D85DB")
        a.jcc_near(JZ, "switch")
        self._text(a, "4C8D15", "swap")
        a.sub(self.append)
        a.raw("4D89DA")                                     # mov r10,r11
        a.sub(self.append)
        self._text(a, "4C8D15", "for")
        a.sub(self.append)
        a.jmp("end")
        a.label("switch")
        self._text(a, "4C8D15", "switch")
        a.sub(self.append)
        a.label("end")
        a.raw("41C60100 C3")

    def _title(self, a: _Code) -> None:
        """Draw function (r14 = bag state, r15 = player): rax = the tab's title. With more than one stash page, "Stash" stays short (a longer
        title runs under the tab arrow) and the page number goes into the hint line, composed here as "Page 1/2, next with"."""
        a.raw("49634610 83F802")                            # movsxd rax,[r14+0x10]
        a.jcc_near(JAE, "stash")
        a.to("488D0D", TAB_TITLES)
        a.raw("488B04C1 C3")
        a.label("stash")
        a.raw("4C89F9")
        a.sub(self.pages)
        a.rip("8905", self.pages_var)
        a.raw("83F801")
        a.jcc_near(JBE, "title")
        a.rip("4C8D0D", self.page_hint)
        self._text(a, "4C8D15", "page")
        a.sub(self.append)
        a.raw("418B4610 FFC8")                              # eax = page number = tab - 1
        a.sub(self.number)
        a.raw("41C6012F 49FFC1")                            # "/"
        a.rip("8B05", self.pages_var)
        a.sub(self.number)
        self._text(a, "4C8D15", "next")
        a.rip("8B05", self.pages_var)
        a.raw("41394610")                                   # cmp [r14+0x10],eax
        a.jcc_near(JBE, "tail")
        self._text(a, "4C8D15", "back")
        a.label("tail")
        a.sub(self.append)
        a.raw("41C60100")
        a.label("title")
        self._text(a, "488D05", "stash")
        a.raw("C3")

    def _hint_button(self, a: _Code) -> None:
        """In place of the call that writes the hint's button icon (r8d = x): the right button on the Magic tab and before a further page."""
        a.raw("41837E1001")
        a.jcc_near(JB, "go")
        a.jcc_near(JZ, "right")
        a.rip("8B05", self.pages_var)
        a.raw("41394610")                                   # cmp [r14+0x10],eax       tab <= pages: there is a next page
        a.jcc_near(JA, "back")
        a.label("right")
        a.to("488D15", BUTTON_RIGHT)
        a.raw("41B8A2010000")
        a.jmp("go")
        a.label("back")
        a.raw("4181C008000000")                             # "Change to Magic with" is as long as the Stash text: clear of the button
        a.label("go")
        a.to("E9", FORMAT_APPEND)

    def _hint_text(self, a: _Code) -> None:
        """In place of the call that writes the hint's words; the two string arguments are at [rsp+0x28] and [rsp+0x40] here."""
        a.raw("41837E1001")
        a.jcc_near(JB, "go")
        a.jcc_near(JA, "stash")
        self._text(a, "488D05", "to_stash")
        a.raw("41B8CD000000 C7442430CB000000")              # the positions the Items tab uses
        a.jmp("store")
        a.label("stash")
        a.rip("8B05", self.pages_var)
        a.raw("83F801")
        a.jcc_near(JA, "paged")
        self._text(a, "488D05", "to_magic")
        a.jmp("store")
        a.label("paged")
        a.rip("488D05", self.page_hint)
        a.label("store")
        a.raw("4889442428 4889442440")
        a.label("go")
        a.to("E9", FORMAT_APPEND)

    def _sync(self, a: _Code) -> None:
        """Draw function, before it reads the cursor (r9 = grid node): give the grid the number of entries of the stash page."""
        a.raw("41837E1002")
        a.jcc_near(JB, "done")
        a.raw("4151 4C89F9")
        a.sub(self.pages)
        a.raw("4159 418B5610 83EA02 39C2")                  # edx = page
        a.jcc_near(JB, "ok")
        a.raw("8D50FF 8D4801 41894E10")                     # the last page is gone: step back
        a.label("ok")
        a.raw("6BD20C 4489C0 29D0 83F80C")                  # eax = entries on this page
        a.jcc_near(JBE, "count")
        a.raw("B80C000000")
        a.label("count")
        a.raw("418981D0020000 85C0")
        a.jcc_near(JNZ, "have")
        a.raw("41C781E0020000FFFFFFFF")
        a.jmp("done")
        a.label("have")
        a.raw("418B89E0020000 83F9FF")
        a.jcc_near(JNZ, "bound")
        a.raw("41C781E002000000000000")
        a.jmp("done")
        a.label("bound")
        a.raw("39C1")
        a.jcc_near(JB, "done")
        a.raw("FFC8 418981E0020000")
        a.label("done")
        a.raw("418B81E0020000 C3")                          # the displaced mov eax,[r9+0x2e0]

    def _tab(self, a: _Code) -> None:
        """A tab button (r8d = +1 or -1, rdi = bag state, r14 = grid node): Items, Magic, then the stash pages."""
        a.raw("53 56 4883EC28 488BB42498000000 4489C3")     # rsi = player; ebx = step
        a.raw("31D2 448D4264")                              # the tab sound
        a.to("488B0D", SOUND_PTR)
        a.to("E8", PLAY_SOUND)
        a.raw("4889F1")
        a.sub(self.pages)
        a.raw("8B5710 01DA")                                # edx = the new tab
        a.jcc_near(JS, "out")
        a.raw("FFC0 39C2")                                  # the last tab = pages + 1
        a.jcc_near(JG, "out")
        a.raw("895710 41C786E002000000000000 83FA02")
        a.jcc_near(JAE, "stash")
        a.raw("89D3 4889F1")
        a.to("E8", CLASS_OF)
        a.raw("0FB68418F4060000")                           # items: class + 0x6F4, magic: + 0x6F5
        a.jmp("set")
        a.label("stash")
        a.raw("83EA02 6BD20C 4489C0 29D0 83F80C")
        a.jcc_near(JBE, "set")
        a.raw("B80C000000")
        a.label("set")
        a.raw("418986D0020000 85C0")
        a.jcc_near(JNZ, "out")
        a.raw("41C786E0020000FFFFFFFF")
        a.label("out")
        a.raw("4883C428 5E 5B C3")

    def _confirm(self, a: _Code) -> None:
        """Confirm on a tab other than Items and Magic (jumped to): open the Yes/No box if the cursor is on an entry."""
        a.raw("488B4C2458 8B8520080000 83F80C")             # rcx = player; eax = cursor
        a.jcc_near(JAE, "no")
        a.raw("8B5710 83EA02 6BD20C 01C2")
        a.sub(self.entry)
        a.raw("85C0")
        a.jcc_near(JZ, "no")
        a.raw("448B8D20080000")                             # r9d = cursor
        a.to("E9", 0x14022D58F)
        a.label("no")
        a.to("E9", 0x14022D5D0)

    def _yes(self, a: _Code) -> None:
        """Yes in the box (rdi = bag state): for a stash tab, swap and close the box."""
        a.raw("837F1002")
        a.jcc_near(JAE, "stash")
        a.raw("8B5714 488BCF C3")                           # the displaced instructions
        a.label("stash")
        a.raw("4883EC28 488B8C2488000000")                  # rcx = player
        a.raw("8B5710 83EA02 6BD20C 035714 837F140C")
        a.jcc_near(JAE, "close")
        a.sub(self.entry)
        a.raw("85C0")
        a.jcc_near(JZ, "close")
        a.sub(self.swap)
        a.raw("BA01000000 448D4263")
        a.to("488B0D", SOUND_PTR)
        a.to("E8", PLAY_SOUND)
        a.label("close")
        a.raw("4883C428 4883C408")                          # and drop the return address
        a.to("E9", 0x14022CDC0)                             # the game's own "close the box"

    # -- the edits -----------------------------------------------------------------------------------------------------

    def apply(self) -> None:
        ps = self.ps
        hex_ = bytes.fromhex

        def rel(va: int, target: int) -> bytes:
            return b"\xE8" + struct.pack("<i", target - (va + 5))

        def hook(va: int, old: bytes, build) -> None:
            ps.call(va, old, _routine(ps, build))

        hook(0x14022D7A0, hex_("4180BFA6040000007756"), self._row)
        hook(0x14022BF90, hex_("48895C2408"), self._usable)
        hook(0x14022D8E3, hex_("4863442450"), self._prompt_record)
        hook(0x14022DA09, hex_("F60002743B"), self._flag)
        hook(0x14022DA6F, hex_("488D154AB33700"), self._format)
        hook(0x14022B728, hex_("49634610488D0DDDD22800488B04C1"), self._title)
        hook(0x14022B7F1, rel(0x14022B7F1, FORMAT_APPEND), self._hint_button)
        hook(0x14022B83B, rel(0x14022B83B, FORMAT_APPEND), self._hint_text)
        hook(0x14022B1BA, hex_("418B81E0020000"), self._sync)
        hook(0x14022CDF0, hex_("8B5714488BCF"), self._yes)

        # the tab buttons: two entries of one routine, each followed by a jump to the function's end
        tab = _routine(ps, self._tab)
        for va, step, old in ((0x14022D3BE, 1, "8B5F1033D2448D4264" "48"), (0x14022D3FD, -1, "8B5F1033D2448D4264" "48")):
            def entry(a: _Code, step=step) -> None:
                a.raw("41B8" + _u32(step))
                a.code += b"\xE9" + struct.pack("<i", tab - (a.at + len(a.code) + 5))
            jump = b"\xE9" + struct.pack("<i", 0x14022D5E7 - (va + 10))
            ps.call(va, hex_(old), _routine(ps, entry), pad=jump)

        ps.jump(0x14022D4EB, hex_("0F85DF000000"), _routine(ps, self._confirm), opcode=b"\x0F\x85")

        # the draw function: tabs past 1 use the item grid and its 12-cell frame
        ps.replace(0x14022B88F, hex_("7535"), hex_("751B"))
        ps.replace(0x14022B247, hex_("448B4C2468"), hex_("6A0C415990"))


def apply_stash_tab(ps: PatchSet) -> None:
    """Add the Stash tab to the item bag (needs the writable section)."""
    _Stash(ps).apply()


def apply_all(ps: PatchSet) -> None:
    """Capture and the Stash tab (add save_stash.apply_stash_persistence so the stash survives a save)."""
    apply_equipment_stash(ps)
    apply_stash_tab(ps)
