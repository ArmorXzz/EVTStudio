import sys, struct, collections
sys.path.insert(0, r"D:\DSHWorkplace\eboot-re\tools")
sys.path.insert(0, r"D:\DSHWorkplace\EVTStudio\_research")
import bytecode as BC
import texture_proto as TP
GRP = r"E:\PPSSPP\魔法禁书目录系列\魔禁PSP解包\GRP\GRP.BIN"
ga = TP.GrpArchive(GRP)
A = BC.load("EVT.BIN")

t6 = collections.Counter()
t6kinds = collections.defaultdict(collections.Counter)
allrefs = collections.Counter()
evs_lens = collections.Counter()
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
    if len(evs0) < 4:
        continue
    cnt = struct.unpack_from("<I", evs0, 0)[0]
    evs_lens[(len(evs0), cnt)] += 1
    for k in range(cnt):
        o = 4 + 12 * k
        if o + 8 > len(evs0):
            break
        typ, rid = struct.unpack_from("<hh", evs0, o)
        allrefs[(typ, rid)] += 1
        if typ == 6:
            t6[rid] += 1
            kd = ga.kind(rid) if 0 <= rid < ga.count else "OOR"
            t6kinds[rid][kd] += 1

print("EVS[0] (len,count) histogram:", dict(evs_lens))
print("\nall type-6 ids across EVT EVS[0]:")
for rid, c in sorted(t6.items()):
    print("  id=%-5d refs=%-3d grp=%s" % (rid, c, dict(t6kinds[rid])))
print("\nall distinct (type,id) refs where type!=6 and grp kind == SHTXPS:")
for (typ, rid), c in sorted(allrefs.items()):
    if typ != 6 and 0 <= rid < ga.count and ga.kind(rid) == "SHTXPS":
        print("  type=%d id=%d refs=%d" % (typ, rid, c))
print("\nEVS[0] of eid 38:", end=" ")
dec = BC.rle_decode(A.read(38)); e = BC.EvtEntry(dec); evs0 = e.evs[0]
cnt = struct.unpack_from("<I", evs0, 0)[0]
print("len=%d cnt=%d recs=%s" % (len(evs0), cnt, [struct.unpack_from("<hh", evs0, 4+12*k) for k in range(cnt)]))
print("scripts/tts:", e.n_scripts, e.n_tt, e.n_evs, "evs lens", [len(x) for x in e.evs])
