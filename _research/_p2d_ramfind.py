# -*- coding: utf-8 -*-
import struct
STATE = r"C:\Users\asus\Documents\deepseek-harness\default-workspace\_scratch\state_raw.bin"
d = open(STATE, "rb").read()
print("dump size 0x%X" % len(d))
for name, pat in (("state_self 0x24E70010", struct.pack("<I", 0x24E70010)),
                  ("handler0 0x0891BAA4", struct.pack("<I", 0x0891BAA4)),
                  ("handler 0x089256A4", struct.pack("<I", 0x089256A4)),
                  ("0x08A18E04", struct.pack("<I", 0x08A18E04)),
                  ("0x08A64680", struct.pack("<I", 0x08A64680)),
                  ("0x441 as u32", struct.pack("<I", 0x441))):
    idxs = []
    st = 0
    while True:
        i = d.find(pat, st)
        if i < 0 or len(idxs) >= 8:
            break
        idxs.append(i)
        st = i + 1
    print("%s: %s" % (name, ", ".join("0x%X" % i for i in idxs)))
# dump around handler-table file offset
for base in (0x48 + (0x08A18E04 - 0x08000000),):
    print("at file 0x%X:" % base, d[base:base + 64].hex())
# where is 0x0891BAA4?
i = d.find(struct.pack("<I", 0x0891BAA4))
if i >= 0:
    print("handler0 file off 0x%X -> guest(va) 0x%08X" % (i, 0x08000000 + i - 0x48))
i = d.find(struct.pack("<I", 0x24E70010))
if i >= 0:
    print("state ptr file off 0x%X -> guest(va) 0x%08X" % (i, 0x08000000 + i - 0x48))
    # read state at 0x24E70010 if possible: guest 0x24E70010 -> file off 0x48+(0x24E70010-0x08000000)
    off = 0x48 + (0x24E70010 - 0x08000000)
    print("state off in dump=0x%X (size 0x%X)" % (off, len(d)))
