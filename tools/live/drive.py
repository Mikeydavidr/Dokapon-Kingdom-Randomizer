"""Drive the RUNNING game from a script: key presses and screenshots (a "headed" test harness).

usage: python drive.py shot NAME.png [--scale 0.33]            screenshot of the primary monitor (the game window), saved as PNG
       python drive.py key KEY [KEY ...] [--wait SECONDS]       press keys in order (enter, space, up, down, left, right, esc, z, x, e, ...)
The game reads the keyboard through DirectInput, which ignores key events that carry no hardware scan code: every press here is sent with its
scan code (KEYEVENTF_SCANCODE). Plain virtual-key events (what most automation tools send) do nothing. Arrow keys are "extended" keys.
Needs an unlocked desktop session; the game window is brought to the front first. Found 2025-11-18: Enter skips the intro, Enter opens the
menu, Up/Down move, Enter confirms (menu: START > Offline Mode / Room Creation / Room Search, so avoid pressing Enter on the online entries).
New-game flow (Offline Mode), keys that worked: Backspace = back, Up/Down/Left/Right move (the weeks odometer: Left/Right pick a digit, Up/Down change it), Enter confirms,
E = the "Press E!" / next-message key (turn order, tutorials). Screens in order: START > Offline Mode > Mode (Story / Normal / Battle Royale; Normal has no extra scenes) >
# of weeks (010) > Starting Level (Level 1) > # of players (2 Players) > Player Setup per player (Down x5 = Finish) > Controller Settings (set BOTH players to Keyboard with Right/Down,
so the physical controller is not used) > Final Check (Yes) > Order (E, E) > intro text (E ...) > Field Explanation > Player 2's turn. After the board loads, tools/live/players.py shows the state.
Esc on the title menu opens "Quit the game?" (hand starts on No; Enter on No returns). The hints say H opens keyboard settings, so the key bindings are not final here.
"""
import argparse
import ctypes
import time
from pathlib import Path

TITLE = "DOKAPON KiNGDOM CONNECT"
KEYS = {   # name: (scan code, extended?)
    "enter": (0x1C, 0), "space": (0x39, 0), "esc": (0x01, 0), "tab": (0x0F, 0), "backspace": (0x0E, 0),
    "up": (0x48, 1), "down": (0x50, 1), "left": (0x4B, 1), "right": (0x4D, 1),
    "z": (0x2C, 0), "x": (0x2D, 0), "c": (0x2E, 0), "e": (0x12, 0), "q": (0x10, 0), "a": (0x1E, 0), "s": (0x1F, 0), "d": (0x20, 0), "w": (0x11, 0),
}
for _row, _first in (("qwertyuiop", 0x10), ("asdfghjkl", 0x1E), ("zxcvbnm", 0x2C)):      # every letter key (QWERTY scan codes)
    for _i, _c in enumerate(_row):
        KEYS[_c] = (_first + _i, 0)
for _i, _c in enumerate("1234567890"):
    KEYS[_c] = (0x02 + _i, 0)
u = ctypes.windll.user32


def focus() -> None:
    h = u.FindWindowW(None, TITLE)
    if not h:
        raise SystemExit("game window not found")
    if u.IsIconic(h):
        u.ShowWindow(h, 9)                                   # SW_RESTORE: a minimized window cannot take the keys
        time.sleep(1.0)
    u.SetForegroundWindow(h)
    time.sleep(0.4)


def press(name: str, hold: float = 0.15) -> None:
    scan, ext = KEYS[name.lower()]
    flags = 0x8 | (0x1 if ext else 0)                       # KEYEVENTF_SCANCODE | KEYEVENTF_EXTENDEDKEY
    u.keybd_event(0, scan, flags, 0)
    time.sleep(hold)
    u.keybd_event(0, scan, flags | 0x2, 0)                  # key up


def shot(path: str, scale: float) -> None:
    from PIL import ImageGrab                               # pip install pillow
    img = ImageGrab.grab(bbox=(0, 0, 1920, 1080))
    img = img.resize((int(img.width * scale), int(img.height * scale)))
    img.save(path)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["shot", "key"])
    ap.add_argument("args", nargs="+")
    ap.add_argument("--scale", type=float, default=0.33)
    ap.add_argument("--wait", type=float, default=0.8)
    a = ap.parse_args()
    if a.action == "shot":
        shot(a.args[0], a.scale)
    else:
        focus()
        for k in a.args:
            press(k)
            time.sleep(a.wait)
