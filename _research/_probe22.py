import sys
sys.path.insert(0, r"D:\DSHWorkplace\EVTStudio\_research")
import texture_proto as TP
GRP = r"E:\PPSSPP\魔法禁书目录系列\魔禁PSP解包\GRP\GRP.BIN"
ga = TP.GrpArchive(GRP)
t = ga.texinfo(792)
w, h = t.w, t.h
idx = t.indices
pal = t.palette
# coarse map: 16x16 cells of 8x8, show max alpha
print("792 alpha map (16x16 cells, 8x8 px each, hex digit=max alpha/17):")
for cy in range(16):
    row = ""
    for cx in range(16):
        m = 0
        for y in range(cy*8, cy*8+8):
            for x in range(cx*8, cx*8+8):
                a = pal[idx[y*w+x]*4+3]
                if a > m: m = a
        row += "0123456789abcdef"[min(15, m//16)]
    print("%3d %s" % (cy*8, row))
print("rows 44..70 max alpha:", [max(pal[idx[y*w+x]*4+3] for x in range(w)) for y in range(44, 71)])
# also script18 first 32 bytes of eid12
sys.path.insert(0, r"D:\DSHWorkplace\eboot-re\tools")
import bytecode as BC
A = BC.load("EVT.BIN")
e = BC.EvtEntry(BC.rle_decode(A.read(12)))
for k in (17, 18):
    sc = e.scripts[k][1]
    print("script", k, "len", len(sc), "hex0..48:", sc[:48].hex())
