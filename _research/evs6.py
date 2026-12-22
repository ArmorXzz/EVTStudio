import sys, os, struct
sys.path.insert(0, r"D:\DSHWorkplace\eboot-re\tools")
from fsys import Archive, USRDIR
from bytecode import EvtEntry, rle_decode
a = Archive(os.path.join(USRDIR,"EVT.BIN"))
for eid in range(a.count):
    raw = a.read(eid)
    if not raw: continue
    e = EvtEntry(rle_decode(raw))
    if not e.evs: continue
    base = e.evs[0]; cnt = struct.unpack_from("<H", base, 0)[0]
    recs = []
    for i in range(cnt):
        k, idv = struct.unpack_from("<hh", base, 4+12*i)
        recs.append((i,k,idv))
    k6 = [(i,idv) for i,k,idv in recs if k==6]
    if k6: print("entry %2d kind6: %s" % (eid, k6))
