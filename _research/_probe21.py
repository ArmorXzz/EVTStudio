import sys, collections
sys.path.insert(0, r"D:\DSHWorkplace\EVTStudio\_research")
import texture_proto as TP
GRP = r"E:\PPSSPP\魔法禁书目录系列\魔禁PSP解包\GRP\GRP.BIN"
ga = TP.GrpArchive(GRP)
for rid, rect in [(14, (0,0,256,64)), (17, (0,0,256,64)), (541, (1,1,44,62)), (792, (32,48,32,16)), (891, (1,1,62,62))]:
    t = ga.texinfo(rid); w, h, rgba = t.to_rgba()
    cols = collections.Counter(rgba[k:k+4] for k in range(0, len(rgba), 4))
    alphas = sorted({c[3] for c in cols})
    nontrans = sum(n for c, n in cols.items() if c[3] > 0)
    u, v, rw, rh = rect
    reg = collections.Counter()
    for y in range(v, v+rh):
        for x in range(u, u+rw):
            o = (y*w + x)*4
            reg[rgba[o:o+4]] += 1
    print("== %d: %dx%d %s pal=%d used=%d distinct=%d alpha_vals=%s nontransparent_px=%d/%d" % (
        rid, w, h, t.fmt, t.pal_count, t.colors_used(), len(cols), alphas, nontrans, w*h))
    print("   palette:", [t.palette[i*4:i*4+4].hex() for i in range(t.pal_count)])
    print("   rect %s: distinct=%d top=%s" % (rect, len(reg), [(c.hex(), n) for c, n in reg.most_common(4)]))
    # non-transparent bbox
    xs=[];ys=[]
    for y in range(h):
        for x in range(w):
            o=(y*w+x)*4
            if rgba[o+3]>0: xs.append(x); ys.append(y)
    if xs: print("   alpha>0 bbox: x=%d..%d y=%d..%d" % (min(xs),max(xs),min(ys),max(ys)))
