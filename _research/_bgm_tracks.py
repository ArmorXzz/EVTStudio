# -*- coding: utf-8 -*-
"""PSPBGM track-table audit: prove Psbgm's idx_off=0x1C off-by-2 bug.

Compares Fsys(PSPBGM.BIN, idx_off=0x14) (correct: track i == entry i, per
audio_spec.md section 2 / 11.1) against Psbgm's Fsys(..., 0x1C) (entry i ==
real track i+2). Prints fact sample counts / durations / smpl loop for the
tracks reachable from 2File44 table0 = [11,13,12,0].
"""
from __future__ import annotations

import struct
import sys

STUDIO = r"D:\DSHWorkplace\EVTStudio"
sys.path.insert(0, STUDIO)
from evt_assets import Fsys  # noqa: E402

PSPBGM = r"E:\PPSSPP\魔法禁书目录系列\魔禁PSP解包\PSPBGM\PSPBGM.BIN"
TABLE0 = [11, 13, 12, 0]          # 2File44 @0x1C: FINISH, BTLLOST, BTLWON, TITLE
NAMES = {11: "BGM_INDEX_FINISH", 13: "BGM_INDEX_BTLLOST",
         12: "BGM_INDEX_BTLWON", 0: "BGM_INDEX_TITLE"}


def track_info(f: Fsys, i: int):
    b = f.read(i)
    fact = smpl = None
    q = b.find(b"fact")
    if q >= 0:
        fact = struct.unpack_from("<I", b, q + 8)[0]
    q = b.find(b"smpl")
    if q >= 0:
        smpl = (struct.unpack_from("<I", b, q + 8 + 0x2C)[0],
                struct.unpack_from("<I", b, q + 8 + 0x30)[0])
    return fact, smpl


def main():
    blob = open(PSPBGM, "rb").read()
    hdr = struct.unpack_from("<7I", blob, 0)
    print("PSPBGM header first 7 u32:", [hex(x) for x in hdr])
    print("  -> 5-u32 header (count=40, block=0x800, unit=16, shift=18, mask=0x3ffff);")
    print("     entries start at 0x14 (0x14/0x18 are entry[0]/entry[1], not header fields).")
    f14 = Fsys(PSPBGM, idx_off=0x14)
    f1c = Fsys(PSPBGM, idx_off=0x1C)
    print("\n[correct] Fsys(idx_off=0x14): track i == entry i")
    for i in range(16):
        fact, smpl = track_info(f14, i)
        print("  track %2d @0x%06X fact=%7d (%.3f s) smpl=%s" % (
            i, f14.entries[i][0], fact, fact / 44100.0, smpl))
    print("\n[buggy] Fsys(idx_off=0x1C): entry i == real track i+2")
    for i in (0, 1, 2, 11, 12, 13, 14, 15, 37, 38, 39):
        off, size, _ = f1c.entries[i]
        fact, smpl = track_info(f1c, i)
        print("  entry %2d @0x%06X fact=%s -> real track %2d" % (
            i, off, fact, i + 2 if off else -1))
    print("\ntable0 = %s -> expected (correct mapping):" % TABLE0)
    for slot, bgmno in enumerate(TABLE0):
        fact, smpl = track_info(f14, bgmno)
        bug_fact, _ = track_info(f1c, bgmno)
        print("  slot %d bgmno %2d %-18s correct: track %2d fact=%7d (%.3f s) | buggy: real track %2d fact=%7d (%.3f s)" % (
            slot, bgmno, NAMES[bgmno], bgmno, fact, fact / 44100.0,
            bgmno + 2, bug_fact, bug_fact / 44100.0))


if __name__ == "__main__":
    main()
