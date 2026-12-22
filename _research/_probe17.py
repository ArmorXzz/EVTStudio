import sys, struct
sys.path.insert(0, r"D:\DSHWorkplace\EVTStudio\_research")
import texture_proto as TP

ga = TP.GrpArchive(r"E:\PPSSPP\魔法禁书目录系列\魔禁PSP解包\GRP\GRP.BIN")
for i in (754, 742, 755, 756, 757, 741, 743, 744, 745, 746, 738):
    raw = ga.read(i)
    dec = ga.decompress(i)
    print("entry %d: raw=%d dec=%d head=%s" % (i, len(raw), len(dec), dec[:24].hex()))
    if i in (754, 742):
        print("   full:", dec.hex())
