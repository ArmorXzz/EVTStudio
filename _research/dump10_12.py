import sys, os, struct, collections
sys.path.insert(0, r"D:\DSHWorkplace\eboot-re\tools")
from fsys import Archive, USRDIR
from bytecode import EvtEntry, rle_decode
a = Archive(os.path.join(USRDIR,"EVT.BIN"))
def hx(b,n=48): return " ".join("%02x"%x for x in b[:n]) + ("..." if len(b)>n else "")
for eid in (10,12):
    e = EvtEntry(rle_decode(a.read(eid)))
    print("="*76); print("entry",eid,"n_scripts",e.n_scripts,"n_tt",e.n_tt,"n_evs",e.n_evs)
    used = {}
    for t in e.tts:
        if t["script"]>=0: used.setdefault(t["script"],[]).append("TT%02d:op%02x"%(t["tt_index"] if "tt_index" in t else -1,t["op"]))
    for si,(aux,sc) in enumerate(e.scripts):
        print(" SCRIPT[%2d] aux=0x%04x len=%d  %s" % (si,aux,len(sc),hx(sc,40)))
    for ti,t in enumerate(e.tts):
        ks=" ".join("k%d[len%d,t%d..%d]"%(j,k["len"],k["t0"],k["t1"]) for j,k in enumerate(t["keys"]))
        print(" TT[%02d] op=%02x script=%2d blob=%s keys(%d): %s" % (ti,t["op"],t["script"],hx(t["blob"],28),t["key_count"],ks))
        if t["op"] in (0x0e,0x0f,0x10,0x14,0x0b,0x0c,0x0d,0x07):
            for j,k in enumerate(t["keys"]):
                print("    KEY[%d] len=%d: %s" % (j,k["len"],hx(k["data"],64)))
print("="*76)
bad=[]
for eid in range(a.count):
    raw=a.read(eid)
    if not raw: continue
    e=EvtEntry(rle_decode(raw))
    if not e.evs: continue
    base=e.evs[0]; cnt=struct.unpack_from("<H",base,0)[0]
    recs=[struct.unpack_from("<hh",base,4+12*i) for i in range(cnt)]
    for ti,t in enumerate(e.tts):
        if t["op"] in (0x0c,0x0d) and t["script"]>=0:
            aux,sc=e.scripts[t["script"]]
            if len(sc)>=6:
                r=struct.unpack_from("<h",sc,4)[0]
                if not(0<=r<len(recs)) or recs[r][0]!=6:
                    bad.append((eid,ti,t["op"],t["script"],hx(sc,12)))
for b in bad[:16]: print("ODD:",b)
print("odd count", len(bad))
