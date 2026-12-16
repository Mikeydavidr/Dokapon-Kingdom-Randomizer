# Randomizer design: the big picture

Captured from a brainstorm. Nothing here is promised; it is the map of what we want, what it depends on, and the order to build it.
Facts about the game are in `item-records-and-effects.md`; this file is about the plan. Steam/PC build only.

## 0. Principles

- **Separate identity from behaviour.** An item is a bundle of: *identity* (name, icon, model, description), *stats and price*, and
  *effect* (an ability with odds). Today the game ties all three to one slot id. Every feature below is easier if we can move each
  part independently, so the data model (section 2) comes first.
- **Everything is seeded and logged.** One seed produces one result. Every run writes a spoiler log, and the seed plus the settings
  are summarised in a short hash so two players can check they have the same seed.
- **Logic, not chaos, where the game needs it.** Spaces, shops and monsters control whether the game can be finished. Those features
  go through a validator (section 4) rather than pure random draws.
- **Three tiers everywhere** (from the effects randomizer): *unchanged*, *shuffled* (same pieces, new places) and *randomized*
  (each piece rolls). Per-type percentages, weights and pinning work the same in every feature.
- **Patch code only when data can't do it.** Data edits go into `stageBase_EN.DAT`; code edits are hex mods that go in the slack at
  the end of `.text`, and each is a small, separately testable piece.

## 1. Feature list

### 1.1 Effects (the first big chunk)

a) **Mixed pool.** Effects can cross equipment kinds: a sword with a shield ability, a shield with a weapon ability, an accessory with
   either. Which effects are allowed to cross is a setting (per effect, per direction), because some do not make sense across kinds
   (for example a defender-side effect on a weapon has to fire when the *wielder is hit*).
b) **New effects.** The effect list can grow beyond the 22 weapon, 9 shield and ~10 accessory effects in the base game: new effects
   are small code routines added to a table-driven dispatcher.
c) **Accessories on the same footing.** Accessories get the same randomization tiers, odds control and mixed-pool status as
   weapons and shields. This needs their per-site hard-wired checks replaced with one table (section 2.3).
d) **Candidate new effects.** *Unbreakable* (the item never breaks; for weapons, shields and accessories). More to collect here as
   ideas come up; each needs a hook (section 2.2) and a test.

### 1.2 Equipment

- **Name and look swap (stats stay).** The Dokapon Sword might be Knife tier. Programmatically this is a remap of identity fields,
  not of ids (ids are referenced by shops, events and effect code), so it depends on the identity/stat split.
- **Logic-aware equipment placement.** Items are placed so the game is beatable, but not in vanilla order. For example the first
  shop might sell a cheap weapon that makes grinding that island possible, strong enough to beat the continent's town bosses and
  its roaming monsters. Needs a power model (section 4).
- **Shopkeeper/interior swap.** Enter the weapon shop but see the Magic Shop interior, selling weapons. Presentation (interior,
  keeper) is separate from stock, so this is mostly a mapping from shop to interior scene.

### 1.2b Inventory and breakage

- **Equipment inventory.** Today, picking up a new weapon, shield or accessory forces a choice between it and what you wear, and the
  loser is thrown away. Add a stash so older gear can be kept and re-equipped, since the game breaks equipment often. Open
  questions: where it is stored (the save has fixed fields, so this may need a new save block or reuse of unused ones), how a player
  swaps (a menu entry), a size cap, and what happens to the stash on death or theft. Needs tracing of the pickup prompt and the
  save layout (section 3).
- **Unbreakable.** A new effect (section 1.1, item d) for each equipment kind that stops the item from breaking. Needs tracing of the break
  roll (section 3).

### 1.3 Classes

- Shuffle which abilities belong to which class, then roll or shuffle abilities per class (three tiers).
- Change which three classes you start with (for example Alchemist, Monk, Cleric). With static abilities each class keeps its
  empowered abilities; otherwise they roll or shuffle.
