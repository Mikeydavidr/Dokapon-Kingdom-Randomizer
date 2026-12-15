"""Save-format experiment: start a new game, poke bytes into player 1's struct, save to a slot, restart, load it and read the bytes back.

usage: python savetest.py save VARIANT    new game, poke VARIANT (bag|eq|magic|all), open the Save list and stop on it (finish by hand with drive.py: E, Up, Enter)
       python savetest.py load PID_TO_KILL  restart the game, open the Load list, load the highlighted slot, report whether the game survived
"""
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
GAME = Path("G:/Programming/Dokapon-Workspace/ActualGame")


def key(*names, wait=1.5):
    for n in names:
        subprocess.run([sys.executable, str(HERE / "drive.py"), "key", n, "--wait", str(wait)], check=True)


def shot(name="../../.scratch_s.png"):
    subprocess.run([sys.executable, str(HERE / "drive.py"), "shot", str(HERE / name), "--scale", "0.4"], check=True)


def alive(pid):
    out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}"], capture_output=True, text=True).stdout
    return str(pid) in out


if sys.argv[1] == "save":
    variant = sys.argv[2]
    pid = int(subprocess.run([sys.executable, str(HERE / "new_game.py"), "--level", "1"], capture_output=True, text=True).stdout.split()[-1])
    key("e", "e", wait=2)
    code = f"""
import sys
sys.argv=['players.py','{pid}','dump']
exec(open(r'{HERE}/players.py',encoding='utf-8').read().split('cal = calendar()')[0])
b=find_base(); a=player_addr(b,0)
v='{variant}'
if v in ('bag','all'):
    write(a+0xC4,bytes([0x11,0xA1,0xA2,0xA3,0xA4,0xA5,0xA6,0xA7,0xA8,0xA9,0xAA,0xAB]))
    write(a+0xC4+12*5,bytes([0x0d,0xB1,0xB2,0xB3,0xB4,0xB5,0xB6,0xB7,0xB8,0xB9,0xBA,0xBB]))
if v in ('magic','all'):
    write(a+0x154,bytes([1,2,3]))
if v == 'bag2magic':
    write(a+0x160,bytes([0x12,0xC1,0xC2,0xC3,0xC4,0xC5,0xC6,0xC7,0xC8,0xC9,0xCA,0xCB]))
    write(a+0x160+12*3,bytes([0x0d,0xD1,0xD2,0xD3,0xD4,0xD5,0xD6,0xD7,0xD8,0xD9,0xDA,0xDB]))
    write(a+0x154,bytes([1,2,3]))
if v in ('eq','all'):
    write(a+0xC1,bytes([0x77]))
print('poked',v)
"""
    subprocess.run([sys.executable, "-c", code], check=True)
    key("x", "up", "enter")
    key("e", wait=1.5)                      # slot 17 is the highlighted slot after a first save (the list opens on the newest file)
    key("up", "enter", wait=1.0)            # "overwrite?": the hand starts on No, Up moves it to Yes
    time.sleep(2)
    shot()
    print("game pid", pid)
else:
    subprocess.run(["taskkill", "/PID", sys.argv[2], "/F"], capture_output=True)
    time.sleep(2)
    p = subprocess.Popen([str(GAME / "DkkStm.exe")], cwd=str(GAME))
    time.sleep(14)
    for k, w in (("enter", 9), ("enter", 5), ("enter", 3), ("enter", 3), ("enter", 3)):
        key(k, wait=w)
    shot()
    print("load list open, pid", p.pid)
