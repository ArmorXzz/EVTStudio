import sys, struct
sys.path.insert(0, r"D:\DSHWorkplace\eboot-re\tools")
import bytecode as BC

e = BC.EvtEntry(BC.rle_decode(BC.load("EVT.BIN").read(12)))
print("eid=12 n_scripts=%d n_tt=%d n_evs=%d" % (e.n_scripts, e.n_tt, e.n_evs))
for ti, t in enumerate(e.tts):
    if t["op"] in (0x0c, 0x0d):
        print("\nTT[%d] op=%#x b1=%d script=%d blob_len=%d b6=%d keys=%d" % (
            ti, t["op"], t["b1"], t["script"], t["blob_len"], t["b6"], t["key_count"]))
        print("  blob:", t["blob"].hex())
        for ki, k in enumerate(t["keys"][:3]):
            d = k["data"]
            print("  key%d len=%d data=%s" % (ki, k["len"], d.hex()))
for k in (17, 18):
    aux, s = e.scripts[k]
    print("\nscript[%d] len=%d:" % (k, len(s)))
    print("  +0 u32=%d +4 s16=%d +6 s16=%d +8 s16=%d" % (
        struct.unpack_from("<I", s, 0)[0], struct.unpack_from("<h", s, 4)[0],
        struct.unpack_from("<h", s, 6)[0], struct.unpack_from("<h", s, 8)[0]))
    for f in range(20):
        o = 10 + 8 * f
        if o + 8 > len(s):
            break
        c4, c6, c8, ca = struct.unpack_from("<4h", s, o)
        print("  frame[%2d] @+0x%02x = (%d,%d,%d,%d)" % (f, o, c4, c6, c8, ca))
    print("  tail:", s[-8:].hex())