- Randomize per-level stat growth, skill costs and unlock levels.
- **Skill tree (user idea, 2025-11-12):** change the *starting* Battle Skill and which skill each class unlocks. Facts so far: the equipped skill is a per-class
  byte near `player+0x7C` (Thief `+0x8A`) holding a skill id from the stageBase skill table; skills only advance through the job-level prompt; later classes can
  use skills unlocked earlier. To do: find where the prompt picks the next skill (a per-class chain or table), where the starting skill (Charge) is set, and how
  the "unlocked skills" are stored per player. Skill records are `[id][byte][byte][category] name`; e.g. Charge 100/0x19/1, Steal 100/0x0F/1, Rob 50/0x00/2, Waterfall
  100/0x00/3 (meaning of the bytes is not yet verified; the first looks like a chance or cost). A skill's proc odds beyond that are compiled into the code
  (as with weapons and shields), so changing Waterfall's weapon-break chance needs a patch once the roll site is found.
  - **SOLVED (2026-12-15): the skill chain is two ids per class, in stageBase, and the randomizer changes them (`dokapon_rando/skill_tree.py`, `mixed --skill-tree shuffle|random`).**
    A job-level gain runs code at `0x1401957E5..0x14019583A`: every won fight adds 1 to the current job's counter (player `+0x7C + 6*class`: bytes `+0..+3` = flags and the equipped skill at `+2`,
    `+4` = job level 0..5, `+5` = win counter, capped at 99); when the counter reaches the class's wins-per-level (class struct `+0x6F7`: 7 for most classes, 8 for four, 10 for two) the level goes up,
    the counter resets and `[player+0x460] |= 2`. The code after it picks the offered skill from the **class struct** (returned by `0x1401F0650`: `[exe global RVA 0x8A8408] + 0x6070 + (gender + 2*class) * 0x7B8`):
    **job level 1 offers the skill at class `+0x6F8` (A), job level 3 the one at `+0x6FC` (B)**; the other levels offer none. The earlier "12-byte records at `+0x7C`" were really 6-byte per-class records (the dumps
    only looked 12 apart because of the interleaved level and counter bytes). The class struct is filled from a table in stageBase at `0x18388` (current build; found by pattern, so the old build works too): 24 records
    of 12 bytes, `3C 00 00 00 | class | gender | class+1 | skill A | skill B | field value | 0x64 | 00`, both genders identical (Warrior `... 00 00 01 02 03 19 64 00`: Muscle at level 1, Overload at level 3).
    Vanilla: Warrior Muscle/Overload, Magician Meditate/Restrict, Thief Steal/Escape, Cleric Heal/Prayer, Spellsword Chakra/Pierce, Alchemist Alchemy/Debug, Ninja Sneak Hit/Decoy, Monk Soul Fire/Afterburn,
    Acrobat Play Dumb/????, Robo Knight Copy/Harden, Hero Glory/Guard, Afro Delete/Delete (class 11 is left alone). The "field value" (0x19..0x1E, class struct `+0x700`) is unexplained and untouched. The start skill (Charge)
    is not in this table. **Played:** with `--skill-tree shuffle --seed 11` the live class structs held the shuffled ids (Warrior 33/7) and a Level 1 Warrior's first job level-up offered "Charge to ????" (vanilla: Muscle).
    The yes/no handling of that prompt is two dialogs ("Forget your current skill for X?", then "Are you sure you don't want to change?" after a No); I answered both wrongly and did not see the new id stored, so the accept path is unverified.
  - **Player struct, by save key (2026-12-15; research for an inventory system, from the save writer at `0x1400A9000..0x1400AAF80` and the loader at `0x1400AB000..`):** the game saves a player as a *string-keyed tree* (the keys are
    plain strings in the exe, `mJobRecord`, `mEqList` ...), one writer and one reader function. Keys and the player offsets they read: `mDownCt`/`mChargeCt` (fight counters), `mParam` (+0x24..), `mAddAp` +0x44, `mCopyAp` +0x4E,
    `mPadPort` +0x58, `mIdx` +0x5C, `mSexID` +0x60, `mClassID` +0x64, `mColorID` +0x68, `mFaceGrpID` +0x6C, `mCpuLevel` +0x70, **`mWigBit` +0x74** (hairstyle unlock bits), **`mTutorialBit` +0x78**, **`mJobRecord` +0x7C** (the 6-byte per-class
    records, a loop), **`mEqList` +0xBE** (four bytes: weapon, shield, accessory and a fourth, +0xC1, that nothing visible uses), `mOffnsMgc` +0xC2, `mDffnsMgc` +0xC3, **`mBag` +0xC4** and a second `mBag` container at +0x160 (both
    empty in the autosave; **correction, see "Item list and shop, first result" below: the bag is a flat array, 12 slots of 12 bytes from +0xC4, and the magic list is 12 bytes of spell ids at +0x154; +0x160 is just magic slot 12**), `mGold` +0x1FC, `mAlchemy`, `mSpecialty`, `mSteal`, `mExp`, `mName`, `mPrankName`, `mCondition`, `mAbility`, `mLevel` ... **Correction:** the dword at
    `+0x78` that earlier notes call "job level and flags" is the tutorial bitset (its low bits change when a tutorial or first-time screen is shown); the job level and win counter are in the `mJobRecord` records. Consequences for an inventory: the save
    format is extensible in principle (adding a key means one more write call in the writer and one read call in the loader, and the reader has to tolerate old saves without the key, which is not yet checked), the game already has per-player bag containers that
    are saved, and a few persisted spare bits exist (`+0xC1`, parts of `mWigBit`/`mTutorialBit`) but they are too small for a stash.
  - **Event system, first look (2026-12-15):** the turn-event dispatcher `0x1400B4140` takes an event object `rcx`; the event id is `[rcx+0x48]` (valid below 0x6F), the type letter of the event is the byte at `[rcx + id*24 + 0x18F8]` (range 0x41..0x79), and a
    57-entry jump table sends each type to a handler that is called with `rcx` and `rcx+0x26C8`. So board events are *data-selected handlers*: a new event behaviour is either a new data entry that reuses a handler type, or a new handler (a hook in that jump
    table, like the dispatcher hooks already built). The prompts (pickup "Take equipment!", the battle-skill change, Yes/No dialogs) are messages from stageBase shown by such handlers, not a bytecode script I could find; the large switch at `0x14033A0EC` is the *battle
    animation* script decoder. Not yet known: which handler types show a menu, how a Yes/No or list prompt is requested from code, and which object `rcx` is (it is not the state base `players.py` finds; a dump of `B+0x18F8` showed unrelated board records).
  - **Prompt trace, first result (2026-12-15, `tools/live/prompt_trace.py`: a hardware read watchpoint on the heap copy of "Move to this space?", walked a piece to the end of its move):** the text pool is read by **one** function, `0x1400B3A00`
    (922 bytes; it formats a prefix with the sprintf-like `0x14003A060`, then copies the message with a byte loop at `0x1400B3B20`), and it ran about 30 times a second while the prompt was up, so the UI redraws its message every frame (immediate mode),
    not once per prompt. Its only direct caller is a 236-byte per-frame update at `0x1401AD5B0` that works on a window object at `[global]+0x228` (state at `+0x10`, message index at `+0x14`, a fade timer float at `+0x12A4`) and draws a dimming rectangle
    (`0x1402C3A10`). That update has no direct caller either: it is registered as a callback by a 3447-byte setup function at `0x1401ADAB0` (`lea` at `0x1401AE5A9`). So the UI is **scenes that register update/draw callbacks**; I found no small "show a Yes/No" or "show a list" call.
    The stack candidates the tool prints are noisy (stale return addresses); use `tools/live/static_funcs.py` (function bounds from `.pdata`) and the caller search instead. The tool left eight threads with armed watchpoints after the detach (a warning it prints); restart the game afterwards.
    Consequences: (1) the **text fetch is one choke point**, so a hook there could substitute any message (for example item descriptions for carried effects) without touching stageBase; (2) a new menu cannot be a few instructions: it needs either a copy of an existing list scene's
    setup and callbacks with different data, or a new scene written in machine code. The shop, the item-use list and the equipment pickup prompt are the candidates to read next.
  - **Item list and shop, first result (2026-12-15; a new game, `tools/live/itemdump.py`, `watch_bytes.py` read watchpoints on player bytes, a live scan for the shop's stock ids):**
    - **The bag is a flat array.** 12 slots of 12 bytes from player `+0xC4` (the list code steps `0xC`; byte 0 of a slot is the item id, 0 = empty; the other 11 bytes were all 0 and are unused as far as I saw). The **magic** list is 12 single bytes of spell ids at player
      `+0x154` (ids 1..0x28, spell records 0x140 bytes at `B+0x531E8`; id 1 is Magma). `+0x160` is magic slot 12, not a second bag. The item records are **0xED = 237 entries of 0x130 bytes at `B+0x3D580`** (id 1..0xED, hard-coded `cmp eax,0xED`;
      the table is full: the last ids are the Jade ... Black Diamond gems), name at `+0x14`, flags byte at `+0`, a use-type byte at `+0x12`, a u16 at `+2`. `B` is the same pointer `players.py` finds; it equals the exe global at RVA `0x8A8408`, and the calendar is
      at `B+0x1C` (week u16, weekday u16; weekday 0 = Sunday, **all shops are closed on Sunday**, the HUD says so). `itemdump.py` lists the records, shows and fills bags (writing a slot needs the whole 12 bytes cleared, else old bytes sit in the next slot).
    - **The "Bag" scene (O key)** is one object at about `0x14022BF90..0x14022E12B`: `0x14022BF90(menu, slot)` is the "can this slot be used right now" check (menu state at `[menu+0x10]`, 0 = items, 1 = magic), `0x14022D6DC` draws the 2-column item grid
      (slot i is at x = `(i&1)*0xEA+0x65`, y = `(i>>1)*0x22+0x53`; unusable items in red) and `0x14022DC6F` draws the magic grid. Both fetch the **current player** from `0x1401B1450` and read the slot bytes straight from that player struct every frame; none of the
      three has a direct caller (they are registered callbacks, as for the other scenes). Using an item asks "Use the X?" with a Yes/No box; **the Store Warp item takes the piece straight into a shop**, which is the cheap way to reach one in a test.
    - **The shop's buy list is live data too.** The stock the player sees ("Chance Boutique", an item store) is a small heap struct: a u32 count (8) followed by u16 pairs `(item id, 0x05)`: `09 05 0D 05 12 05 15 05 14 05 19 05 1A 05 26 05` for 3 Spinner, Town Warp, Elixir, Soul Mop, Panacea,
      Invigorade, Jesta, Trap (the second byte of each pair, 5 here, is not understood). Overwriting the first pair with item `0x0A` turned the list's first row into "4 Spinner 3500G" at once, **with the price recomputed from the item record**: the grid is redrawn from the array every frame, so
      a different stock is just different bytes. The prompt reader found for the name text was only the text renderer (`0x1404107B5`, `0x1403F9E59`), i.e. the shop list passes `record+0x14` straight through; the item table is used from ~150 places, so it is better reached
      through the accessor `0x1401EE020` than by hooking each user.
    - **What this means for the large tier.** Menus are data-driven and immediate-mode, so a **stash does not need a new UI scene if it is shown through an existing list**: the bag grid (12 slots), or the shop buy list (arbitrary length, scrolls, shows prices, has a Yes/No purchase),
      fed from storage of our own. Equipment is the open problem: weapons, shields and accessories are one byte each in `mEqList`, there is no owned-equipment list anywhere, and the item table is full (237 of 237), so equipment cannot be an *item* without first lifting the `0xED` limit
      (a data table to extend plus every `cmp eax,0xED` site) or a parallel id range with its own record lookup in the draw code. Skills are simpler: the equipped skill is one byte in the class's `mJobRecord`, the offer is one routine, so a "free change" could be a menu entry that
      writes that byte directly. Still unknown: how a shop stock is generated and per-week rotated, what the pair's second byte is, how the save reader copes with an extra key, and whether a custom list can be pushed from outside a registered scene.
  - **Save format test (2026-12-15, `tools/live/savetest.py`; saves are `game%02d.dat` under `%USERPROFILE%\AppData\LocalLow\IDEA FACTORY Co.,Ltd\Dokapon Kingdom Connect\<steam id>\SaveData`, encrypted; the in-game menu X > SAVE writes them, "New File" adds a slot):** I poked marker bytes into a
    live player, saved, restarted the game, loaded and read the bytes back. Results, all for the PC build with the mixed-pool exe:
    - **A new save key is not needed.** The bag (`+0xC4`), the "second bag" container at `+0x160` and the magic list at `+0x154` are all saved and restored, so a stash can ride in them.
    - **The first bag** is saved as a *list of occupied entries*: empty slots are dropped and the rest come back packed to the front (slot 5 came back as slot 1). Of an entry's 12 bytes only **byte 0 (the id), bytes 1, 2, 4, 5 and the dword at 8..11** survive; bytes 3, 6, 7 are
      padding and come back 0. So an entry is `{u8 id; u8 a; u8 b; pad; u8 c; u8 d; pad[2]; u32 e}`, which leaves 8 free persisted bytes per item.
    - **The container at `+0x160`** (12 slots of 12 bytes, up to `+0x1F0`; nothing I opened reads it: the Bag scene and the magic list did not touch it) is saved with the same per-entry layout but **keeps slot positions** (a marker in slot 3 came back in slot 3). **Do not use it as a stash:** it is wiped by the game
      (see "What reads +0x160" below). It would have been 12 slots x 8 free bytes per player.
    - **What reads and writes `+0x160` (2026-12-15, read/write watchpoints on four of its slots while playing a monster fight and a turn):** it is a *temporary* item container, not storage.
      - The only **reader** seen is `0x1401EFD60(player, item id)`, a "how many of this item does the player have" count: it walks the 12 bag slots at `+0xC4` and then the 12 slots at `+0x160` (stride 12; item ids `>= 0x9E` are folded by
        `-0x50` before comparing, a second test call `0x1401EACA0` is applied to the second container's entries), so whatever sits in `+0x160` counts as owned by item checks. Eight call sites (turn/fight code and the event dispatcher side).
      - The only **writer** seen is a per-player reset routine `0x1401F2470` (15 callers, one of them reached from the event dispatcher `0x1400B4140`): it clears the status ailments (`+0x4A2..`), resets `+0x460` bit 0 and `+0x488`, **zeroes `+0x160..+0x1F7`**,
        clears `+0x4E/+0x56` and recomputes HP `+0x3C`. In play, markers written into both players' `+0x160` survived while the fight was going on, and **after Player 1's fight and turn ended Player 1's container was zero while Player 2's markers were
        still there**: it is cleared per player around that player's own turn/fight. So `+0x160` carries "items in effect this turn" (the Spinner/Crystal/Trap kind) and anything parked there is lost at the next reset.
      - Free persistent storage therefore remains only the **first bag** (`+0xC4`, ids + 8 bytes, packed on save) and the **magic list** (`+0x154`, 12 bytes). A larger stash needs new storage of our own (it can be placed in the exe's `.dkmod` section or a heap block, with its own save
        write/read hooks or ride-along in a field the save keeps, e.g. the 8 spare bytes of each bag entry).
    - **The magic list** (12 id bytes at `+0x154`) persists too.
    - **`+0xC1` (the fourth `mEqList` byte) is NOT free storage:** a save with `0x77` there crashed the game on load (the process vanished), while saves with only bag changes loaded. Treat it as an index into something.
    - Operational notes: the confirm dialogs start with the hand on **No** for "overwrite?" (Up, then Enter), but on **Yes** for "The game will be loaded"; from the Load list, E then E returned to the title once, and four Enters from the title then loaded it; a second game instance started
      while another is running exits at once (kill the old one first).
    - Old (non-randomized) saves are not a concern for the project (the user accepts that randomized runs and vanilla saves are not interchangeable), so no loader tolerance work is needed.
  - **Save loader hook test (2026-12-15; `dokapon_rando/save_probe.py`, `tools/testpatch/make_save_probe.py`, `tools/live/probe_read.py`; the first code in the new section that stores to its own data, so `PatchSet` gained `writable` and `reach` (rel32 fixups to .text)):**
    - **The loader's int read is reproducible from our own code.** The full player reader is `0x1400AB770..0x1400ACF4D` (`r14` = the player struct, `r15` = the player's dict). I replaced the mGold store (`0x1400AC10B`, `mov [r14+0x1FC], eax`) by a call into the section. The routine
      builds a std::string key (`0x14002DCD0`), calls the dictionary's operator[] (`0x140030970`), follows `[[slot]]` to the value node and reads its type (`[node+8]`, 2 = int) and value (`[node+0x10]`), then frees the key (`0x14002DC70`). Reading `mGold` through it gave the
      same value the loader had in `eax`, so the call sequence is right.
    - **A key that is not in the save is harmless.** Reading `mStashT` (no save has it) returned a slot whose node pointer is null: no crash, and the routine sees "not there" (my test routine reads it as type -1, value 0). So a new key can be added to the writer without a loader that tolerates it; a reader just
      treats null as 0. (Old saves lacking the key load too, which matters nothing here.)
    - **When the loader runs:** not when the board loads. It runs when **E is pressed on a slot in the Load list**: 68 calls = 17 saves x 4 player slots, the selected save's four players **first** (their gold, 1500 and 1560, came first in my call log), then every other save (the list parses them all). The Yes
      on "The game will be loaded" ran none of the reader, writer or summary functions (execution breakpoints on their entries saw no hits).
    - **Correction and result (second round): bytes written into the parse struct DO reach the live players, if they are written after the loader is done with the player.** My first test put the writes at the mGold store, in the middle of the reader; the later keys
      (mAlchemy, mSpecialty, mExp ... and the online fields up to `+0x4F0`) then overwrote those spots, and my first "live" readings came from `find_base()`, which after a load can return a stale second copy of the state. With the write moved to the end of the reader
      (the stack-cookie `call 0x1403F5710` at `0x1400ACF2D`, hooked with a stub that does its stores and tail-jumps to the cookie check) and the live state read through the exe global (`[exe+0x8A8408]`, now what `players.py` tries first), **five marker dwords at `+0x220`, `+0x270`, `+0x340`, `+0x400` and `+0x4E0` of the
      parsed player arrived in all four live players** (also the two empty slots) and **survived a fight and the turn hand-over** (nothing in the reset routine touched them). The carry is a memcpy of the whole player array (0x1890 bytes from the parse buffer to `B+0x24A0`; CRT memcpy `0x1403F9F40`, seen with
      `watch_bytes.py --addr ... --regs`), so every byte of a player struct is carried, unused or not. A second pair of big copies (0x52F60 and 0x3D9F8 bytes) moves whole state blocks around at the same moment; they are not needed for this.
    - **Consequence for the stash: the reader side is solved.** A tail hook gets `r14` = the parsed player, `r15` = its dict; it can read our own key (the same dictionary call, proven) and store the result into any spare bytes of the struct, from where the game's own copy carries it to the live player. The
      runtime-looking regions that were zero in every player (`+0x26E..0x333`, `+0x338..0x457`) are free at least for the first fight/turn (more play is untested: a whole day, a week, a town or a boss). What is left is the **writer**: a hook in the writer (`0x1400A9F50..0x1400AB765`) that
      reads the spare bytes from the live player and adds the key to the player's dict (clone the `mGold` int writer, or build an array node like `mBag`), then a full save, quit, load round trip. Notes for the next test: the Load list is reached with Enter on CONTINUE, then Enter on **Offline Mode** (a pop-up that also holds the online entry,
      so check the screenshot first), then E on a slot, E on Yes; a launch that is slow makes the first keys vanish.

  - **Which skills the game offers (static reading of the same routine, `0x140195800..0x140195A6E`; not yet played):** there is no per-player "learned skills" list. The offer is recomputed after every fight from the per-class job levels
    (the byte at `player+0x80+6*class`, 0..5; 5 = the job is mastered). Two paths, both ending in `[caller+0xD8]` = the offered skill id (0 = no offer; an offer equal to the current skill is dropped):
    (1) **a job level was just gained:** level 1 offers the *current* class's skill A, level 3 its skill B (what was played above);
    (2) **no level gained:** a roll against the game's RNG table, `roll % 101 < 25` (a 25% chance per fight; a debug flag `[global+0x160] & 0x40` skips the roll), then the routine walks classes 0..10, and for every class whose
    job level is 5 (mastered) puts that class's skill A and skill B (class struct `+0x6F8` / `+0x6FC`, for the player's gender; zero ids skipped) on a list, and picks one entry uniformly (`rng % count`). So a skill joins the
    later-offer pool only when its class is **mastered**, and then both of that class's skills join together; the skills of a class at level 1..4 are not re-offered. Because the pool is built from the class table, shuffling the
    table (`skill_tree.py`) changes the pool with no further patch. The pool and the 25% are code/data I have not changed; a randomizer could change the chance (the compare at `0x140195947`, `cmp r8w, 0x19`) or the mastered
    requirement (`cmp byte [rdi], 5` at `0x140195973`). Unplayed check: poke a class's job level byte to 5 and win fights, expecting an offer from that class's two skills about one fight in four.
  - **Where data patches have to go (2026-12-15): into `assets/Data_eng.cpk`, not the loose `assets/Data_eng/dataSeq_EN/stageBase_EN.DAT`.** The game ignores the loose file: a same-length text edit left no trace in memory (the original text was there), and the archive holds
    stageBase raw at offset 8192, byte for byte the extracted file. `mixed.install_to` used to copy the data file loose, so the mixed pool's data side (carrier chance bytes, the weapon odds fill) never reached the game, which fits every carried-effect test needing
    `item_poke ... 0x139 101`. It now writes the file into the archive in place (`cpk.locate` finds it by its first and last 4 KB, `patcher.install_inside` keeps an `.dkrando-orig` copy of the whole archive and the manifest entry, `restore` puts it back). Same size only. Earlier results
    that poked every value live are unaffected; runs that relied on the data file (none that I know of) would have used vanilla data.
  - **Skill-tree trace, first pass (2025-11-17, static + the live dumps).** (1) The player's class data repeats in **12-byte records starting at `player+0x7C`**:
    `[01 01 <equipped skill id> 00] [..4 bytes..] [..4 bytes..]`; the skill byte is offset 2 (record 0 `+0x7E`, record 1 `+0x8A`). A Charge to Steal upgrade changed record 1; a Charge to
    Muscle upgrade changed record 0. Which record belongs to which class is not yet known (a Thief had its Steal in record 1, so records are not simply indexed by the stageBase class id
    Warrior 0, Magician 1, Thief 2, Cleric 3 ...; they may be indexed by the player's class slot). (2) The first dword at `player+0x78` holds the job level in bits 4-11 (`0x25` = level 2
    plus flags). (3) stageBase has the class list (names at `0x182BC..`, id then name, ids 0.. in the order Warrior, Magician, Thief, Cleric, Spellsword, Alchemist, Ninja, Monk) and the class
    stat rows (`0xCD60..`, each class twice, then growth bytes), and the skill table (`0x159F0..`, Charge 1 ... Delete/Strikeout), but **no class-to-skill link has been found in the data**:
    the chain and unlock levels are probably in code or in a table I have not located. Dead end avoided: matches for `[reg+idx*8+0x78]` in the exe are UI widget arrays, not the player.
    **Exe and data search (2025-11-17):** the skill prompts are scripted text in stageBase (`0x36568` "You've already learned a battle skill...", `0x365B4` "Do you want to change the battle skill
    from {v30} to {v31}?", `0x36604` "Your new battle skill is {v31}!", `0x480B0` "{v30} mastered the {v31} job!"; help text: "Different jobs gain different skills", "6 levels for each job"), with the
    old and new skill passed as script variables 30 and 31. The exe has only UI strings for Battle/Field/Monster Skill. A byte-run search for per-job skill lists (`13 14 15`, `01 02 03 04`) found only
    image-decoding tables, and the original C# randomizer (`Randomizer.cs`) only randomizes class base stats, level-ups, salary and capacity (stageBase offsets `0x184A8`, `0x18608`, `0x18A08`,
    `0x188A8` for the Wii-era file; PC offsets differ). So the chain is not a plain table I can find statically; it is probably script logic or computed.
    Next steps: a live dump of both players with each one's class and job level written down, to map record index to class; then a write watch on the record's skill byte during a job-level
    prompt (the debugger tool now takes `--poff`/`--writes`) to find the code that picks the upgrade, and read that code for the chain.

