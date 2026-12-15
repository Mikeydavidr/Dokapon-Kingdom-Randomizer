"""Contact sheet of the newest pvp_round.py frames: python sheet.py [N frames, default 9] -> shots/sheet.png (3 columns)."""
import glob, sys
from pathlib import Path
from PIL import Image
n = int(sys.argv[1]) if len(sys.argv) > 1 else 9
fs = sorted(glob.glob(str(Path(__file__).parent / "shots" / "r*_*.png")), key=lambda f: Path(f).stat().st_mtime)[-n:]
ims = [Image.open(f) for f in fs]
w, h = ims[0].size
rows = (len(ims) + 2) // 3
sheet = Image.new("RGB", (w * 3, h * rows))
for i, im in enumerate(ims):
    sheet.paste(im, ((i % 3) * w, (i // 3) * h))
sheet.save(Path(__file__).parent / "shots" / (sys.argv[2] if len(sys.argv) > 2 else "sheet.png"))
print(len(ims), "frames")
