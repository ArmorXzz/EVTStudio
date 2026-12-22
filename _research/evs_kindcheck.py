import sys, os, struct, collections
sys.path.insert(0, r"D:\DSHWorkplace\eboot-re\tools")
from fsys import Archive, USRDIR
from bytecode import EvtEntry, rle_decode
a = Archive(os.path.join(USRDIR,"EVT.BIN"))
ops = {}
for eid in range(a.count):
    raw = a.read(eid)
    if not raw: continue
    e = EvtEntry(rle_decode(raw))
    if not e.evs: continue
    base = e.evs[0]; cnt = struct.unpack_from("<H", base, 0)[0]
    recs = []
    for i in range(cnt):
        k, idv = struct.unpack_from("<hh", base, 4+12*i)
        recs.append((k,idv))
    for ti,t in enumerate(e.tts):
        if t["script"] < 0: continue
        aux, sc = e.scripts[t["script"]]
        if len(sc) < 8: continue
        r = struct.unpack_from("<h", sc, 4)[0]
        if 0 <= r < len(recs):
            ops.setdefault(t["op"], collections.Counter())[recs[r][0]] += 1
        else:
            ops.setdefault(t["op"], collections.Counter())[("bad", r)] += 1
for op in sorted(ops):
    print("op 0x%02x -> EVS rec kinds: %s" % (op, dict(ops[op])))
# classify kind6 ids in GRP
sys.path.insert(0, r"D:\DSHWorkplace\eboot-re\tools")
import shtxps
g = Archive(os.path.join(USRDIR,"GRP.BIN"))
for i in (14,17,541,754,792,891):
    try:
        d = g.read(i)
        print("GRP[%d] raw=%d head=%s" % (i, len(d), d[:16].hex()))
        hd = shtxps.parse_header(d, i)
        print("   -> SHTXPS %s %dx%d pal=%d" % (hd.fmt, hd.w, hd.h, hd.pal_count))
    except Exception as ex:
        print("GRP[%d] -> not SHTXPS: %s" % (i, str(ex)[:90]))
