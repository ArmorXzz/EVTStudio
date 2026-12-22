# -*- coding: utf-8 -*-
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
def hx(b,n=64): return " ".join("%02x"%x for x in b[:n])
# per-op key/blob lengths
lens = collections.defaultdict(collections.Counter); blens = collections.defaultdict(collections.Counter)
for eid,e in E.items():
    for t in e.tts:
        lens[t["op"]].update(k["len"] for k in t["keys"]); blens[t["op"]].update([t["blob_len"]])
for op in (0x07,0x0b,0x0c,0x0d,0x0e,0x0f,0x10,0x11,0x14):
    print("op%02x key_lens=%s blob_lens=%s" % (op, dict(lens[op]), dict(blens[op])))
print("="*60, "\nop0x14 keys (limit 8):")
n=0
for eid,e in E.items():
    for ti,t in enumerate(e.tts):
        if t["op"]!=0x14: continue
        for j,k in enumerate(t["keys"][:2]):
            n+=1
            if n<=10:
                d=k["data"]; print(" e%d TT%02d K%d len=%d t=%d..%d raw=%s" % (eid,ti,j,k["len"],k["t0"],k["t1"],hx(d,32)))
print("op0x14 total keys:", sum(lens[0x14].values()), " per-key s16@8 dist:", collections.Counter(struct.unpack_from("<h",k["data"],8)[0] for e in E.values() for t in e.tts if t["op"]==0x14 for k in t["keys"] if k["len"]>=10).most_common(20))
print("op0x14 byte+0xA dist:", collections.Counter(k["data"][10] for e in E.values() for t in e.tts if t["op"]==0x14 for k in t["keys"] if k["len"]>=12).most_common(12))
print("op0x14 byte+0xB dist:", collections.Counter(k["data"][11] for e in E.values() for t in e.tts if t["op"]==0x14 for k in t["keys"] if k["len"]>=12).most_common(12))
print("op0x14 byte+0xC dist:", collections.Counter(k["data"][12] for e in E.values() for t in e.tts if t["op"]==0x14 for k in t["keys"] if k["len"]>=14).most_common(12))
print("op0x14 byte+0xD dist:", collections.Counter(k["data"][13] for e in E.values() for t in e.tts if t["op"]==0x14 for k in t["keys"] if k["len"]>=14).most_common(12))
print("op0x13 count:", sum(len(t["keys"]) for e in E.values() for t in e.tts if t["op"]==0x13), "TTs:", sum(1 for e in E.values() for t in e.tts if t["op"]==0x13))
print("="*60, "\nop0x10 samples:")
c10=collections.Counter(); byent={}
for eid,e in E.items():
    for ti,t in enumerate(e.tts):
        if t["op"]!=0x10: continue
        for j,k in enumerate(t["keys"]):
            d=k["data"]
            if len(d)>=16:
                p0,p1,p2,p3=struct.unpack_from("<hhhh",d,0x0A)
                c10[(p0,p1,p2,p3)]+=1
                byent.setdefault(eid,collections.Counter())[(p0,p1,p2,p3)]+=1
print("distinct (s16@0xA,s16@0xC,s16@0xE,s16@0x10):", c10.most_common(30))
for eid in sorted(byent): print("  entry %2d:" % eid, dict(byent[eid]))
print("="*60, "\nop0x0e:")
modes=collections.Counter(); cols=collections.Counter(); ent_e=set()
for eid,e in E.items():
    for t in e.tts:
        if t["op"]!=0x0e: continue
        ent_e.add(eid)
        for k in t["keys"]:
            d=k["data"]
            if len(d)>=20:
                modes[d[16]]+=1
                cols[(struct.unpack_from("<I",d,8)[0], struct.unpack_from("<I",d,12)[0])]+=1
print("entries:", sorted(ent_e), "modes:", dict(modes)); print("color pairs:", cols.most_common(24))
print("="*60, "\nop0x0f samples:")
for eid,e in E.items():
    for ti,t in enumerate(e.tts):
        if t["op"]!=0x0f: continue
        for j,k in enumerate(t["keys"][:3]):
            print(" e%d TT%02d K%d t=%d..%d raw=%s" % (eid,ti,j,k["t0"],k["t1"],hx(k["data"],16)))
        break
    else: continue
    break
print("="*60, "\nop0x0c key stats:")
b2c=collections.Counter(); b3c=collections.Counter(); loopc=collections.Counter(); s4=collections.Counter()
for eid,e in E.items():
    for t in e.tts:
        if t["op"]!=0x0c: continue
        for k in t["keys"]:
            d=k["data"]
            if len(d)>=12:
                loopc[d[8]]+=1; b3c[d[11]]+=1
                for f in range(256):
                    o=0x0A+4*f
                    if o+2<=len(d): b2c[struct.unpack_from("<b",d,o)[0]]+=1
print(" loop(byte8):", dict(loopc), " b3(byte11):", dict(b3c), " b2@0x0A+4f (top):", b2c.most_common(8))
print(" script[20] frame recs f0..f5:", [hx(E[10].scripts[20][1][8+4*f:12+4*f]) for f in range(6)], " f254..255:", [hx(E[10].scripts[20][1][8+4*f:12+4*f]) for f in (254,255)])
# crop GRP 792 UV regions as evidence
try:
    from PIL import Image
    im = Image.open("out/grp792.png").convert("RGBA")
    for name,(u,v,w,h) in (("sprite_uv_97_1_30_30",(97,1,30,30)), ("sprite_uv_32_48_32_16",(32,48,32,16))):
        im.crop((u,v,u+w,v+h)).resize((w*4,h*4), Image.NEAREST).save("out/%s_from_grp792.png" % name)
    print("cropped OK")
except Exception as ex:
    print("PIL unavailable:", ex)
