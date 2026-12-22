# -*- coding: utf-8 -*-
"""Read EVT runtime state + handler table + VFPU constant word from RAM/eboot."""
import struct, sys, os
sys.path.insert(0, os.path.dirname(__file__))
import _p2d_ram as R

STATE_PTR_LABEL = 0x0882B794
state = R.u32(STATE_PTR_LABEL + 0x4000)
print("state = 0x%08X" % state)

print("\n== handler table: label 0x08A14E04 (ram 0x%08X), 20 entries ==" % (0x08A14E04 + 0x4000))
for i in range(20):
    v = R.u32(0x08A14E04 + 0x4000 + i * 4)
    print("  [%2d] 0x%08X" % (i, v))

print("\n== remap table at state+0x136 (32 x 8B: eid,kind,raw,resolved) ==")
base = state + 0x136
seen = []
for i in range(0x20):
    e, k, raw, res = struct.unpack("<hhhh", R.rd(base + i * 8, 8))
    if (e, k, raw, res) != (0, 0, 0, 0):
        seen.append((i, e, k, raw, res))
for i, e, k, raw, res in seen:
    print("  [%2d] eid=%d kind=%d raw=%d resolved=%d" % (i, e, k, raw, res))
print("  (non-zero %d/32)" % len(seen))

print("\n== state+0x00..0x280 hex ==")
R.dump(state, 0x280)

print("\n== state ptr fields ==")
for off in (0, 4, 0xc, 0xe, 0x12, 0x8c, 0x93, 0x94, 0xa8, 0x238, 0x23c, 0x248, 0x24c):
    print("  state+0x%03x: u32=0x%08X" % (off, R.u32(state + off)))

# VFPU vcst word at 0x0894fbb0 and 0x0894f9e8 (eboot_cn.bin)
p = r"C:\Users\asus\Documents\deepseek-harness\default-workspace\toolchain\work\eboot_cn.bin"
d = open(p, "rb").read()
def foff(va):
    if 0 <= va < 0x210590:
        return va + 0xA0
    if 0x210600 <= va < 0x210600 + 0x5064:
        return 0x210680 + (va - 0x210600)
    return None
print("\n== raw words ==")
for label in (0x0894FBB0, 0x0894F9E8):
    o = foff(label - 0x08804000)
    w = struct.unpack("<I", d[o:o + 4])[0]
    print("  0x%08X: %08X  imm5?=%d" % (label, w, (w >> 16) & 0x1F))
