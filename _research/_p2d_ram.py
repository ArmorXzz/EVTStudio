# -*- coding: utf-8 -*-
"""Read runtime RAM (PPSSPP state dump) at guest VA, and resolve EBOOT labels.
Mapping from eboot-re/_scratch/ram.py: state_raw.bin offset = 0x48 + (va - 0x08000000).
Label VA 0x08xxxxxx -> runtime = label + 0x4000 (rebased), so: va_ram = label + 0x4000.
"""
import struct, sys

STATE = r"C:\Users\asus\Documents\deepseek-harness\default-workspace\_scratch\state_raw.bin"
RAM_BASE = 0x08000000
DATA_OFF = 0x48
_f = None


def rd(va, n):
    global _f
    if _f is None:
        _f = open(STATE, "rb")
    _f.seek(DATA_OFF + (va - RAM_BASE))
    return _f.read(n)


def u32(va):
    return struct.unpack("<I", rd(va, 4))[0]


def s16(va):
    return struct.unpack("<h", rd(va, 2))[0]


def u16(va):
    return struct.unpack("<H", rd(va, 2))[0]


def f32(va):
    return struct.unpack("<f", rd(va, 4))[0]


def dump(va, n=0x40):
    data = rd(va, n)
    for k in range(0, len(data), 16):
        ch = data[k:k + 16]
        print("  %08X  %s  |%s|" % (va + k, " ".join("%02x" % b for b in ch),
                                    "".join(chr(b) if 32 <= b < 127 else "." for b in ch)))


if __name__ == "__main__":
    # constants used by UI_Sub_11AFD4 / UI_Sub_11B9A4
    for lab in range(0x08a0da98, 0x08a0dab0, 4):
        va = lab + 0x4000
        print("label 0x%08X (ram 0x%08X): u32=0x%08X f32=%r" % (lab, va, u32(va), f32(va)))
    print("-- table 0x08a0da74/78/7c (label) --")
    for lab in (0x08a0da70, 0x08a0da74, 0x08a0da78, 0x08a0da7c, 0x08a0da80):
        va = lab + 0x4000
        print("label 0x%08X: u32=0x%08X" % (lab, u32(va)))