### 1.4 Monsters

- **Skin swap:** the stat block stays (a bandit-level monster is as easy as a bandit) but it looks like a dragon.
- **Shuffle:** a dragon can appear on part of the first continent. Needs either more safe spaces, or a rule keeping the continent
  boss and other too-strong monsters out of early areas. Uses the same power model as equipment.
- Randomize stats, moves, drops, gold and XP rewards, and which boss gates which continent.

### 1.5 World

- **Dungeon entrance shuffle:** enter "Spring Cave" and end up in the lava mountain. Signs show the true destination so players
  are not surprised. Optionally use the world editor to move the actual structure to the entrance, so the swap is not jarring.
- **Shuffled spaces:** each continent's spaces are jumbled, with structures moved to match.
- **Space randomizer:** place every required structure first (towns, castles, shops), then every other space rolls from a chance
  sheet. Guarantee a few plain spaces per region so players can grind. The validator checks reachability and that every region has
  enough safe ground.
- **Week events:** weights for the weekly special event (frequent good ones, rare bad ones), or a fixed schedule from the seed. A
  stretch idea is an in-game item that forces the next week's event.
- **Continent shifts** and **custom dungeons/maps** come last; they depend on the world editor and on more graphics work.

### 1.6 Quality of life

- All hairstyles unlocked from the start.
- Starting state: gold, stats, class and equipment, including "choose one of three random starts".

### 1.7 More ideas worth adding

- Shop stock and prices, treasure and mystery-space rewards, town and town-boss rewards, and Magic Shop spell stock.
- Dice distribution and movement spells.
- Cosmetics: music and sound effects, palette swaps for monsters and players, randomized town names and flavour text.
- Difficulty modifiers: hard mode, one-hit KO, and handicaps for humans versus the AI.
- Tooling: spoiler log, seed hash shown in-game, presets, a GUI, and the beatability validator.

## 2. Data model

### 2.1 Items (identity, stats, effect)

Each item in a slot (kind + id) is described by three independent parts. `dokapon_rando/effect_model.py` is the start of this.

| Part | Today | Moves how |
|---|---|---|
| Identity: name, description | record text (`stageBase_EN.DAT`) | rewrite strings, keeping total description length |
| Stats, price | record tail | rewrite the tail; already works |
| Effect: id + odds | exe code keyed on the slot id | an `effect id` table per slot kind, read by the exe through a patch |

### 2.2 Effects as one list

An **effect** is a unit of behaviour with: a kind of *hook* (when it fires), a *vanilla source* (where its code lives), its vanilla
odds, and whether it can cross kinds. Effects are identified by a single id across all equipment, not by the slot that carried them
in the base game.

The hooks, as far as we know them:

| Hook | When | Where it lives | Read from |
|---|---|---|---|
| `attack` | the wielder hits | weapon effect function `0x140178C50`, `rcx` = action, weapon at `[rcx+0x18]` | the weapon struct |
| `defend` | the wielder is attacked, or picks Defend | shield dispatcher `0x1401786D0`, `rcx` = action, defender's shield at `[rcx+0x98]` | the shield struct |
| `turn start` | start of the wearer's turn | event picker `0x1401B1690`, odds in game-state ints | player accessory byte (`+0xC0`) |
| `passive` | stat changes, movement, Wanted, etc. | scattered, one site each | the player's accessory id |

### 2.3 What mixed pooling needs from the code

The game asks each hook one question: *which effect does the item in this slot have?* Today each hook answers from the slot id of
its own kind of item. To mix kinds:

1. Add a per-kind **effect table** (slot id -> effect id) in the exe's slack, and send every id read through it. Shields and
   weapons are already done this way (`patch_shield_effects.py`, `patch_exe.py`). Accessories still need it (section 3).
