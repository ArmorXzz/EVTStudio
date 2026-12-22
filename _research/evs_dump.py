# -*- coding: utf-8 -*-
import sys, os, struct
sys.path.insert(0, r"D:\DSHWorkplace\eboot-re\tools")
from fsys import Archive, USRDIR
from bytecode import EvtEntry, rle_decode
a = Archive(os.path.join(USRDIR,"EVT.BIN"))
def hx(b,n=64): return " ".join("%02x"%x for x in b[:n])
kinds = {}
for eid in range(a.count):
    raw = a.read(eid)
    if not raw: continue
    dec = rle_decode(raw); e = EvtEntry(dec)
    if eid in (10,12):
        print("="*60); print("entry",eid,"n_evs",e.n_evs,"evs lens",[len(x) for x in e.evs])
        for i,ev in enumerate(e.evs[:2]):
            print(" EVS[%d] len=%d head: %s"%(i,len(ev),hx(ev,64)))
        base = e.evs[0]
        # hypothesis A: count at +0, rec i at +0 (word0=count), kind=+4,id=+6
        cnt = struct.unpack_from("<H", base, 0)[0] if len(base)>=2 else 0
        print("  H_A count@+0 =", cnt, " len/0xc =", len(base)/12.0)
        n = min(cnt, 40)
        for i in range(n):
            off = i*12
            if off+12 > len(base): break
            w0, k, idv, w8 = struct.unpack_from("<IhhI", base, off) if off+12<=len(base) else (0,0,0,0)
            print("   rec[%2d] +0x%03x: +0=%08x kind=%d id=%d +8=%08x"%(i,off,w0,k,idv,w8))
            kinds.setdefault(k,[]).append((eid,idv))
        # hypothesis B: count at +0, rec i at +4
        print("  H_B (rec at +4):")
        for i in range(min(10, (len(base)-4)//12)):
            off = 4+i*12
            w0, k, idv = struct.unpack_from("<Ihh", base, off)
            print("   rec[%2d] +0x%03x: w0=%08x kind=%d id=%d"%(i,off,w0,k,idv))
print("="*60)
ks = {}
for eid in range(a.count):
    raw = a.read(eid)
    if not raw: continue
    e = EvtEntry(rle_decode(raw))
    if not e.evs: continue
    base = e.evs[0]
    cnt = struct.unpack_from("<H", base, 0)[0]
    for i in range(min(cnt, 64)):
        off=i*12
        if off+12>len(base): break
        w0,k,idv,w8 = struct.unpack_from("<IhhI", base, off)
        ks.setdefault(k,set()).add(idv)
for k in sorted(ks):
    print("kind %d ids: %s"%(k, sorted(ks[k])))
