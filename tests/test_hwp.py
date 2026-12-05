import struct

from autograder.hwp import HWPTAG_PARA_TEXT, para_texts


def record(tag: int, payload: bytes) -> bytes:
    return struct.pack("<I", tag | (len(payload) << 20)) + payload


def utf16(*words: int) -> bytes:
    return struct.pack("<%dH" % len(words), *words)


def test_para_text_skips_inline_controls_and_keeps_tabs():
    text = [ord(c) for c in "a = 5"]
    tab = [9] + [0] * 6 + [9]            # tab is an 8-WCHAR inline control
    field = [3, 0x6c64, 0x6f63, 0, 0, 0, 0, 3]  # field start control with payload
    payload = utf16(*field, *text, *tab, *[ord(c) for c in "// 1"], 13)
    stream = record(0x42, b"\0" * 12) + record(HWPTAG_PARA_TEXT, payload)
    assert para_texts(stream) == ["a = 5\t// 1"]
