import sys, struct
sys.path.insert(0, r"D:\DSHWorkplace\eboot-re\tools")
import bytecode as BC

A = BC.load("EVT.BIN")
seen = 0
for ei in range(A.count):
    dec = BC.rle_decode(A.read(ei))
    if dec[:2] != b"\x0e\x00" and len(dec) < 8:
        continue
    try:
        e = BC.EvtEntry(dec)
    except Exception as ex:
        continue
    for ti, t in enumerate(e.tts):
        if t["op"] != 0x0c:
            continue
        for ki, k in enumerate(t["keys"]):
            d = k["data"]
            if len(d) < 16:
                continue
            m = struct.unpack_from("<I", d, 0)[0]
            M = struct.unpack_from("<I", d, 4)[0]
            recs = []
            for f in range(40):
                o = 8 + 4 * f
                if o + 4 > len(d):
                    break
                u16, fi, hi = struct.unpack_from("<HBB", d, o)
                if fi & 0x80:
                    recs.append(("END", fi, hi))
                    break
                recs.append((u16, fi, hi))
            n = len(recs) - 1
            if n >= 2 and seen < 25:
                seen += 1
                print("eid=%d TT[%d] key%d len=%d t=[%d,%d] recs=%s" % (
                    ei, ti, ki, len(d), m, M, recs[:12]))
print("shown", seen)
