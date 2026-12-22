# -*- coding: utf-8 -*-
import struct, sys, os
sys.path.insert(0, os.path.dirname(__file__))
import _p2d_ram as R

print("probe candidate pointers at label vs label+0x4000:")
for lab in (0x0882B794, 0x0882B798, 0x08A0DA74, 0x08A0DA78, 0x08A0DA7C, 0x08A0DA70):
    for d in (0, 0x4000):
        try:
            v = R.u32(lab + d)
            print("  0x%08X (+0x%X): 0x%08X" % (lab, d, v))
        except Exception as e:
            print("  0x%08X (+0x%X): ERR %s" % (lab, d, e))

print("\nstate candidates:")
for cand in (0x24E70010, 0x0882B794, 0x08A2D794, 0x08800000 + 0x24E70010):
    try:
        print("  state=0x%08X: +0x248=0x%X  +0x0=0x%X" % (cand, R.u32(cand + 0x248), R.u32(cand)))
    except Exception as e:
        print("  state=0x%08X: ERR %s" % (cand, e))