2. Make a hook ask about **all three equipped items**, not just its own kind. For `defend`, that means: the shield's effect, else
   the weapon's effect if it is a `defend` effect, else the accessory's. The action struct already carries the pointers, so a small
   helper in the slack can do this. A fixed priority order decides ties; stacking two effects of one hook is out of scope at first.
3. Hooks with unique code paths per effect (the accessories) need their sites turned into table lookups, one at a time.

Open risk: a few effects write the action's flag bits or call code that assumes an owner (for example Cursed and Dark damage the
*wielder*; Sun heals at Defend selection). Before an effect is allowed to cross kinds it needs a test that it still works from the
other hook.

### 2.4 Odds

Odds follow the effect, not the slot, once effects can move. Weapons already read the record's chance byte. Shields keep their
effect's compiled odds, and the shield patch rewrites those compares to read the record. Accessories are mixed: four read the
record, the Crystal Choker and Wallace Badge read game-state ints.

## 3. Investigation log: effect slots

What is known (see `item-records-and-effects.md` for addresses and evidence), and what is still open.

Known:
- Weapon and shield effects are table-driven switches keyed on id, so remapping them is solved. Both dispatchers are called with the
  battle action struct. The weapon function reads the attacker's weapon at `[action+0x18]`; the shield dispatcher reads the
  defender's shield at `[action+0x98]`. So a helper that sits in either path can reach the action's other fields, and finding where
  the action struct is filled (to learn where the defender's weapon and accessory pointers are) is the next step.
- Accessory effects are separate code at each site. Four read the record chance byte; the Crystal Choker and Wallace Badge read
  game-state ints; the rest are fixed.
- Shield effects are not just the dispatcher: the animation script reads the shield id (a value fetch at `0x1401717D6`). Any new
  id-read site we find needs the same remap.

Static scan of every instruction that reads an item id (`.text` of the current exe; struct offsets `+0x14A` weapon, `+0x148` shield,
`+0x140` accessory; the player-byte offsets `+0xBE/BF/C0` match far too many unrelated structs to be useful). Findings:
- **Weapon id readers (11).** `0x140178CAA` is the effect switch (already patched). New:
  - `0x1401730C3`: a **second weapon-id switch** (`id - 8`, range 0x32, byte table at `0x1731D0`, jump table `0x1731C0`, four cases).
    It runs inside a battle-script value fetch (compares a script id against `0x87`), so it is presentation or script selection
    keyed on the weapon id, not an effect. The weapon patch does not remap it, so a remapped weapon effect keeps its old *slot's* script.
  - `0x140182444`: `cmp dl, 0x1C` on the equipped weapon, then a **12% roll** (`cmp r8w, 0xC` at `0x14018249D`), then an event
    (`0x15A`). Weapon 28 is the **Chi Knuckle**, so it has a hidden effect outside the effect switch that the weapon patch does not touch. Its record chance byte is 12 (`0C`), and the battle message at `0x48348` reads "{user}'s Chi Knuckle caused {spell} to be used!", so it is a 12% **cast-a-spell** effect (same family as the Fire/Light/Wind weapons) handled in this separate place. Its shop text mentions stats and draining, which does not match that message; unresolved, needs a live look.
  - `0x1401EE2A0`: compares the weapon id against `0x32` (Deadly Dagger) and a level-like value; purpose not traced.
  - `0x140193910`, `0x1401993A1`, `0x14019BDD6`: copy the id into a display record (`+0x11C/+0x11D`), UI only.
- **Accessory id readers (12).** One compare site (`0x14017A62A`, Wind Bracelet, already known) and display copies. The effect
  checks that do not use `+0x140` read the player byte `+0xC0` instead, so the accessory inventory has to come from the player-byte
  sites and not from this scan.
- **Equipped-id getters** (`0x140174810` weapon, `0x140174830` shield, `0x140174850` accessory; each takes the battle-character array,
  index, stride `0x78`). They have 4 callers each and only test "is something equipped" (HUD), so they are **not** an interception point.

**Breakage and the pickup prompt** (static; nothing here has been watched in play):
- Equipment is stored on the player as three id bytes (`+0xBE` weapon, `+0xBF` shield, `+0xC0` accessory; `+0xC1..+0xC3` are other
  carried slots). "Breaking" is just writing 0 to the byte; there is **no durability counter**, so *Unbreakable* is a check in front of
  a few stores, not a new system. Sites that clear a slot:
  - `0x14014DA1E`..`0x14014DA91`: a switch on a script field (`[r14+0x75]` 1..8) that clears weapon (1), shield (2), accessory (3),
    then `+0xC2`, `+0xC3`, and builds a result mask (1 = weapon, 2 = shield) for the message. Looks like the script op for "remove/break
    this slot", used when an effect breaks someone's gear.
  - `0x1400EA1F3`, `0x1400EA2CF`, `0x1400EA3AA`: a long handler that copies the item's name into a text variable, clears the slot
    and raises message event `0x131`. This is the likely "X's Y broke!" path (the status message table has that line).
  - `0x1401EB0B0` (9 callers): a generic "take things from a player" routine driven by flag bytes (`+0x24` weapon, `+0x25` shield,
    `+0x26` accessory, ...). It skips special players (`player+0x4A6 > 0`). Probably theft/penalties rather than breakage.
  - `0x14021BA9F`: clears the shield only, under a flags test; unidentified.
  - `0x140132780`: not a break. It prices the equipped items at half their price for the total-assets screen.
- The weapon effects that "sometimes break their weapon/shield/accessory/equipment" (spell and effect texts in `stageBase_EN.DAT`
  near `0x17F07`-`0x1811F`) and the Break-equipment spell (`0x164F0`) all end in the sites above. To find which function decides
  *whether* to break, trace from those spells' scripts or watch writes to `player+0xBE/BF/C0` live.
- Pickup prompt: the text lives in `stageBase_EN.DAT` ("Take equipment!" `0x46070`, "Throw away one piece of equipment!" `0x46194`,
  "Get rid of your current item for the X?" `0x4634C`). It is script-driven, not engine code, so changing the choice (keep both)
  is a script edit plus somewhere to store the extra item.
- **The clearing code lives in two big event executors**, both keyed on the event object's id (`[object+0x48]`, the same object the
  turn-event dispatcher uses): `0x14014ABF0..0x14014DD10` (one caller, `0x1401493AB`) holds the slot-clear switch, and
  `0x1400E8F86..0x1400EA628` holds the name-copy-and-clear handlers that queue message event `0x131` (via `0x14010E970`). So breaking is
  decided per event, not in one place; an *Unbreakable* check has to go at each clear (about 6 stores) or at the one choke point
  we have not found. The deciding event ids are still unknown: the cheapest way to get them is a live write-watch on
  `player+0xBE/BF/C0` while an enemy breaks gear (the existing `watch_game.py` does this and logs the event id).
