import sys, struct
from collections import defaultdict
sys.path.insert(0, r"D:\DSHWorkplace\eboot-re\tools")
sys.path.insert(0, r"D:\DSHWorkplace\EVTStudio\_research")
import bytecode as BC, shtxps, fsys, texture_proto as tp

GRP = r"E:\PPSSPP\魔法禁书目录系列\魔禁PSP解包\GRP\GRP.BIN"
arc = fsys.Archive(GRP)
ga = tp.GrpArchive(GRP)
bad = []
for i in range(arc.count):
    raw = arc.read(i)
    if not raw:
        continue
    try:
        d = shtxps.rle_decode(raw, None)
    except Exception:
        continue
    if d[:4] == b"SHTX":
        sn = tp.rle_sniff(raw)
        if not sn.startswith(b"SHTX"):
            bad.append((i, raw[:10].hex(), sn[:12]))
print("sniff-miss count:", len(bad))
for b in bad[:12]:
    print("  ", b)

evt = BC.load("EVT.BIN")
unions = defaultdict(lambda: [0, 0, 0, 0, 0])
for ei in range(evt.count):
    raw = evt.read(ei)
    if not raw:
        continue
    try:
        e = BC.EvtEntry(BC.rle_decode(raw))
    except Exception:
        continue
    seen = set()
    for t in e.tts:
        if t["op"] not in (0x0c, 0x0d):
            continue
        si = t["script"]
        if not (0 <= si < len(e.scripts)):
            continue
        st = e.scripts[si][1]
        evsidx = struct.unpack_from("<h", st, 4)[0]
        if not e.evs:
            continue
        ev = e.evs[0]
        cnt = struct.unpack_from("<I", ev, 0)[0]
        if not (0 <= evsidx < cnt):
            continue
        rid = struct.unpack_from("<h", ev, 4 + 12 * evsidx + 2)[0]
        if (si, rid) in seen:
            continue
        seen.add((si, rid))
        u = unions[rid]
        for f in range(16):
            o = 10 + 8 * f
            if o + 8 > len(st):
                break
            c4, c6, c8, ca = struct.unpack_from("<4h", st, o)
            if c8 <= 0 or ca <= 0:
                continue
            u[0] = max(u[0], c4 + c8)
            u[1] = max(u[1], c6 + ca)
            u[2] = max(u[2], c4)
            u[3] = max(u[3], c6)
            u[4] += 1
print("UV union by rid (max_x,max_y,min_x,min_y,frames):")
for rid, u in sorted(unions.items()):
    k = "OOR"
    if 0 <= rid < arc.count:
        k = ga.kind(rid)
    print("  rid=%-5s kind=%-5s maxx=%-4d maxy=%-4d minx=%-4d miny=%-4d frames=%d" % (rid, k, u[0], u[1], u[2], u[3], u[4]))
