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

# key-data stats
kstat = collections.Counter()
types = collections.Counter()
his = collections.Counter()
fidx = collections.Counter()
rec0 = collections.Counter()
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
    def evsrec(ri):
        if ri < 0 or 4 + 12 * ri + 8 > len(evs0):
            return None
        t, rid, u4, u8 = struct.unpack_from("<hhII", evs0, 4 + 12 * ri)
        return (t, rid)
    for ti, t in enumerate(e.tts):
        if t["op"] not in (0x0c, 0x0d):
            continue
        sc = e.scripts[t["script"]][1]
        if len(sc) < 18:
            continue
        evsidx = struct.unpack_from("<h", sc, 4)[0]
        rr = evsrec(evsidx)
        ttype, rid = rr if rr else (None, None)
        kinds = ga.kind(rid) if rid is not None and 0 <= rid < ga.count else "?"
        dims = texinfo(rid) if rid is not None and kinds == "SHTXPS" else None
        if t["op"] == 0x0c:
            for ki, k in enumerate(t["keys"]):
                d = k["data"]
                if len(d) < 16:
                    kstat["short"] += 1
                    continue
                u0, = struct.unpack_from("<H", d, 8)
                typ = d[9]
                fi = d[10]
                hi = d[11]
                rec1 = struct.unpack_from("<HBB", d, 12)
                types[typ] += 1
                his[hi] += 1
                fidx[fi] += 1
                rec0[u0] += 1
                kstat["key"] += 1
                if rec1[1] & 0x80:
                    kstat["single_frame"] += 1
                else:
                    kstat["multi_frame"] += 1
            # per-script frame list (non-dummy)
            frames = []
            for f in range(256):
                o = 10 + 8 * f
                if o + 8 > len(sc):
                    break
                c4, c6, c8, ca = struct.unpack_from("<4h", sc, o)
                if (c4, c6, c8, ca) != (0, 0, 128, 128):
                    frames.append((f, c4, c6, c8, ca))
            rows.append((ei, ti, "0x0c", t["script"], t["key_count"], evsidx, ttype, rid,
                         kinds, dims, frames[:4], t.get("blob_len")))
        else:
            rows.append((ei, ti, "0x0d", t["script"], t["key_count"], evsidx, ttype, rid,
                         kinds, dims, t["blob"][:2].hex(), t.get("blob_len")))

print("keys:", dict(kstat))
print("types(data[9]):", dict(types))
print("tile_hi(data[11]):", dict(his))
print("frame_idx(data[10]):", dict(fidx))
print("rec0.u16(data[8]):", dict(rec0))
print("rows:", len(rows))
for r in rows:
    ei, ti, op, sc, kc, evsidx, ttype, rid, kinds, dims, frames, bl = r
    print("eid=%-2d tt=%-2d %s script=%-2d keys=%-2d evs=%-2d type=%-2s rid=%-4s %-6s dims=%-10s frames=%s" % (
        ei, ti, op, sc, kc, evsidx, ttype, rid, kinds, dims, frames))
