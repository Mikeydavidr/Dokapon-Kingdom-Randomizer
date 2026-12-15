"""Start the test game and load the autosave (a resumed Player 1 / Player 2 fight on space 25), ready for pvp_round.py.

usage: python load_autosave.py [--kill PID]     closes PID first (a game this tool started earlier); prints the new process id on its last line
Keys: Enter x5 reaches the Load list (Offline Mode is the highlighted entry; never the online one), E loads, E confirms, then the turn banner.
"""
import argparse
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
GAME = Path("G:/Programming/Dokapon-Workspace/ActualGame")
ap = argparse.ArgumentParser()
ap.add_argument("--kill", type=int, default=None)
args = ap.parse_args()

if args.kill:
    subprocess.run(["taskkill", "/PID", str(args.kill), "/F"], capture_output=True)
    time.sleep(2)
proc = subprocess.Popen([str(GAME / "DkkStm.exe")], cwd=str(GAME))
time.sleep(14)
for key, wait in (("enter", 9), ("enter", 5), ("enter", 3), ("enter", 3), ("enter", 3), ("e", 3), ("e", 15)):
    subprocess.run([sys.executable, str(HERE / "drive.py"), "key", key, "--wait", str(wait)], check=True)
print(proc.pid)
