"""Appends one executable section to a PE file (the mixed-pool helper does not fit in .text's slack).

Section count + 1, SizeOfImage, one more section header (the header table has room for exactly one), the bytes appended at the end of
the file. Code in the section is reached by direct calls from patched spots in .text (an indirect call would have to pass Control
Flow Guard, which only knows the original sections). The ConnectModInstaller's hex format cannot do this (it refuses edits past the end
of the file), so the mixed pool is installed by writing the whole patched exe (see mixed.py).
"""
import struct

NAME = b".dkmod\0\0"
CHARACTERISTICS = 0x60000020          # code, executable, readable
WRITABLE = 0x80000000                 # added when the section also holds data that the code changes


def _align(v: int, a: int) -> int:
    return (v + a - 1) // a * a


def append_section(vanilla: bytes | bytearray, content: bytes, writable: bool = False) -> tuple[bytearray, int]:
    """-> (patched exe, the new section's RVA). `writable` makes the section read/write/execute (data that the patched code stores into)."""
    d = vanilla
    pe = struct.unpack_from("<I", d, 0x3C)[0]
    nsec = struct.unpack_from("<H", d, pe + 6)[0]
    opt = pe + 24
    sec_align, file_align = struct.unpack_from("<II", d, opt + 32)
    table = opt + struct.unpack_from("<H", d, pe + 20)[0]
    last_rva_end = last_raw_end = 0
    first_raw = 1 << 62
    for i in range(nsec):
        h = table + 40 * i
        vs, rva, rs, ro = struct.unpack_from("<IIII", d, h + 8)
        last_rva_end, last_raw_end, first_raw = max(last_rva_end, rva + vs), max(last_raw_end, ro + rs), min(first_raw, ro)
    if d[table + 40 * nsec - 40:table + 40 * nsec - 32] == NAME or any(d[table + 40 * i:table + 40 * i + 8] == NAME for i in range(nsec)):
        raise ValueError("the exe already has a .dkmod section: patch the vanilla exe")
    new_rva, new_raw = _align(last_rva_end, sec_align), _align(max(last_raw_end, len(d)), file_align)
    header = table + 40 * nsec
    if header + 40 > first_raw:
        raise ValueError("no room for another section header")
    if len(d) != last_raw_end:
        raise ValueError("data after the last section (certificate/overlay): not handled")
    raw_size = _align(len(content), file_align)
    out = bytearray(d)
    out += b"\0" * (new_raw - len(out))
    out += content + b"\0" * (raw_size - len(content))
    struct.pack_into("<H", out, pe + 6, nsec + 1)
    struct.pack_into("<I", out, opt + 56, _align(new_rva + len(content), sec_align))     # SizeOfImage
    out[header:header + 40] = NAME + struct.pack("<IIIIIIHHI", len(content), new_rva, raw_size, new_raw, 0, 0, 0, 0, CHARACTERISTICS | (WRITABLE if writable else 0))
    return out, new_rva
