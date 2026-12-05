"""Extract plain text from HWP 5.x (Hancom Office) answer keys.

No third-party packages: HWP 5.x is an OLE2 / Compound File Binary container
whose BodyText/SectionN streams are raw-deflate compressed records.
Paragraph text lives in HWPTAG_PARA_TEXT (tag id 0x43) as UTF-16LE.
"""
from __future__ import annotations

import struct
import zlib
from pathlib import Path

HWPTAG_PARA_TEXT = 0x43
_END_OF_CHAIN = 0xFFFFFFFE
# Control characters inside PARA_TEXT. "Char" controls take 1 WCHAR,
# inline/extended controls take 8 WCHARs (code + 6 payload words + code).
_CHAR_CONTROLS = {0, 10, 13, 24, 25, 26, 27, 28, 29, 30, 31}


def _read_cfb(data: bytes):
    """Return {stream name: bytes} for every stream in a CFB file."""
    if data[:8] != b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        raise ValueError("not an OLE2/CFB file (is this really a .hwp 5.x file?)")
    h = data[:512]
    sector_size = 1 << struct.unpack_from("<H", h, 30)[0]
    mini_size = 1 << struct.unpack_from("<H", h, 32)[0]
    first_dir = struct.unpack_from("<I", h, 48)[0]
    mini_cutoff = struct.unpack_from("<I", h, 56)[0]
    first_minifat, n_minifat = struct.unpack_from("<II", h, 60)
    first_difat, n_difat = struct.unpack_from("<II", h, 68)

    def sector(i: int) -> bytes:
        start = 512 + i * sector_size
        return data[start:start + sector_size]

    difat = list(struct.unpack_from("<109I", h, 76))
    nxt = first_difat
    for _ in range(n_difat):
        s = sector(nxt)
        difat.extend(struct.unpack_from("<%dI" % (sector_size // 4 - 1), s, 0))
        nxt = struct.unpack_from("<I", s, sector_size - 4)[0]

    fat: list[int] = []
    for d in difat:
        if d < 0xFFFFFFFC:
            fat.extend(struct.unpack_from("<%dI" % (sector_size // 4), sector(d), 0))

    def chain(start: int, size: int | None = None) -> bytes:
        out, s, seen = bytearray(), start, set()
        while s != _END_OF_CHAIN and s not in seen and s < len(fat):
            seen.add(s)
            out += sector(s)
            s = fat[s]
        return bytes(out[:size] if size is not None else out)

    directory = chain(first_dir)
    entries = []
    for i in range(len(directory) // 128):
        e = directory[i * 128:(i + 1) * 128]
        name_len = struct.unpack_from("<H", e, 64)[0]
        entries.append({
            "name": e[:max(0, name_len - 2)].decode("utf-16le", "ignore"),
            "type": e[66],
            "start": struct.unpack_from("<I", e, 116)[0],
            "size": struct.unpack_from("<Q", e, 120)[0],
        })

    ministream = chain(entries[0]["start"], entries[0]["size"])
    minifat: list[int] = []
    if n_minifat:
        raw = chain(first_minifat)
        minifat = list(struct.unpack_from("<%dI" % (len(raw) // 4), raw, 0))

    def mini_chain(start: int, size: int) -> bytes:
        out, s, seen = bytearray(), start, set()
        while s != _END_OF_CHAIN and s not in seen and s < len(minifat):
            seen.add(s)
            out += ministream[s * mini_size:(s + 1) * mini_size]
            s = minifat[s]
        return bytes(out[:size])

    streams = {}
    for e in entries:
        if e["type"] != 2:  # 2 = stream
            continue
        if e["size"] < mini_cutoff:
            streams[e["name"]] = mini_chain(e["start"], e["size"])
        else:
            streams[e["name"]] = chain(e["start"], e["size"])
    return streams


def para_texts(records: bytes) -> list[str]:
    """Decode every PARA_TEXT record of a (decompressed) HWP record stream."""
    out, pos = [], 0
    while pos + 4 <= len(records):
        header = struct.unpack_from("<I", records, pos)[0]
        tag, size = header & 0x3FF, (header >> 20) & 0xFFF
        pos += 4
        if size == 0xFFF:
            size = struct.unpack_from("<I", records, pos)[0]
            pos += 4
        body = records[pos:pos + size]
        pos += size
        if tag != HWPTAG_PARA_TEXT:
            continue
        words = struct.unpack_from("<%dH" % (len(body) // 2), body, 0)
        chars, i = [], 0
        while i < len(words):
            w = words[i]
            if w >= 0x20:
                chars.append(chr(w))
                i += 1
            elif w in _CHAR_CONTROLS:
                if w in (10, 13):
                    chars.append("\n")
                i += 1
            else:  # inline / extended control: 8 WCHARs
                if w == 9:
                    chars.append("\t")
                i += 8
        out.append("".join(chars).rstrip("\n"))
    return out


def extract_text(path: str | Path) -> str:
    """Return the body text of an HWP 5.x document, one paragraph per line."""
    streams = _read_cfb(Path(path).read_bytes())
    header = streams.get("FileHeader", b"")
    compressed = len(header) >= 40 and bool(struct.unpack_from("<I", header, 36)[0] & 1)
    sections = sorted((n for n in streams if n.startswith("Section")),
                      key=lambda n: int(n[7:] or 0))
    paragraphs: list[str] = []
    for name in sections:
        raw = streams[name]
        if compressed:
            raw = zlib.decompress(raw, -15)
        paragraphs.extend(para_texts(raw))
    return "\n".join(paragraphs)
