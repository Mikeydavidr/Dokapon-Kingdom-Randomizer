"""Finding a stored (uncompressed) file inside the game's .cpk archive, so a same-size replacement can be written in place.

Found 2026-12-15: the game does NOT read the loose `assets/Data_eng/dataSeq_EN/stageBase_EN.DAT`; it reads the copy inside `assets/Data_eng.cpk`
(an edited loose file left no trace in memory, and the archive holds the file raw at offset 8192, byte for byte the extracted file). So data patches have
to go into the archive. A same-size rewrite needs no table change: this just finds where the file sits by its first and last bytes.
"""
import mmap
from pathlib import Path

PROBE = 4096


def locate(cpk: str | Path, vanilla: bytes) -> int:
    """Offset of `vanilla` (or a same-size edit of it that keeps its first and last 4 KB) inside the archive; raises unless there is exactly one."""
    with open(cpk, "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as mm:
        head, tail = vanilla[:PROBE], vanilla[-PROBE:]
        hits, i = [], mm.find(head)
        while i >= 0:
            if mm[i + len(vanilla) - PROBE:i + len(vanilla)] == tail:
                hits.append(i)
            i = mm.find(head, i + 1)
    if len(hits) != 1:
        raise ValueError(f"{cpk}: the file was found {len(hits)} times (expected once); a different build, or the archive was rebuilt?")
    return hits[0]
