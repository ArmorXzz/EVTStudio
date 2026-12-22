# -*- coding: utf-8 -*-
"""Probe GRP entries around 754 and the known EVT textures."""
import sys, os
sys.path.insert(0, r"D:\DSHWorkplace\EVTStudio")
import evt_grp

gp = evt_grp.default_grp_path()
print("grp path:", gp)
g = evt_grp.GrpArchive(gp)
print("entries:", len(g))
for i in (14, 17, 541, 754, 752, 753, 755, 756, 792, 891):
    try:
        info = g.entry_info(i)
    except Exception as e:
        info = {"err": repr(e)}
    raw = g.read(i)
    print("\nGRP[%d] kind=%s len=%d raw[:16]=%s" % (i, g.kind(i), len(raw), raw[:16].hex()))
    print("  info:", {k: (v if not isinstance(v, (bytes, bytearray)) else "<%dB>" % len(v)) for k, v in info.items()})
    if i == 754:
        print("  raw strings:", [s for s in raw.split(b"\x00") if len(s) >= 4][:8])
        open(os.path.join(os.path.dirname(__file__), "out", "grp_0754.bin"), "wb").write(raw)

# names?
try:
    names = g.list_names()
    print("\nnames:", len(names))
    for i in (14, 17, 541, 754, 792, 891):
        if i < len(names):
            print("  name[%d]=%r" % (i, names[i]))
    # any names containing 754 / maelstrom
    for i, n in enumerate(names):
        if n and ("MAEL" in n.upper() or "792" in n or "754" in n):
            print("  hit %d: %r" % (i, n))
except Exception as e:
    print("list_names err:", repr(e))