- **What causes breaks (from the user):** abilities and punishments, such as the spell **Rust** and the ability **Waterfall**, each
  breaking one piece of the opponent's equipment (the Rust-family text: "Breaks your opponent's equipment. Has no effect on monsters").
  Both appear as records in `stageBase_EN.DAT` (Rust at `0x14EDC` in a spell table, Waterfall at `0x15C74` in a list of named
  abilities beside Breath, Brimstone, Tornado, Tsunami and Thunder). Consequences for the design:
  - Breaking is part of ability resolution, so the clear sites above are the right place for an *Unbreakable* check, and one check
    there protects against every source (Rust, Waterfall, the weapon effects that "sometimes break" gear, and any new ability).
  - The game already has the messages for a failed break: "{name} failed to break anything!" (`0x48250`) and "{name} had nothing to
    break!" (`0x482DC`). An *Unbreakable* item can reuse the first one, so no new text is needed.
  - Ability shuffles (classes, spells) can move Rust or Waterfall around, so unbreakable gear stays relevant however they land.
  - The user's observation is that the slot looks random (no pattern seen in a few occurrences). To test it, `tools/testpatch/make_start_abilities.py`
    builds a hex mod (`dokapon_rando/start_abilities.py`) that starts every human with **Rust** (battle magic id 23, equipped byte `player+0xC1`,
    known-magic bit in the dword at `+0x74`) and **Waterfall** (skill id 38, equipped skill byte `+0xC2`). Rust is a battle magic (its record
    is in the spell table, next to Pickpocket and Swap); Waterfall is in the skill table beside the monster skills (Breath, Brimstone ...).
    Both are static-only findings: the field meanings come from how the game's own loaders write them, and the hook has not been run.
    Test: install the mod, start a new game, cast Rust and use Waterfall on a player with all three slots filled, repeat many times and count
    which slot breaks. The game also sets collection bitsets (`B+0x3D8C` weapons, `+0x3D98` shields, `+0x3DA0` accessories) when equipment is
    assigned; the stash design should keep those in mind.
  - **Tested live (2025-11-12, `tools/live/players.py` poke/dump):** the start-abilities hex mod above was wrong and has been removed from the
    test exe. Real layout: `player+0xC2` = equipped offense magic, `+0xC3` = equipped defense magic (default Pickpocket 0x16 and M Guard 1; the save
    loader's keys are `mOffnsMgc` then `mDffnsMgc`). Poking 23 into `+0xC2` shows Rust in the crossed-swords slot; poking 23 into `+0xC3` blanks the
    defense slot (ids are per slot). `+0xC1` has no visible effect, `+0x74` is not a known-spell bitset. Rust breaks in a **fixed order: weapon,
    then shield, then accessory**, never random (7 casts: weapon x5 while a weapon existed, shield x2 once weapons were gone, accessory x2 once both were
    gone). An M Guard block stops the cast with no break. So Unbreakable on the weapon makes Rust fall through to the shield, unless the order check is
    made to skip it.
  - **Start-abilities mod rewritten (2025-11-17):** `dokapon_rando/start_abilities.py` now just changes the default offense magic. The game fills an empty `+0xC2` with 0x16 (Pickpocket) at
    `0x1401105C4` and `0x140110B34`; writing 23 into the last byte of those two instructions makes every new player start with Rust. No code cave, no bitset write (the old cave
    wrote the wrong bytes and probably caused the bald hairstyle; the vanilla game does not start bald). Defense magic and the Battle Skill are not touched (skill: see the skill-tree item).
    (Played later, and these two sites turned out not to be the new-game fill: see the next bullet.)
  - **Start-abilities played (2025-12-15): the first version did nothing, the fixed one works.** Installed into the mixed-pool exe (`mixed --start-offense 23`, `MixedSettings.start_offense`;
    the patch touches other spots of .text, so it combines with the mixed pool) and started a new 2-player Level 1 game with `tools/live/new_game.py`: both players still had **Pickpocket**
    (`+0xC2` = 0x16). Those two `mov byte [reg+0xC2], 0x16` sites are only a fallback for a human whose slot is empty. The real new-game fill is the new-player setup near `0x1402A1C60`, which
    branches on the **starting level** (1, 10, 20, 30, 40, 50) and writes both magic bytes as one word: `mov word [rbx+0xC2], 0xDDOO` at `0x1402A1CC9` (level 1: 0x116 = Pickpocket + M Guard),
    `0x1402A1CED` (10: 0x401), `0x1402A1D11` (20: 0x504), `0x1402A1D32` (30: 0x902), `0x1402A1D53` (40: 0x305), `0x1402A1D74` (50: 0xB03), each next to a per-level amount written to `+0x1FC`
    (1000, 10000, 40000, 60000, 80000, 100000). `apply_start_abilities` now also patches the offense byte (8th byte) of those six words. Played: a Level 1 start gave both players `+0xC2` = 23
    (Rust) with `+0xC3` = 1 (M Guard); a Level 10 start gave 23 with `+0xC3` = 4, so the other levels' offense spells (ids 1-5, Pickpocket only at level 1) are replaced too and their defense magic is kept.
    The panel was not opened to see the name; the id in memory is the same value that showed Rust when poked earlier. The Level 10-50 starts hold offense ids 1-5 by default, which are
    probably real damage spells: a Level 10 start with no patch is the likely way to get a Mirror/Athena's carrier test with a Magic-command spell.
  - **The resumed autosave fight cannot test spells (2025-12-15):** in the autosave fight the I (magic) command always plays the same Fire pillar for 48 damage, whatever the attacker's `+0xC2` is
    (0x01, 0x16 Pickpocket and the saved 0x17 Rust all gave the identical frame sequence), so the fight's battle character holds its spell from before the load and the player-struct byte is not
    read again. Native Mirror on the shield (`+0x148` = 20) did not change the result: P2 ended 12/60 after P1's cast. That is the same "Fire ignores Mirror" outcome as before, and it says nothing
    about carried Mirror or Athena's. A real test needs a fight that *starts* with the spell in the slot: a new Level 10 game (`new_game.py --level 10`, spell id 1), both players moved to one plain
    space (`board.py goto`, `land`), then the fight. Not done yet.
  - **CORRECTION (2025-11-18, scripted harness test, Player 1 vs Player 2, both Knife + Wooden Shield + Crystal Choker):** Rust's first cast broke the defender's **shield** while their weapon was still
    equipped, and the second cast (the other way round) broke the **accessory** of the other player, again with a weapon and shield present. So the break order is NOT a fixed weapon, shield, accessory
    order. The earlier run (weapon x5 while a weapon existed, then shield x2, then accessory x2) is consistent with a *weighted random pick among the items that exist* (for example weapon most
    likely). Treat the slot choice as random with unknown weights until more samples are in; this is back to the user's original impression. Unbreakable still has to handle "pick again among the others".
  - **Rust slot weights, scripted run (2025-11-18, `tools/live/rust_samples.py`, 20 casts + 2 by hand, all three slots present each time, Defend chosen by the target):**
    strong Knife and weak shield: weapon 8, shield 2; weak Knife and strong shield: weapon 8, shield 1, accessory 1; both strong (by hand): shield 1, accessory 1. Total 22: **weapon 16, shield 4,
    accessory 2**. The user's idea that Rust targets the more *valuable* item (by ATK/DEF) is **not supported**: swapping which of the two is strong did not move the result. The pick looks like a
    weighted random choice among the slots that exist, roughly 70 / 20 / 10 percent for weapon / shield / accessory (small sample, error bars are wide). The Crystal Choker was the accessory
    throughout, so the accessory's own price or tier is untested. When a slot is empty the pick still falls through to the others (seen earlier).
  - **Higher-tier shield (Athena's Shield, DEF 270, on both players with a Knife; 4 casts before the day ended):** weapon 4, shield 0, accessory 0. A far better shield did not draw the break, again no sign that item
    quality matters. Running total with the earlier blocks: weapon 20, shield 4, accessory 2 (26 casts). A PvP fight ends when the day does (the end-of-week summary, with SAVE / End, follows Saturday); a script
    that presses E blindly can land in the Save menu, so `rust_samples.py` now gives up after 4 tries.
  - **Higher-tier weapon (Punisher, ATK 300, on both players with a Wooden Shield and the Choker; two partial blocks, 6 casts):** weapon 4, accessory 2, shield 0. Running total over all blocks
    (32 casts): **weapon 24, shield 4, accessory 4**. The accessory share (4 of 32) rose with the Punisher (2 of 6, against 2 of 26 before), which is within what chance gives at these sample sizes; no
    evidence yet that weapon tier matters. The fight ended after these 6 casts (a PvP fight with 300 ATK weapons ends quickly), so more samples need a new fight.
  - Rust with nothing left to break is silent: no message, no animation, the attack just resolves. (So "failed to break anything!" is not shown for Rust; an Unbreakable item would need its own check or message.)
  - **Battle skill byte found (2026-11-12, `tools/live/snap.py` before/after the job-level skill prompt):** the equipped Battle Skill is one byte per class in
    an array starting near `player+0x7C` (Thief = `+0x8A`; a player with Warrior-type class had Muscle at `+0x7E`), holding a skill id from the stageBase skill table
    (Charge 1, Muscle 2, ... Steal 19, Breath 37, **Waterfall 38**, Brimstone 39 ...). Skills only advance through the prompt, they can't be swapped in a menu.
    Poking 38 into the Thief byte made the panel show Waterfall, so **monster skills can be given to players by writing the id**. Whether it works in battle is untested.
  - **Waterfall (from its in-game description, user-reported):** "reduces current enemy HP by 1/6, and sometimes breaks their weapon". So it is a *chance* to break
    the **weapon**, not a random slot. Together with Rust (always the first existing of weapon, shield, accessory) there is **no random slot choice anywhere**; the
    earlier idea that breaks pick a random slot was wrong. Unbreakable only needs to cover: Rust's fall-through order, and Waterfall's weapon-only chance.
  - **Waterfall tested (2025-11-12).** Used by a *player* (skill id written into the Thief byte): the 1/6 HP drop works, no water animation, and 0 breaks in at least 18 uses plus
    two 4-minute debugger windows. Cast by a *monster* (the fish) at a player: the weapon broke on the 6th cast of the third window (message "Player 2's Knife broke"; one earlier cast in the previous window did not break), so roughly 1 break in 7 casts, consistent with a low chance. So the break exists for
    monsters; for players it is missing or gated. Skills are probably script-driven (the large switch at `0x14033a0ec` is a script-bytecode decoder, not a skill table).
  - **Break application code:** `0x1401EC960` is a generic "apply effect to player" routine, switch on a type byte `[rdx+1]`; its first cases zero `player+0xBE/0xBF/0xC0` (weapon/shield/
    accessory) and return a result mask for the message (1 weapon, 2 shield). It is called from the end-of-fight copy-back loop at `0x14017C500` (twice, once per combatant, from a
    result list at `battle+0x150`; the same loop clamps HP to 9999 at `0x14017CB7A`), and from `0x1401920F0` and `0x14019C340`. The break and its chance are therefore decided during the
    fight (a result record is queued), not here. Debugger tool: `tools/live/watch_bytes.py <pid> <secs> --player N --poff 0x3c,0xbe,0xbf,0xc0 --writes`.
  - Still open: where the fight queues the weapon-break record and rolls its chance, and why it is not queued for a player-cast Waterfall.
  - (superseded) whether the choice of *which* slot breaks (weapon, shield or accessory) is random per ability. If so, an unbreakable item
    should make the ability pick among the other slots; otherwise it just fails.
- **Saves are not a raw struct dump.** `SaveData/game%02d.dat` files are 5.6-9 KB, vary in size and have near-8-bit entropy
  (compressed or encrypted; the first four bytes are `01 01 01 01`). Four player structs alone are `4 x 0x508` = 5 KB, so the save
  is a field-by-field serialization. Consequence: a stash needs either a save-code patch, or to ride on a field that is already saved.
- **Stash storage** is the main unknown, with three options:
  1. *Piggyback on the consumable inventory* (no save change): add "stored weapon/shield/accessory" tokens as items that, when used,
     swap with the equipped piece. Costs inventory slots (the game already forces "throw something away" when full) and needs new
     item records plus a use script.
  2. *Reuse unused saved bytes* in the player struct, if any exist (needs the serializer traced).
  3. *Extend the save* with a new block (largest change; also affects online saves).
  Recommendation: prototype option 1 first, since it needs no code in the serializer.

Open, in the order to do them:
1. ~~**Static pass for every reader of the weapon, shield and accessory id**~~ (done for item structs, see above; the player-byte readers remain) in `.text` (struct offsets `+0x14A`, `+0x148`, `+0x140`
   on item structs, and the player bytes `+0xBE/+0xBF/+0xC0`). Output: a list of sites with a classification
   (effect code, script fetch, UI, shop, stat calc). Safe to do without the game.
2. ~~**Where the action struct is filled.**~~ Found: the constructor at `0x140055650` zeroes the pointer fields `+0x10..+0x28`
   and `+0x60..+0xB8`. Combined with the two dispatchers' reads, the layout is **(inferred, not yet watched)**: attacker character
   `+0x10`, weapon `+0x18`, shield `+0x20`, accessory `+0x28`; defender character `+0x88`, weapon `+0x90`, shield `+0x98`,
   accessory `+0xA0`. Confirmed ends: the weapon function reads `[+0x18]` and the shield dispatcher `[+0x98]`. If it holds, a cross-kind
   helper can find all six equipped items from the action struct alone. Next: check the other constructor sites
   (`0x140061D90`, `0x140079126`, `0x14008A01B`) agree, and find who fills the fields.
3. **Accessory effect inventory:** one row per accessory (id, name, hook, site, chance source, passive or not), so the accessory
   table can be designed. Needs live checks for the passive ones (needs the game and a controller; deferred).
4. **Cross-kind proof of concept:** a Wooden Sword that carries the Mirror reflect effect, via the helper in 2.3. Needs a live test.
   *Built (2025-11-17), not installed:* `dokapon_rando/cross_kind.py` generates the `defend`-hook helper, a drop-in for the shield id read at site A (`0x1401786E6`): it returns the first
   non-zero effect from the shield's table, then the defender's weapon (`[action+0x90]`, id at `+0x14A`), then the accessory (`[action+0xA0]`, id at `+0x140`). 96 bytes of code plus three tables
   (48 + 68 + 40) = 252 bytes, so it needs the extra section (`tools/testpatch/add_section.py`); the 128 bytes of `.text` slack are not enough. `tests/test_cross_kind.py` runs the code through a
   small interpreter on fake structs (priority order, empty slots, null pointers, registers restored). Still to do: wire it into a hex mod with the call at site A, confirm `[r8+0x90]`/`[r8+0xA0]`
   in play (a live test: give a weapon a shield effect and have the defender be hit), check what r8 holds at the other two shield-id sites (B, C) before extending it, and the same helper for
   the `attack` hook (weapon effect function reads `[action+0x18]`). Effects that assume an owner (Cursed, Dark) must pass the cross-kind test before `movable` is set.
5. **New effect proof of concept:** one new effect (for example a flat damage bonus) added as a new table entry.

Things that need the game running are queued behind the user being at the machine with a controller. The hardware-watch tools in
`tools/live` can be driven by a script, but the game needs a human to play a fight; a fully headless battle is not available.

### 3.0 Cross-kind helper, first in-game run (2025-11-18, `tools/testpatch/make_cross_kind_test.py`, `tools/live/cross_table.py`)

The test exe (new `.dkmod` section, helper called at the shield-id read `0x1401786E6`) boots, runs the new-game flow, and survives monster fights with the Knife's table entry set to Binder (21), Dark (38) and none (0)
live (`cross_table.py <pid> weapon 1 EFFECT` rewrites the table byte in the running game). No crash, so the helper code and its reads of `[action+0x90]` are at least not faulting (a null or wrong pointer would have been
skipped by the null check, so this does not prove the offset). **Effect not yet proven:** with Dark on the Knife, Player 1's HP read 9997/9999 after one defended round (2 = Dark's 2 x level), but in a later round with
the same setting HP fell by 199, probably the Magician's own attack. Needs an A/B with the table set to 0 for the control, or a deterministic effect (Athena's halving a known magic hit, Sun healing on Defend).
**A/B, first half (2025-11-18):** Knife table entry = Dark (38); Player 2 defended one round against a Rogue (ATK 7) with DEF 999 and ended on HP 9997 (from 9999): exactly Dark's 2 x level 1, and the Rogue
cannot do damage through DEF 999. This is the first sign that the weapon-carried shield effect fires through the helper. The control (entry 0, same fight type, expect 9999) is not done yet: a blind key sequence
sent while the next turn started landed Player 1 in a lost Magician fight (it dropped 288G), so rerun the control with a screenshot check before every key.
**A/B control (2025-11-18):** same fight type (Player 2 vs the Rogue, Pickpocket then Defend, DEF 999), Knife table entry 0: HP stayed **9999**. With entry 38 (Dark): **9997**. So the 2 HP loss comes from
the Dark effect carried by the Knife: **a weapon can carry a shield-hook effect through the cross-kind helper, and the `[action+0x90]` read is correct** (one sample each; the 2 HP is exactly Dark's
2 x level, which is why it is convincing). Still to do: accessory table entry, effects that need the defender/wielder to differ (Cursed, Dark vs Sun), the attack-hook half, and odds from the record.
**Accessory (2025-11-18):** Power Gloves (accessory id 1) on Player 2 with the helper's accessory table entry 1 = Dark (38), Knife entry 0, same Rogue fight (Pickpocket then Defend): HP 9999 to **9997**. So
`[action+0xA0]` (the defender's accessory) is right too: **the defend hook now works from a shield, a weapon and an accessory** through the helper (accessory entry reset to 0 afterwards).
**Sun (2025-11-18, `tools/live/poke_code.py` forced its roll byte at `0x14017883F` from 0x0C to 0x65 = always):** Knife table entry = Sun (31), both players at HP 100, wearing a Knife and a Wooden Shield (no
shield effect), one defended round each in a PvP fight (Pickpocket then Defend): both ended at **HP 9997** (max 9999), so Sun, a shield effect that heals the wielder on Defend, fires from a **weapon** through the
helper, for both players. Why 9997 and not 9999: the user's explanation (likely right, not yet tested) is that Defend procs the heal to full first and the attacker's Pickpocket damage then goes through; with both players at MG 1 that damage is tiny (2). Check done: with MG 201 on both players (Knife MAG set to 200, same Pickpocket vs Defend, both at HP 100) the defender ended at **9550** = 9999 minus 449, so Sun healed to full first and the attacker's magic damage then landed, and it scales with MG (2 at MG 1, 449 at MG 201). Equal MG on both sides lets the damage through; blocking it needs the defender's MG far above the attacker's. Explanation confirmed. Roll byte and table restored
afterwards. Odds were forced, so the 12 percent proc itself is still the compiled value, not the record's.
**Odds from the item's chance byte (2025-11-18, exe built with `make_cross_kind_test.py --odds --effect 31`, Sun on the Knife, no forced roll):** the Knife's record chance byte (`+0x139` of its item struct, written live) decides.
Chance 0: Player 2 defended at HP 100 and was not healed (HP 73 after the Pixie's Sleepy). Chance 100: Player 1 defended at HP 100 and ended at **8481** (healed to full, then the opponent's damage). So **a weapon carrying a
shield effect now rolls its proc against its own chance byte**, not the shield's or a compiled 12 percent. One sample at each end; the intermediate values (for example 50) are not tested, and the other eight roll
sites (Binder, Mirror, ...) share the same two routines but were not played.
Note from the user: two players cannot fight in a city with no monster present, so PvP needs a plain space; monster fights are enough for defend-hook tests.

**Table builder (`dokapon_rando/cross_pool.py`, tests in `tests/test_cross_pool.py`):** decides who carries what and builds the three tables for `cross_kind.build_helper`.
`build_mixed(MixedSettings, rng)` deals each shield effect (`copies` times) to carriers drawn from one pool of shields, weapons and accessories, never two effects on one item, and returns the tables, a
`(kind, id) -> chance byte` map for the carriers, and the placement list (`describe()` makes the spoiler lines). Options: which kinds may carry, `keep_shield_effects` (vanilla shields keep theirs and
the others are dealt elsewhere; off = every shield rejoins the pool), `excluded` items, `always_proc`, `odds_range`. Odds default to the effect's vanilla percent (101 for Athena's and Dark, which never roll).

