import sys, os, struct, collections
sys.path.insert(0, r"D:\DSHWorkplace\eboot-re\tools")
from fsys import Archive, USRDIR
from bytecode import EvtEntry, rle_decode
a = Archive(os.path.join(USRDIR,"EVT.BIN"))
E = {}
for eid in range(a.count):
    raw = a.read(eid)
    if not raw: continue
    E[eid] = EvtEntry(rle_decode(raw))
def hx(b): return " ".join("%02x"%x for x in b)
print("== op0x0d key len vs u32@0x10 / s16@0xC ==")
c=collections.Counter(); samples={}
for eid,e in E.items():
    for t in e.tts:
        if t["op"]!=0x0d: continue
        for k in t["keys"]:
            d=k["data"]; key=(k["len"], struct.unpack_from("<I",d,0x10)[0] if len(d)>=0x14 else None, struct.unpack_from("<H",d,0xC)[0] if len(d)>=0xE else None)
            c[key]+=1; samples.setdefault(k["len"],(eid,d))
print(dict(c))
for L in sorted(samples):
    eid,d = samples[L]
    print(" len=%d e%d: %s" % (L, eid, hx(d)))
print("== op0x0b keys len 112/184 ==")
seen=set()
for eid,e in E.items():
    for t in e.tts:
        if t["op"]!=0x0b: continue
        for k in t["keys"]:
            if k["len"]!=84 and k["len"] not in seen:
                seen.add(k["len"]); print(" e%d len=%d: %s" % (eid,k["len"],hx(k["data"])))
