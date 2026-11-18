"""The shared patch installer: describe a patch once, check it against the vanilla files, build the patched files, install and undo.

A PatchSet is what every code patch of the randomizer is made of:
  * optional new code and tables in an appended section (pe_section.py), added with `place` (its offset in the section comes back);
  * edits at virtual addresses in .text: `replace` (bytes) and `call` (a direct call into the section plus padding). Every edit states the
    bytes it expects to overwrite, and `apply` refuses to run when the exe has anything else there (a different build, or already patched).
`apply(vanilla)` returns the patched exe. `install` / `restore` copy built files into a game folder with a manifest, so that the original
files come back whatever happened in between. Hex mods (exe.HexMod) remain the format for small edits that stay inside the file.
"""
import hashlib
import json
import shutil
import struct
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .exe import BASE, Exe, foff
from .pe_section import append_section

MANIFEST = "dkrando-install.json"
BACKUP_SUFFIX = ".dkrando-orig"
_NOPS = {1: "90", 2: "6690", 3: "0F1F00", 4: "0F1F4000", 5: "0F1F440000", 6: "660F1F440000", 7: "0F1F8000000000", 8: "0F1F840000000000", 9: "660F1F840000000000"}


def nop(n: int) -> bytes:
    """n bytes of no-operation, as the longest multi-byte nops that fit."""
    out = b""
    while n > 0:
        k = min(n, 9)
        out += bytes.fromhex(_NOPS[k])
        n -= k
    return out


@dataclass
class Edit:
    va: int
    old: bytes
    new: bytes | Callable[[int], bytes]      # bytes, or a function of the section's virtual address


@dataclass
class PatchSet:
    name: str = "patch"
    section: bytearray = field(default_factory=bytearray)
    edits: list[Edit] = field(default_factory=list)

    def place(self, blob: bytes, align: int = 16) -> int:
        """Append `blob` to the new section; returns its offset in the section."""
        at = (len(self.section) + align - 1) // align * align
        self.section += b"\xCC" * (at - len(self.section)) + blob
        return at

    def replace(self, va: int, old: bytes, new: bytes) -> None:
        if len(new) != len(old):
            raise ValueError(f"edit at {va:#x}: {len(new)} new bytes for {len(old)} old ones")
        self.edits.append(Edit(va, bytes(old), bytes(new)))

    def call(self, va: int, old: bytes, target: int, pad: bytes | None = None) -> None:
        """Overwrite `old` (at least 5 bytes) with `call section+target` and padding (default: nops)."""
        pad = nop(len(old) - 5) if pad is None else pad
        if len(old) < 5 or len(pad) != len(old) - 5:
            raise ValueError(f"call at {va:#x}: {len(old)} bytes to overwrite, {len(pad)} of padding")
        self.edits.append(Edit(va, bytes(old), lambda base: b"\xE8" + struct.pack("<i", base + target - (va + 5)) + pad))

    def apply(self, vanilla: bytes | bytearray) -> bytearray:
        Exe(vanilla)                                             # the right build
        taken: list[tuple[int, int]] = []
        for e in self.edits:
            for a, b in taken:
                if e.va < b and a < e.va + len(e.old):
                    raise ValueError(f"{self.name}: edits at {e.va:#x} and {a:#x} overlap")
            taken.append((e.va, e.va + len(e.old)))
            o = foff(e.va)
            if bytes(vanilla[o:o + len(e.old)]) != e.old:
                raise ValueError(f"{self.name}: unexpected bytes at {e.va:#x} (not the vanilla exe?)")
        out, rva = append_section(vanilla, bytes(self.section)) if self.section else (bytearray(vanilla), 0)
        for e in self.edits:
            new = e.new(BASE + rva) if callable(e.new) else e.new
            assert len(new) == len(e.old)
            o = foff(e.va)
            out[o:o + len(new)] = new
        return out


# -- installing --------------------------------------------------------------------------------------------------------

def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _manifest(game: Path) -> dict:
    p = game / MANIFEST
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"files": {}}


def install(game_dir: str | Path, files: dict[str, str | Path]) -> list[str]:
    """Copy built files into the game folder. `files`: path relative to the game folder -> the built file.
    Whatever is replaced is first copied to `<name>.dkrando-orig`, unless it is one of our own earlier installs (the manifest knows its hash)
    or an original is already saved. Returns a log."""
    game = Path(game_dir)
    manifest = _manifest(game)
    log = []
    for rel, src in files.items():
        dst = game / rel
        entry = manifest["files"].get(rel)
        backup = dst.with_name(dst.name + BACKUP_SUFFIX)
        existed = dst.exists()
        ours = bool(entry and existed and _sha(dst) == entry["sha256"])
        if existed and not ours:
            if backup.exists():
                log.append(f"{rel}: changed since the last install; keeping the older saved original")
            else:
                shutil.copy2(dst, backup)
                log.append(f"{rel}: original saved as {backup.name}")
        elif ours:
            log.append(f"{rel}: replacing our earlier install")
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        manifest["files"][rel] = {"sha256": _sha(dst), "created": entry["created"] if entry else not existed}
    (game / MANIFEST).write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    return log


def restore(game_dir: str | Path) -> list[str]:
    """Undo `install`: put the saved originals back (a file that did not exist before is removed) and forget the manifest."""
    game = Path(game_dir)
    manifest = _manifest(game)
    log = []
    for rel, entry in manifest["files"].items():
        dst = game / rel
        backup = dst.with_name(dst.name + BACKUP_SUFFIX)
        if backup.exists():
            shutil.copy2(backup, dst)
            backup.unlink()
            log.append(f"{rel}: original restored")
        elif entry["created"] and dst.exists():
            dst.unlink()
            log.append(f"{rel}: removed (there was none before)")
        else:
            log.append(f"{rel}: nothing to restore")
    (game / MANIFEST).unlink(missing_ok=True)
    return log
