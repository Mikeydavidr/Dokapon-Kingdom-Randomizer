"""Start the test game from the title screen and begin a new 2-player Normal Mode game (both players on Keyboard), up to Player 1's first turn.

usage: python new_game.py [--level 1|10|20|30|40|50] [--kill PID]     closes PID first; prints the new process id on its last line
The key flow is the one documented in drive.py. Offline Mode is chosen with Up from CONTINUE (never the online entries). The weeks stay at 010.
"""
import argparse
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
GAME = Path("G:/Programming/Dokapon-Workspace/ActualGame")
LEVELS = (1, 10, 20, 30, 40, 50)
ap = argparse.ArgumentParser()
ap.add_argument("--level", type=int, default=1, choices=LEVELS)
ap.add_argument("--kill", type=int, default=None)
args = ap.parse_args()


def keys(*names: str, wait: float = 3) -> None:
    subprocess.run([sys.executable, str(HERE / "drive.py"), "key", *names, "--wait", str(wait)], check=True)


if args.kill:
    subprocess.run(["taskkill", "/PID", str(args.kill), "/F"], capture_output=True)
    time.sleep(2)
proc = subprocess.Popen([str(GAME / "DkkStm.exe")], cwd=str(GAME))
time.sleep(16)
keys("enter", wait=8)                       # intro skip
keys("enter", wait=4)                       # next screen (title with PRESS A / E)
keys("enter", wait=4)                       # title > menu (CONTINUE highlighted)
keys("up", wait=1)                          # START
keys("enter", wait=3)                       # the three START entries; Offline Mode is highlighted
keys("enter", wait=4)                       # Offline Mode
keys("e", wait=3)                           # welcome
keys("down", wait=1); keys("enter")         # Normal Mode
keys("left", wait=1); keys("up", wait=1); keys("enter")                 # weeks 010
keys(*["down"] * LEVELS.index(args.level), wait=0.6) if args.level != 1 else None
keys("enter")                               # starting level
keys("enter")                               # 2 Players
for _ in range(2):                          # Player Setup: Finish is five Downs away
    keys("down", "down", "down", "down", "down", wait=0.6)
    keys("enter")
keys("right", wait=1); keys("enter")        # Player 1 to Keyboard (Player 2 already is), confirm
keys("enter", wait=6)                       # Final Check: Yes
keys("e", wait=3); keys("e", wait=4)        # order
keys("e", wait=8)                           # intro text > Player 1's turn
print(proc.pid)