**Where the mixed pool stands (end of 2025-11-18):**
- Done and played: the defend-hook lookup (shield, then weapon, then accessory) with Dark, Sun, a weapon and an accessory carrier, and odds read from the carrier's chance byte (Sun at 0 and 100).
- Done, tests only: the nine roll sites redirected to the odds routines, the table builder, the x86-interpreter checks.
- Not done: (1) DONE and played: the attack-hook half (see below); (2) DONE: `cross_pool.write_carrier_chances` writes the carriers' chance bytes (shield tail 0, weapon tail 2, accessory tail 0; checked against the real data file); (3) a weapon that already has a weapon effect shares its one chance byte, the builder excludes those weapons, and the four accessories whose own effect reads the byte (Squid Ring, Mirror/Dodge Necklace, Angel Choker), unless `protect_own_odds` is off (the data file has 67 weapons and 33 accessories); (4) DONE and booted (2025-11-18, seed 5, installed to ActualGame with `--install-to`; Player 1 with the Sleep Bow, which carried Dark, defended a Goblin's attack on a plain space: HP 9999 -> 9997 = Dark's 2 x level 1, the Goblin's own hit being 0 against DEF 999): the hex-mod format cannot grow the file, so `python -m dokapon_rando mixed --dat D --exe vanilla --out DIR [--install-to GAME]` writes a whole patched DkkStm.exe, the data file and a spoiler (`mixed.py`, `pe_section.py`; `--install-to` keeps `.pre-mixed` backups). It is not combined with the weapon/shield effect patches; (5) only Sun and Dark have been played through the helper, intermediate
  odds and Binder/Mirror/Warrior/Metal Guard/Cursed/Dokapon are untested; (6) accessory-only effects use separate code per site; (7) the descriptions in the shops do not yet say what a carrier does.
- Next in order: then the attack-hook half, then wire `build_mixed` into `__main__` behind a flag.

**Attack hook (`dokapon_rando/attack_kind.py`, played 2025-11-18):** the weapon-effect function (0x140178C50) takes its effect case from the attacker's weapon, else shield, else accessory
(`[char+0x18/0x20/0x28]`), through three id -> case+1 tables in the added section. The exe patch (mixed.py) replaces the head (`test rax,rax / je exit / movzx eax,[rax+0x14a]`, 16 bytes), nops the
range check and the table read, and sends the 21 first-roll compares through an odds routine that reads the chance byte of the supplying item. The weapons' own effects roll through it too, so the builder writes the
vanilla odds into their records (they hold 0 or other numbers in the data file). `cross_pool.build_mixed(attack_effects=...)` deals weapon-effect cases from the same pool; one effect per item, because the chance byte is shared.
Play test (seed 11, `--effects none --attack-effects 9 --kinds accessory --always-proc`, Zebra Bandana carries Instant kill, Knife ATK poked to 1): a Rogue (21 HP, DEF 5) was knocked out by one Attack from Player 2
(Knife ATK 1). **Correction (2026-12-15): this is not proof (the shield version was then played properly, see below).** The player's AT on the fight screen is 13 or more (base stats plus the Knife), and a control fight with no carrier active killed a 21 HP Rogue with one plain Attack, so a one-hit kill on a Rogue says nothing. A valid test needs a target a plain hit cannot kill (the other player at DEF 275, or a high-HP monster), run once with the carrier and once without. Not played: other cases, shields as carriers, intermediate odds, the animation/text of a carried effect (the scripts may key on the weapon id).
Also found: the live chance byte of the Zebra Bandana read 100 although the data file holds 101 (the accessory loader may clamp it), so an "always" accessory carrier may miss 1 time in 101.
Builder bug fixed on the way: "weapons that have their own effect" was tested with truthiness, and the case numbers are 0 (Sleep) and 22 (none), so only the Sleep Bow was ever eligible as a carrier (my first boot test used it).

**Shared patch installer (`dokapon_rando/patcher.py`, tests in `tests/test_patcher.py`):** the schema every code patch should follow. A `PatchSet` holds an optional appended section (`place` returns an
offset), `replace` edits and `call` edits (a direct call into the section plus nop padding), each stating the vanilla bytes it overwrites; `apply(vanilla)` checks the build, every old-byte expectation and overlaps, then
builds the patched exe. `install(game, {relative path: built file})` copies into the game folder, saves each replaced original as `<name>.dkrando-orig` (not over our own earlier install, not over an older saved
original) and writes `dkrando-install.json` (hashes, which files were new); `restore(game)` (`python -m dokapon_rando restore --game DIR`) puts everything back. `mixed.patch_set` now describes the mixed pool this
way; its output is byte-identical to the build that was played. The weapon-effect, shield-effect and start-abilities patches now use it too (`slack(rva, code)` puts code in the zero padding at the end of .text and maps it once; `hex_mod()` / `write()` export a patch that has no appended section as the ConnectModInstaller hex; the hex files and data files they produce are byte-identical to before). The `tools/testpatch` makers that predate this still build their own bytes.
The older ActualGame install predates the manifest (its backups are `.pre-mixed` and `.vanilla`).

