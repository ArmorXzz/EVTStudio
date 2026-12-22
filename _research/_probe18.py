import sys, struct, collections
sys.path.insert(0, r"D:\DSHWorkplace\eboot-re\tools")
sys.path.insert(0, r"D:\DSHWorkplace\EVTStudio\_research")
import bytecode as BC
import texture_proto as TP

GRP = r"E:\PPSSPP\魔法禁书目录系列\魔禁PSP解包\GRP\GRP.BIN"
ga = TP.GrpArchive(GRP)
A = BC.load("EVT.BIN")

def texinfo(i):
    try:
        ti = ga.texinfo(i)
        return ti.w, ti.h, ti.fmt
    except Exception:
        return None

rows = []
for ei in range(A.count):
    dec = BC.rle_decode(A.read(ei))
    if len(dec) < 8:
        continue
    try:
        e = BC.EvtEntry(dec)
    except Exception:
        continue
    if e.n_evs == 0:
        continue
    evs0 = e.evs[0]
    # resource list: count at +0 (may equal rec0.u32), records at +4+12i
    # node script index: tt['script']; evs index from script+4; rec id from EVS[0]
    for ti, t in enumerate(e.tts):
        if t["op"] not in (0x0c, 0x0d):
            continue
        sc = e.scripts[t["script"]][1]
        if len(sc) < 18:
            continue
        evsidx = struct.unpack_from("<h", sc, 4)[0]
        if 0 <= evsidx and 4 + 12 * evsidx + 8 <= len(evs0):
            ttype, rid = struct.unpack_from("<hh", evs0, 4 + 12 * evsidx)
        else:
            ttype, rid = None, None
        kind = ga.kind(rid) if rid is not None and 0 <= rid < ga.count else "-"
        dims = texinfo(rid) if kind == "SHTXPS" else None
        # state +8 and +6..+9
        st0 = struct.unpack_from("<I", sc, 0)[0]
        st6, st8 = struct.unpack_from("<hh", sc, 6)
        # frames actually referenced by op0x0c keys
        frames = {}
        if t["op"] == 0x0c:
            k0 = t["keys"][0]["data"] if t["keys"] else b""
            fi = k0[10] if len(k0) > 11 else None
            hi = k0[11] if len(k0) > 11 else None
            typ = k0[9] if len(k0) > 11 else None
            for f in range(256):
                o = 10 + 8 * f
                if o + 8 > len(sc):
                    break
                rc = struct.unpack_from("<4h", sc, o)
                frames[f] = rc
            frame = frames.get(fi)
            rows.append([ei, ti, t["op"], t["script"], t["key_count"],
                         evsidx, ttype, rid, kind,
                         "%dx%d %s" % dims if dims else "-",
                         "%d,%d,%d,%d" % frame if frame else "-",
                         fi, hi, typ, st0, st6, st8,
                         t["keys"][0]["t0"] if t["keys"] else None,
                         t["keys"][0]["t1"] if t["keys"] else None,
                         t["blob"][:2].hex()])
        else:
            rows.append([ei, ti, t["op"], t["script"], t["key_count"],
                         evsidx, ttype, rid, kind,
                         "%dx%d %s" % dims if dims else "-",
                         "-", "-", "-", "-", st0, st6, st8,
                         t["blob"][:2].hex(), "-", "-"])

out = r"D:\DSHWorkplace\EVTStudio\_research\out\evt_2d_effects.tsv"
hdr = ["eid", "tt", "op", "script", "keys", "evs_rec", "evs_type", "rid", "grp_kind",
       "dims", "rect_used", "frame_idx", "tile_hi", "type(data9)", "st0", "st6", "st8",
       "k0_t0", "k0_t1", "op0d_blob0"]
with open(out, "w", encoding="utf-8") as f:
    f.write("\t".join(hdr) + "\n")
    for r in rows:
        f.write("\t".join("-" if x is None else str(x) for x in r) + "\n")
print("wrote", out, len(rows), "rows")

# unique script-level mapping (op0x0c rows only)
uniq = collections.OrderedDict()
for r in rows:
    if r[2] != 0x0c:
        continue
    key = (r[0], r[3])
    uniq.setdefault(key, r)
print("\nunique (eid, script) op0x0c rows:", len(uniq))
for r in uniq.values():
    print("eid=%-2d script=%-2d evs=%-2d type=%-2s rid=%-4s %-10s dims=%-11s rect=%-14s frame=%s hi=%s type9=%s st8=%s" % (
        r[0], r[3], r[5], r[6], r[7], r[8],
        "%dx%d %s" % (r[10], r[11], r[12]) if False else r[9],
        r[10], r[11], r[12], r[13], r[16]))

# per-rid rect bounds based on actually used frames
print("\nrect usage per rid:")
by = collections.defaultdict(set)
for r in rows:
    if r[2] == 0x0c and r[9] != "-":
        m = r[10].split(",")
        u, v, w, h = map(int, m)
        by[r[7]].add((u, v, w, h))
for rid in sorted(by, key=lambda x: (x is None, x)):
    if rid not in (14, 17, 541, 792, 891):
        continue
    print(" rid=%s dims=%s rects=%s" % (rid, texinfo(rid), sorted(by[rid])))
print("\n784/754-like rids:", sorted(k for k in by if k not in (14, 17, 541, 792, 891)))
for rid in sorted(k for k in by if k not in (14, 17, 541, 792, 891)):
    print(" rid=%s kind=%s rects=%s" % (rid, ga.kind(rid) if rid is not None else "-", sorted(by[rid])))
