"""Run many Rust casts in a Player 1 vs Player 2 fight and log which equipment slot breaks each time.

usage: python rust_samples.py <pid> <rounds> [--log FILE] [--preset both|knife|shield|baseline] [--weapon ID] [--shield ID] [--acc ID]
Needs: both human players in a PvP fight (players 0 and 1), both holding Rust as offense magic (players.py poke N 0xC2 23).
Each round: restore weapon/shield/accessory on both players (so all three slots are present), wait until an action menu is up (detected by
the cream colour of the active side's buttons), press I (Rust) for the attacker, wait for the defender's menu, press Q (Defend: it does not
stop a spell; I would be M Guard, which does), wait for the next menu or the end of the fight, then compare the gear bytes with before.
Logs "round, target player, broken slot (weapon/shield/accessory/none)". Stops when the fight ends (no menu for 60 s) or after <rounds>.
The end-of-week summary and other long text screens are not handled: stop the script there.
"""
import argparse
import subprocess
import sys
import time

from PIL import ImageGrab

HERE = __file__.rsplit("rust_samples.py", 1)[0]
ap = argparse.ArgumentParser()
ap.add_argument("pid", type=int)
ap.add_argument("rounds", type=int)
ap.add_argument("--log", default=None)
ap.add_argument("--weapon", type=lambda v: int(v, 0), default=1, help="weapon id both players wear (default 1 Knife)")
ap.add_argument("--shield", type=lambda v: int(v, 0), default=1, help="shield id both players wear (default 1 Wooden Shield; 36 = Athena's)")
ap.add_argument("--acc", type=lambda v: int(v, 0), default=0x13, help="accessory id both players wear (default 0x13 Crystal Choker)")
ap.add_argument("--preset", default="both", help="item stats: both = Knife and Wooden Shield strong, knife = strong Knife + weak shield, shield = weak Knife + strong shield, baseline = vanilla stats")
opts = ap.parse_args()

sys.argv = [sys.argv[0], str(opts.pid), "dump"]               # any action but "show": the handle must allow writes
exec(open(HERE + "players.py").read().split("cal = calendar()")[0])           # read(), write(), find_base(), player_addr()
base = find_base()
WEAPON, SHIELD, ACC = 0xBE, 0xBF, 0xC0
FULL = {WEAPON: opts.weapon, SHIELD: opts.shield, ACC: opts.acc}
NAMES = {WEAPON: "weapon", SHIELD: "shield", ACC: "accessory"}


PRESETS = {"both": (999, 999, 999, 999), "knife": (999, 999, 1, 1), "shield": (1, 0, 999, 999), "baseline": (4, 0, 3, 1)}   # knife ATK, SPD; shield DEF, HP


def set_stats() -> None:
    """Knife (weapon id 1): u16 ATK at +0x120, SPD at +0x126. Wooden Shield (id 1): DEF at +0x122, HP at +0x128 (see players.py boost)."""
    katk, kspd, sdef, shp = PRESETS[opts.preset]
    knife, wood = base + 0x2B5C0 + 0x170, base + 0x31A80 + 0x150
    write(knife + 0x120, katk.to_bytes(2, "little"))
    write(knife + 0x126, kspd.to_bytes(2, "little"))
    write(wood + 0x122, sdef.to_bytes(2, "little"))
    write(wood + 0x128, shp.to_bytes(2, "little"))


def gear(n: int) -> dict[int, int]:
    p = read(player_addr(base, n), 0xC8)
    return {WEAPON: p[WEAPON], SHIELD: p[SHIELD], ACC: p[ACC]}


def restore() -> None:
    for n in (0, 1):
        for off, v in FULL.items():
            write(player_addr(base, n) + off, bytes([v]))
        write(player_addr(base, n) + 0x3C, (9999).to_bytes(2, "little"))        # current HP


def key(name: str) -> None:
    subprocess.run([sys.executable, HERE + "drive.py", "key", name, "--wait", "0.3"], check=True)


def cream(px) -> bool:
    return px[0] > 225 and px[1] > 215 and px[2] > 150


def menu_side() -> str | None:
    """'left' or 'right' when that side's buttons (Strike/Counter row) are the light, active colour; None when no menu is up."""
    img = ImageGrab.grab(bbox=(0, 0, 1920, 1080))
    left, right = cream(img.getpixel((300, 715))), cream(img.getpixel((1000, 715)))
    return "left" if left and not right else "right" if right and not left else None


def vs_visible() -> bool:
    """The orange/red VS star at the top of the fight screen (not covered by menus or the banner)."""
    img = ImageGrab.grab(bbox=(0, 0, 1920, 1080))
    hits = sum(1 for pt in ((927, 95), (927, 215), (880, 150), (900, 110)) if img.getpixel(pt)[0] > 200 and img.getpixel(pt)[2] < 40)
    return hits >= 2


def wait_menu(timeout: float, other_than: str | None = None) -> str | None:
    end = time.time() + timeout
    while time.time() < end:
        side = menu_side()
        if side and side != other_than:
            time.sleep(0.4)
            if menu_side() == side:                 # stable, not mid-fade
                return side
        time.sleep(0.4)
    return None


set_stats()
log = open(opts.log, "a") if opts.log else None
tally = {"weapon": 0, "shield": 0, "accessory": 0, "none": 0}
for rnd in range(1, opts.rounds + 1):
    restore()
    side = None
    deadline, quiet_since = time.time() + 180, None
    while time.time() < deadline:                   # wait for the action menu; press E (card choice, "'s TURN!" banner) only while the fight's VS star is on screen and no menu is up
        side = wait_menu(3)
        if side:
            break
        if not vs_visible():
            quiet_since = None                      # an attack animation or a text screen: just wait (E here could reach the Save menu)
            continue
        quiet_since = quiet_since or time.time()
        if time.time() - quiet_since > 2 and menu_side() is None:
            key("e")
            quiet_since = None
    if side is None:
        print("no action menu within 3 minutes: the fight is probably over or a text screen is up, stopping (blind E presses can reach the Save menu)")
        break
    before = {n: gear(n) for n in (0, 1)}
    key("i")                                        # attacker: Rust
    other = wait_menu(20, other_than=side)          # the defender's menu
    key("q")                                        # defender: Defend
    time.sleep(20)                                  # the break lands part-way through the animation
    broken = []
    for n in (0, 1):
        now = gear(n)
        broken += [(n, NAMES[o]) for o in before[n] if before[n][o] and not now[o]]
    line = f"round {rnd}: " + (", ".join(f"player {n} {slot}" for n, slot in broken) if broken else "none")
    for _, slot in broken:
        tally[slot] += 1
    if not broken:
        tally["none"] += 1
    tag = f"[{opts.preset} w{opts.weapon} s{opts.shield} a{opts.acc:#x}]"
    print(tag + " " + line, flush=True)
    if log:
        log.write(line + "\n")
        log.flush()
print("tally:", tally)