**Further carried-effect tests (set up 2025-11-18, not yet fought):** `tools/live/cross_table.py` now also writes the attack hook's tables (`attack-weapon|attack-shield|attack-accessory ITEM CASE`, -1 = none) and the new
`tools/live/item_poke.py` writes or shows bytes in an item struct (chance byte `+0x139`, stats `+0x120`). In the running seed-11 build I set: Wooden Shield (id 1) carries attack case 9 (Instant kill) with chance byte 101, the Knife (id 1)
carries defend effect 21 (Binder) with chance 101, Knife ATK 1 and the Wooden Shield's ATK/DEF 0. To do: (a) Player attacks a monster with Knife + Wooden Shield, expecting a one-hit kill from the shield; (b) a monster or the other player
attacks a Knife wearer, expecting Binder's reflect. Blocker so far: both players are far from a plain space and several walks ended on item, roshambo or event spaces (a monster fight needs a plain space; the board position is still not
readable from memory), so the fights were not reached. Animation/text for carried effects: still to look at in the same fights.

**Board position (found 2026-12-15, `tools/live/board.py`):** a player's space is the u16 at player struct `+0x3E` (the index of the 192-byte space record; `0xFFFF` for an empty slot; the unexplained counter of the earlier diffs). The game rewrites it as a piece walks (it read 28 after one step from 27) and uses it for the piece and the battle terrain: writing 23 (a Forest space) for Player 2 changed the fight background from desert to forest, and writing 25 at the start of Player 2's turn moved the piece and camera there. `board.py <pid> where` lists every human player's space with its kind and position, `goto PLAYER SPACE` teleports (no landing is triggered). The exe global at RVA `0x8A81C0` is only the space the turn started from. While a walk is in progress a small heap struct holds `u32 total, u32 start space, u32 steps done, 8 bytes pad`, then the pointers of the records walked so far, preceded by the word `0x3C`; `board.py <pid> land` sets total = steps done after at least one step, so the game asks "Move to this space?" at once and a plain space starts a monster fight (done by hand twice, then through the tool once; one fight per few minutes instead of steering by screenshot). Setting steps done past the steps really taken crashes the game: the landing code at RVA `0x266E75` reads `[rdi+0x140]` (the arrival space record), takes its index at `+0x12` and stores it to player `+0x3E`, and that pointer was null (access violation at `0x266E7C`, reproduced once). `drive.py` now restores a minimized game window before sending keys.

