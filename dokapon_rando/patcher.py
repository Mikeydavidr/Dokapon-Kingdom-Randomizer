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

from .exe import BASE, TEXT_RAW_SIZE, TEXT_VIRTUAL_SIZE, TEXT_VIRTUAL_SIZE_OFFSET, Exe, HexMod, foff, rva_to_va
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
    offset: int                              # file offset of the first byte
    old: bytes                               # what the vanilla exe must hold there
    new: bytes | Callable[[int], bytes]      # bytes, or a function of the section's virtual address
    va: int | None = None                    # the virtual address when the edit was given as one (messages, call displacements)

    @property
    def where(self) -> str:
        return f"{self.va:#x}" if self.va is not None else f"file offset {self.offset:#x}"


@dataclass
class PatchSet:
    name: str = "patch"
    section: bytearray = field(default_factory=bytearray)
    edits: list[Edit] = field(default_factory=list)
    writable: bool = False                   # the section also holds data the code writes (read/write/execute)
    fixups: list[tuple[int, int]] = field(default_factory=list)   # (offset of a rel32 field in the section, the .text VA it must reach)
    _slack_mapped: bool = False

    def next_at(self, align: int = 16) -> int:
        """The offset the next `place` with this alignment will return."""
        return (len(self.section) + align - 1) // align * align

    def reach(self, section_offset: int, target_va: int) -> None:
        """The rel32 at `section_offset` (inside the section) becomes the displacement to `target_va`, once the section's address is known."""
        self.fixups.append((section_offset, target_va))

    def place(self, blob: bytes, align: int = 16) -> int:
        """Append `blob` to the new section; returns its offset in the section."""
        at = (len(self.section) + align - 1) // align * align
        self.section += b"\xCC" * (at - len(self.section)) + blob
        return at

    def replace(self, va: int, old: bytes, new: bytes) -> None:
        """Overwrite `old` at a .text virtual address with `new` (same length)."""
        if len(new) != len(old):
            raise ValueError(f"edit at {va:#x}: {len(new)} new bytes for {len(old)} old ones")
        self.edits.append(Edit(foff(va), bytes(old), bytes(new), va))

    def replace_file(self, offset: int, old: bytes, new: bytes) -> None:
        """The same at a raw file offset (headers)."""
        if len(new) != len(old):
            raise ValueError(f"edit at file offset {offset:#x}: {len(new)} new bytes for {len(old)} old ones")
        self.edits.append(Edit(offset, bytes(old), bytes(new)))

    def call(self, va: int, old: bytes, target: int, pad: bytes | None = None) -> None:
        """Overwrite `old` (at least 5 bytes) with `call section+target` and padding (default: nops)."""
        pad = nop(len(old) - 5) if pad is None else pad
        if len(old) < 5 or len(pad) != len(old) - 5:
            raise ValueError(f"call at {va:#x}: {len(old)} bytes to overwrite, {len(pad)} of padding")
        self.edits.append(Edit(foff(va), bytes(old), lambda base: b"\xE8" + struct.pack("<i", base + target - (va + 5)) + pad, va))

    def jump(self, va: int, old: bytes, target: int, opcode: bytes = b"\xE9") -> None:
        """Point the jump at `va` (`opcode` + rel32: E9, or 0F 8x for a conditional one) at section+target."""
        if len(old) != len(opcode) + 4:
            raise ValueError(f"jump at {va:#x}: {len(old)} bytes for a {len(opcode) + 4}-byte jump")
        self.edits.append(Edit(foff(va), bytes(old), lambda base: opcode + struct.pack("<i", base + target - (va + len(old))), va))

    def slack(self, rva: int, code: bytes) -> None:
        """Put `code` in the unused end of .text (the zero padding after its virtual size; the first call also maps it).
        The spot must still be zero in the vanilla exe."""
        self.map_slack()
        self.replace(rva_to_va(rva), bytes(len(code)), code)

    def map_slack(self) -> None:
        """Make the padding after .text's VirtualSize part of the mapped section so code placed there runs. Safe to call twice."""
        if not self._slack_mapped:
            self._slack_mapped = True
            self.replace_file(TEXT_VIRTUAL_SIZE_OFFSET, struct.pack("<I", TEXT_VIRTUAL_SIZE), struct.pack("<I", TEXT_RAW_SIZE))

    def apply(self, vanilla: bytes | bytearray) -> bytearray:
        Exe(vanilla)                                             # the right build
        taken: list[Edit] = []
        for e in self.edits:
            for t in taken:
                if e.offset < t.offset + len(t.old) and t.offset < e.offset + len(e.old):
                    raise ValueError(f"{self.name}: edits at {e.where} and {t.where} overlap")
            taken.append(e)
            if bytes(vanilla[e.offset:e.offset + len(e.old)]) != e.old:
                raise ValueError(f"{self.name}: unexpected bytes at {e.where} (not the vanilla exe, or already patched?)")
        if not self.section:
            return self._write(bytearray(vanilla), 0)
        _, rva = append_section(vanilla, bytes(self.section), self.writable)      # the address does not depend on the content
        content = bytearray(self.section)
        for off, target in self.fixups:
            struct.pack_into("<i", content, off, target - (BASE + rva + off + 4))
        out, rva = append_section(vanilla, bytes(content), self.writable)
        return self._write(out, BASE + rva)

    def _write(self, out: bytearray, section_va: int) -> bytearray:
        for e in self.edits:
            new = e.new(section_va) if callable(e.new) else e.new
            assert len(new) == len(e.old)
            out[e.offset:e.offset + len(new)] = new
        return out

    def hex_mod(self) -> HexMod:
        """The edits as a ConnectModInstaller hex mod. Only for patches that stay inside the file (no appended section)."""
        if self.section:
            raise ValueError(f"{self.name} adds a section, which a hex mod cannot carry")
        mod = HexMod()
        for e in self.edits:
            mod.add(e.offset, e.new)
        return mod

    def write(self, path: str | Path) -> Path:
        """Write the hex mod (see hex_mod)."""
        return self.hex_mod().write(path)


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


def install_inside(game_dir: str | Path, rel: str, offset: int, old: bytes, new: bytes) -> list[str]:
    """Overwrite `len(new)` bytes at `offset` of an existing big file (an archive) in place; the whole file is first copied to `<name>.dkrando-orig` (once).
    The bytes there must be `old` (the vanilla ones) or our own earlier write (the manifest says the file is ours and unchanged since). Same size only."""
    if len(old) != len(new):
        raise ValueError("an in-place write keeps the size")
    game = Path(game_dir)
    manifest = _manifest(game)
    dst = game / rel
    entry = manifest["files"].get(rel)
    backup = dst.with_name(dst.name + BACKUP_SUFFIX)
    ours = bool(entry and _sha(dst) == entry["sha256"])
    with open(dst, "rb") as f:
        f.seek(offset)
        there = f.read(len(old))
    if there != old and not ours:
        raise ValueError(f"{rel}: unexpected bytes at {offset:#x} (neither the vanilla file nor our earlier write)")
    log = []
    if not backup.exists() and not ours:
        shutil.copy2(dst, backup)
        log.append(f"{rel}: original saved as {backup.name}")
    elif ours:
        log.append(f"{rel}: replacing our earlier write")
    with open(dst, "r+b") as f:
        f.seek(offset)
        f.write(new)
    manifest["files"][rel] = {"sha256": _sha(dst), "created": False}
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
