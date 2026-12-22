import sys, os, struct
sys.path.insert(0, r"D:\DSHWorkplace\eboot-re\tools")
from fsys import Archive, USRDIR
from bytecode import EvtEntry, rle_decode
a = Archive(os.path.join(USRDIR,"EVT.BIN"))
def hx(b,n=96): return " ".join("%02x"%x for x in b[:n])
for eid in (10,12):
    e = EvtEntry(rle_decode(a.read(eid)))
    print("== entry", eid, "TTs", len(e.tts))
    for ti,t in enumerate(e.tts):
        if t["op"] in (0x01,0x05,0x06,0x11) or (eid==10 and ti>=36) or (eid==12 and ti>=50):
            print(" TT%02d op=%02x script=%d blob=%s keys(%d)" % (ti,t["op"],t["script"],hx(t["blob"],48),len(t["keys"])))
            for j,k in enumerate(t["keys"][:2]):
                print("   K%d len=%d t=%d..%d: %s" % (j,k["len"],k["t0"],k["t1"],hx(k["data"],120)))