**Carried-effect fights, 2026-12-15 (player versus player, the autosave resumes a fight on space 25, so no steering is needed; seed-11 exe, tables poked live):**
- *Binder carried by the Knife (defend hook, weapon table): works.* Athena's Shield's own table entry is 0 in this build, and its DEF was set to 0 so damage is visible. Control (Knife table 0): Player 2 attacked Player 1 and did 33 (HP 50 to 17), no banner. With the Knife's table = 21 and chance byte 101: the same attack did 0 to Player 1 and Player 2 took 33 itself (the damage reflected, 40 to 7), the Binder behaviour in docs/item-records-and-effects.md. A second control, Player 1 hitting Player 2 with no carrier, did 20 (60 to 40).
- *Instant kill carried by the Athena's Shield (attack hook, shield table 36 = case 9, chance 101): works.* Against a target with DF 275 (plain hits do 0) Player 1's Attack showed 999 and Player 2 went down. This replaces the invalid Rogue result above.
- *Animation and text:* a carried defend effect shows the banner of the wearer's shield ("Athena's Shield", with that shield's art), not the effect's or the carrier's name, and plays the effect's behaviour (the reflect). So the effect scripts follow the shield equipped, not the item that carries the effect; descriptions cannot rely on it. Instant kill from a shield showed the plain 999 numbers.
- *More defend effects carried by the Knife (same PvP setup, Athena's DEF 0 so damage shows, chance 101):* **Metal Guard** works (Player 1 hit Player 2: Player 2 took 0, Player 1 lost 20, the plain-hit amount). **Cursed** works as "damages the wielder" (the wielder took 38 where a plain hit was 33). **Warrior** works: Poison carried by the attacker's shield printed no "has been poisoned" with Warrior on the defender's Knife, and did print it with Warrior off. **Dokapon works** after a second hook (it first did nothing: its damage reduction is a second check on the literal shield id, `cmp byte [rax+0x148], 0x27` at `0x140175405`, shield_effects.py `ID_SITE_B`). `cross_kind.py` `_dokapon_check` replaces that compare with a call to the same lookup the defend hook uses, so a carried Dokapon reduces damage; mixed.py patches the site. Played with the Knife carrying it at chance 101: Player 2 took 14 where a plain hit (same fixture, effect off) did 20, and Player 1 took 28 where a plain hit did 33. Dokapon is back in the default pool (`cross_pool.CARRY_UNSUPPORTED` is now empty). **Mirror and Athena's could not be judged with weapon-effect spells.** A carried Mirror on the defender's Knife did not touch a Fire carried by the attacker's Crystal Choker (48 damage, the same as with no defend effect), but a *native* Mirror shield did not touch it either: weapon-effect Fire, Wind and Lightning do not count as battle magic for those effects. Telling carriers apart needs a character with a real attack spell from the Magic command. Also seen: with the shield's own effect byte (+0x148) set to 0 a Fire carried by the *shield* stopped procing, while the same Fire carried by the accessory worked (reason not chased); with Athena's DEF 0 a spell hit stacks on the plain hit and ends the 50/60 HP fight.
- *Attack effects carried by the Athena's Shield (case numbers as in weapon_effects.py), all with the weapon's own text and animation:* Sleep (1 "has fallen asleep!"), Poison ("has been poisoned!", then poison damage each turn), Curse ("has been cursed!", skull), Fire damage (case 5, the fire animation, damage 39 and 48 shown), Wind damage (case 8, 86), Lightning (case 15, 57), Seal command ("Player 1's Defend has been sealed!", red X on the command), All stats down ("AT, DF, SP, MG, and HP went down!"), Own stats +25% (the attacker's panel showed AT 9 to 11, DF 274 to 342, MG 11 to 13, SP 2 to 3, HP 50 to 62 in green) and Drain 1/10 HP (attacker 60 to 54). Damage-spell carriers worked with three different spell ids, so the spell animations do not depend on the weapon. *An accessory as an attack carrier works too* (Crystal Choker, id 19, carrying Poison: "Player 2 has been poisoned!"). *Odds:* the same carrier with its chance byte at 0 never procs (no message, no status), and at 101 always did. Not played: Attack down, Speed down, Blind, Destroy magic, Drain 2x level, Light damage cases (they share the status or spell handlers above), intermediate odds, and defend carriers on accessories beyond Dark from Power Gloves.
- *The rest of the attack cases, carried by the Crystal Choker (accessory table 19, chance byte 101, Player 1 Attack against Player 2's Defend, one fresh autosave load each, `tools/live/attack_trial.sh`), all work as the weapon's own effect would (2025-12-15):* **Attack down** (case 4): Player 2's AT 13 to 9 on the fight panel. **Speed down** (14): SP 2 to 1. **Blind** (13): the blind icon appears over Player 2. **Destroy magic** (17): Player 2's offense-magic byte `+0xC2` went from 0x17 to 0 and Player 1's stayed. **Light damage** (2): Player 2's HP 60 to 3 (57, a plain hit plus the spell). **Drain 2x level** (11): Player 1's own HP 50 to 48 (2 x level 1; the effect is a cost to the attacker, as its description says). With the earlier list that covers every attack case the weapons use except the in-between odds.
- *Test harness notes:* the fight's HP is copied at the start of the fight, so poking player HP mid-fight does not stick and spell damage over 50 or 60 ends the fight (one KO is how Fire and Lightning rounds ended); `tools/live/load_autosave.py`, `pvp_round.py` (act / next / hp, retries the defender key until the animation starts, since that key is often dropped) and `sheet.py` (contact sheet of the saved frames) drive it. A sealed Defend makes the Q key do nothing, so use Counter (O). Pressing E on a defender menu is Give Up, which ended one fight by accident; do not chain E presses without looking.


### 3.1 Test harness (2025-11-18)

The game can be driven headlessly on the dev PC: `tools/live/drive.py` (scan-code keyboard + screenshots; the key flow for a 2-player Normal Mode game is in its header),
`players.py` / `snap.py` / `watch_bytes.py` (state and watches), and `ui_state.py`. UI state is not in the state block `B` (its changes are camera floats); it lives in the exe's
global data: the ints at RVA `0x8A8A7C` and `0x8A8A94` read 2 and 6 on the board command menu, 3 and 7 on the Info menu (key X), 4 and 7 on View Space / Speed Up / Map (key I), and return
to 2 and 6 when backing out (Q). The rest of the global-data diff is UI text buffers and counters (`snap.py saveimg` / `diffimg ... --noise`). Board command keys: Q spell/back,
O look/view, I view space, X info (Stats, Equip, Assets, Items, Towns, Standing; Save, Title). Randomness (turn order, spinner, encounters) means a script must check state after each step; the
cheap reliable signals are the calendar, the player bytes, and the UI ints above (they only separate the command menu, 2 and 6, from everything else, 3 and 7: the spinner reads 3 7 too).

Turn flow with the keys (verified 2025-11-18): on the command ring Q = Move, O = Items, I = Look, X = Data (the highlighted one shows in a bubble; E activates it). Q opens the spinner,
E stops it ("N Spaces Left"), then arrow keys steer at forks, I = Auto path (orange arrows mark the reachable spaces; O in that mode shows both players' stat and gear panels), E = OK, Q = Back.
To start a fight between the two players both must stand on a plain (yellow) space; the first to land there meets a random monster, so boost first (`players.py <pid> boost`:
Knife ATK/SPD 999, Wooden Shield DEF/HP 999, humans' HP 9999; re-run to heal). At the start of a fight two face-down cards decide who attacks first: the user's tip is that the "first" card sits
slightly closer to the screen centre than the other, so the initiator can always pick it (cards can be swapped back and forth like a shell game).
Walking: key presses sent while the piece is animating are ignored, so send one arrow per step with ~2 s between them. The game asks "Move to this space?" (Yes is preselected, E confirms): once with
steps left (it just stops you early; answering Yes here ended the turn's walk differently than expected) and once at 0 spaces left (confirming lands you). The Crystal Choker turn replaces
this with free-cursor destination targeting (arrow keys move a floating cursor over the map; it does not snap to spaces and is slow to aim by screenshot). The player struct has no board position
(a before/after diff of a 5-space walk changed only counters), so a position teleport needs the position to be found elsewhere.
Second attempt (2025-11-18): diffing the whole state block B across a Choker-targeted move that ended in a player fight (so the diff also holds the battle start) showed only counters in the player
structs (`+0x07` flag 0 to 0x10 on both players, `+0x3E`, `+0x78` job flags, `+0x46C/+0x470/+0x474` counters) plus object-table churn near `B+0x75200`; no field that looks like a space index. The board's
space records are 192 bytes each with the space index as a u16 at K-6 and x/y/z at K-24 (tools/dynspaces/dynspaces.c), so the position is probably a pointer or index held by the player's board unit
object, not by the player struct. Next try: snapshot only between two plain walks (no battle), then look in the global data image (`snap.py saveimg`) and for pointers into the space records.
Fight flow (verified: Player 2 vs a Rogue on a plain space, 2025-11-18): Battle Explanation (E) > two face-down cards (E picks) > action menu: attacker I = off. magic (Pickpocket), O = Strike, Q = Attack,
E = skill (Charge), Z = Information, X = Prediction; defender side uses Counter / Defend / Give Up / def. magic on the matching keys > the animation plays out. With the boost a 21 HP Rogue dies to one Attack.

## 4. Logic and validation

Anything that decides whether the game can be finished goes through a validator.

- **A power model:** a number for what a character can beat. Items, monsters and classes get a power rating from their stats and
  effects; the continent and region define the power needed to progress (town bosses, the continent boss).
- **Progression checks:** by each region, a player can afford at least one weapon and shield that clears the region's bosses and
  roaming monsters (the OoTR-style idea: ordering is shuffled, but the game stays beatable); every region has plain spaces to grind.
- **Reachability:** for the space randomizer and dungeon shuffle, every required place is reachable.
- The validator is built early and starts simple (equipment and shops only), then grows with each feature that needs it.

## 5. Build order

1. **Foundation:** seed handling, spoiler log, seed hash, the validator skeleton, and the item/effect data model (identity,
   stats, effect).
2. **Effects:** mixed pools, new effects, accessories on the same footing (needs section 3 steps 1-4).
3. **Equipment and shops:** name/look swap, logic-aware placement, shop interior swap.
4. **Classes.**
5. **Monsters.**
6. **Spaces and dungeons:** shuffle first, then the space randomizer, then entrance shuffle.
7. **Week events.**
8. **Continent shifts and custom maps.**

## 6. Known constraints

- Effect odds for shields live as literals in code; any new effect has to go through a table.
- Description text must keep its total length (the game reads descriptions sequentially).
- Hex mods only fit the current (October 2025) Steam build and the slack at the end of `.text`; the slack is finite
  (the weapon patch ends at RVA `0x44C490`, the shield patch at `0x44C580`). Bigger code needs a new section (`tools/testpatch/add_section.py`).
- Dynamic changes to spaces work live until a battle rebuilds the board.

#### Save stash round trip (2026-12-15, `dokapon_rando/save_stash.py`, `tools/live/stash_poke.py`)

Result: **works.** The writer tail hook (0x1400AB745) stores each non-zero dword of player bytes `+0x338..+0x457` (72 dwords) as an extra key `mSNN` in the player's save dict; the reader tail hook (0x1400ACF2D) reads them back into the parsed player, and the existing memcpy carries them to the live players.

Test: loaded a save, wrote marker values into the live players (P0 dwords 0, 32, 71; P1 dword 2; P3 dword 5 = 0x7FFFFFFF), played a whole PvP fight (level-up, spoils scene) back to the board, checked the markers were intact, saved into a new slot (file grew to 6174 bytes vs 6100 for a save without stash), killed the game, relaunched, loaded that slot: every marker was back and player 2's block stayed empty. Zero dwords are not written, so unused stash costs nothing in the file; negative values (0x7FFFFFFF round-trips; the node stores a sign-extended 64-bit value).

Still untested: a full day/week rollover, town and boss events, and a save with all 72 dwords set (file size and any load-time limits). Saves made by an exe without the hooks load fine in an exe with them (missing keys are skipped), and vice versa the extra keys are ignored.

**Week rollover (2026-12-15):** passed. Set the calendar to Saturday of week 2 (`players.py PID state 0x1C 0x60002`; week 2 Sunday was the first day of the week: weekday goes Sun 0 .. Sat 6), played the day out (a monster fight, the Player 2 timeout turn), and the week turned to week 3 Sunday with the end-of-week income scenes. All markers were intact on the board afterwards, in a manual save made after the rollover, and in the game's own week-3 autosave (the "Auto" slot), which also loads with the markers. The game offers a save prompt at the week's end, so blind E presses can land on an "overwrite?" dialog (the hand starts on No).

#### Equipment stash, capture side (2026-12-15, `dokapon_rando/equip_stash.py`, `tools/live/give_equip.py`)

**One routine gives all gear.** `0x1401F0250(player = rcx, what = dx, ?, changed_flags_out = r9)`, `what = (type << 8) | id`, switches on the type: 1 weapon (`+0xBE`), 2 shield (`+0xBF`), 3 accessory (`+0xC0`), 4 the fourth mEqList byte (`+0xC1`, also sets a bit in `player+0x74`), 5 an item for the bag (first free 12-byte slot, capacity from the class record via `0x1401F0650(player)+0x6F4`), 6 and 7 the offensive and defensive magic bytes (`+0xC2`, `+0xC3`), 8 a spell for the learned list (`+0x154`, capacity `+0x6F5`). For humans (`+0x70 == 0`, `+0x4A6 == 0`) types 1..4 and 8 also OR the id into global "ever obtained" bitsets at `state + 0x3D8C` (weapons, 96 bits), `+0x3D98` (shields, 64), `+0x3DA0` (accessories, 64), `+0x3DA8` (the fourth byte), `+0x3DAC` (items/spells); a Info-style screen reads them (`0x1402419xx..0x14024Fxxx`). Seven callers. Other code that stores the bytes (setup from a record at `0x1401E9C80`, a preview at `0x1401F15E0` that sets and restores them, the break routine `0x1401EC9D7`) is not a grant.

**Capture hook.** The routine's first instruction (`mov [rsp+0x10], rbx`, five bytes) becomes a call to a stub (the displaced move now at `[rsp+0x18]`). For a human and type 1..3 with a non-zero new id different from a non-zero worn id, the stub sets the old id's bit in the player's stash bitmap: weapons 96 bits, shields 64, accessories 64 = 7 dwords at the start of the spare block `player + 0x338` that save_stash.py already persists. Granting id 0 (a removal) is not captured. Tested live with `give_equip.py` (calls the routine on a remote thread): weapon, shield, accessory swaps each added the old id; the same piece again and a removal added nothing.

#### Stash tab in the item bag (2026-12-15, `dokapon_rando/stash_tab.py`, `mixed --stash`)

Replaces the first swap side (number keys on the Data screen, commit 1a1b42a): the stash is now extra tabs of the item bag, after Items and Magic.

**How the bag works.**
- Per-frame function `0x14022C1D0` (a registered scene callback, so no direct caller). State struct: `+0x10` tab (0 items, 1 magic), `+0x14` slot being confirmed. The global at `0x1408A8488` points to it; the open function `0x14022AEB0` resets the tab to 0.
- The cursor (`+0x2E0`) and the number of entries (`+0x2D0`) belong to the generic grid node. `0x140277E00` only reports which button happened (1 confirm, 2 cancel, 3 left tab, 4 right tab).
- Draw function `0x14022B170` (frame, title, hint) calls the item grid `0x14022D670` or the magic grid `0x14022DC00`. The item grid is given a drawing context, **not** the bag state (its `+0x10` is something else), and also draws the "Use the X?" line; its special description (O toggles it) is the branch at `0x14022DA09`.
- Records read by a row: icon u16 at `+2`, name at `+0x14`. Same shape for items (`state+0x3D580`, 0x130), weapons (`+0x2B5C0`, 0x170), shields (`+0x31A80`, 0x150), accessories (`+0x35598`, 0x148), offensive magic (`+0x4EEE8`, 0x138), defensive magic (`+0x51378`, 0x138). Battle skills (`+0x57F90`, 0x118) have the name at `+0` and no icon.

**What the patch does.** Tabs 2 and up are stash pages of 12 entries: gear and magic in kind order then id order, then switchable Battle Skills. Hooks: row record `0x14022D7A0`, usable check `0x14022BF90`, prompt record and format `0x14022D8E3` / `0x14022DA6F`, title `0x14022B728`, hint `0x14022B7F1` / `0x14022B83B`, grid count `0x14022B1BA`, tab buttons `0x14022D3BE` / `0x14022D3FD`, confirm `0x14022D4EB`, Yes `0x14022CDF0`; two byte edits send tabs >= 2 to the item grid with a 12-cell frame. `PatchSet.jump` was added for the redirected conditional jump.

**In the game.** Open the bag, press the right tab button (keyboard X) past Magic. Choose a piece, the game's Yes/No box asks "Swap <worn> for <chosen>?" ("Switch to <chosen>?" when nothing is worn). The worn piece enters the stash. With more than 12 entries the hint line shows "Page 1/2, next with X".

**Tested in play** (gear from `give_equip.py`, job level poked to unlock the Warrior skills): rows with icons and names; Yes and No; weapon, magic and Battle Skill swaps; wearing into an empty accessory slot; two pages, and dropping back to page 1 when a swap empties page 2; Items and Magic tabs and the Items "Use the X?" box unchanged; close and reopen starts on Items; O on a stash page does nothing.

**Weapon shop (tested with real purchases).** A shop replacement is a sale, not a stash entry. The shop takes half the worn piece's price (rounded up) off the cost, empties the slot itself (`0x14013283E` weapon, `0x1401327E0` shield) and only then calls the give routine, which finds nothing worn and records nothing. So there is no way to get both the money and the piece. Seen in play: Knife to Longsword cost 400 - 30 = 370G; Longsword to Dagger paid the player 50G; Athena's Shield to Buckler paid 449300G; the stash stayed empty each time. The magic slots follow the same pattern in the code (not bought in play). The Sell-like removal code around `0x1401329BC` also writes the slots directly, so sold gear is not stashed (read in the code, not tried).

**Not verified:** gear received from a pickup or steal (some code writes the equipment bytes directly, so these may bypass the give routine); save, restart and load with this build (the storage and capture code are unchanged from the earlier passing test); controllers (the tab uses the game's own input, so they should work); other places the game may open this window. Each stash holds one of each id, not counts. Stash rows have no description.
