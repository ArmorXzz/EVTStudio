# -*- coding: utf-8 -*-
"""2D-effect (op0x0c/0x0d/0x0e) layer extractor + PIL/numpy compositor probe.

Uses evt_format/evt_timeline/evt_grp READ-ONLY.  op0x0d params come from node.blob
(28 B: mask@0, 0@2, x@4, y@8, angle@12, sx@16, sy@20, color RGBA bytes@24..27),
NOT from key.data.  Angle is radians; screen formula:
    x' = px + cos*Lx + sin*Ly ;  y' = py - sin*Lx + cos*Ly
    Lx in [-c0*sx, (w-c0)*sx], Ly in [-c2*sy, (h-c2)*sy], c0=(w>>1 if st8 else 0)
"""
import sys, os, json, math, struct
sys.path.insert(0, r"D:\DSHWorkplace\EVTStudio")
import evt_format, evt_timeline as T
import evt_grp

EVT = r"E:\PPSSPP\魔法禁书目录系列\魔法禁书目录[苏帕尔莎汉化组]\UJS00329\UJS00329\PSP_GAME\USRDIR\EVT.BIN"
GRP = r"E:\PPSSPP\魔法禁书目录系列\魔禁PSP解包\GRP\GRP.BIN"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")
os.makedirs(OUT, exist_ok=True)
W, H = 480, 272
TEX = {
    17: "SHTXPS 512x512 T8", 14: "SHTXPS 256x64 T4", 792: "SHTXPS 128x128 T4",
    541: "SHTXPS 128x128 T4", 891: "SHTXPS 128x128 T4", 754: "PSC6 model (NOT a texture)",
    753: "SHTXPS 128x128 T4(?)",
}

cont = evt_format.load_evt(EVT)
g = evt_grp.GrpArchive(GRP)
_texcache = {}
def get_tex(rid):
    if rid in _texcache:
        return _texcache[rid]
    try:
        k = g.kind(rid)
        if k != "SHTXPS":
            _texcache[rid] = ("nontex", k, None)
            return _texcache[rid]
        w, h, rgba = g.decode(rid)
        _texcache[rid] = ("tex", k, (w, h, rgba))
    except Exception as e:
        _texcache[rid] = ("err", repr(e), None)
    return _texcache[rid]

try:
    import numpy as np
except Exception:
    np = None

def u32(b, o): return int.from_bytes(b[o:o + 4], "little")

def fade_keys(prog):
    out = []
    for ti, node in enumerate(prog.nodes):
        if node.op != 0x0E:
            continue
        for ki, key in enumerate(node.keys):
            d = bytes(key.data)
            if len(d) >= 16:
                out.append({"tt": ti, "key": ki, "t0": u32(d, 0), "t1": u32(d, 4),
                            "from": u32(d, 8), "to": u32(d, 12),
                            "type": d[16] if len(d) > 16 else 0})
    return out

def layers_at(eid, t):
    """Return (layers, fades) active at t (units).  Layers in TT order."""
    prog = cont.program(eid)
    evs = T.extract_events(prog, None)
    act = T.events_active(evs, t)
    states = [e for e in act if e.op == 0x0C]
    by_script = {}
    for e in states:
        by_script.setdefault(e.fx.get("script"), e)
    layers = []
    for e in act:
        if e.op != 0x0D:
            continue
        fx = e.fx or {}
        st = None
        rec = fx.get("evs_rec")
        for s in states:
            if s.fx.get("script") == fx.get("script") and s.fx.get("rect") is not None:
                st = s
                break
        if st is None:
            for s in states:
                if s.fx.get("evs_rec") == rec and s.fx.get("rect") is not None:
                    st = s
                    break
        if st is None:
            st = by_script.get(fx.get("script"))
        sx = (st.fx if st else {}) or {}
        rid = rec[1] if (rec and rec[0] == 6) else None
        layers.append({
            "tt": e.tt, "key": e.key_index, "t0": e.t0, "t1": e.t1, "rec": rec,
            "rid": rid, "pos": fx.get("pos"), "angle": fx.get("angle", 0.0),
            "scale": fx.get("scale"), "color": fx.get("color"),
            "rect": fx.get("rect") or sx.get("rect"), "st8": fx.get("st8", sx.get("st8", 1)),
            "t9": fx.get("t9", sx.get("t9", 0)), "tile_hi": fx.get("tile_hi", sx.get("tile_hi", 0)),
            "state_tt": st.tt if st else None,
        })
    fades = []
    for f in fade_keys(prog):
        if f["t0"] <= t <= f["t1"]:
            f = dict(f)
            f["ratio"] = (t - f["t0"]) / (f["t1"] - f["t0"]) if f["t1"] > f["t0"] else 0.0
            f["interp"] = lerp_word(f["from"], f["to"], f["ratio"])
            fades.append(f)
    return layers, fades

def lerp_word(a, b, r):
    """EVT_Sub_136A8: per-byte linear interpolation (including alpha)."""
    out = 0
    for sh in (24, 16, 8, 0):
        ca = (a >> sh) & 0xFF
        cb = (b >> sh) & 0xFF
        c = int(ca + (cb - ca) * r + 0.5) & 0xFF
        out |= c << sh
    return out

def word_argb(w):
    return ((w >> 16) & 0xFF, (w >> 8) & 0xFF, w & 0xFF, (w >> 24) & 0xFF)

# ---------------- rendering ----------------
def quad_pts(pos, angle, scale, rect, st8):
    u, v, w, h = rect
    px, py = pos
    sx, sy = scale
    c0 = (w >> 1) if st8 else 0
    c2 = (h >> 1) if st8 else 0
    ca, sa = math.cos(angle), math.sin(angle)
    def f(Lx, Ly):
        return (px + ca * Lx + sa * Ly, py - sa * Lx + ca * Ly)
    return [f(-c0 * sx, -c2 * sy), f(-c0 * sx, (h - c2) * sy),
            f((w - c0) * sx, (h - c2) * sy), f((w - c0) * sx, -c2 * sy)]

B64 = np.zeros((0, 0, 4), np.float32) if np is not None else None

def draw_quad_tex(canvas, rid, rect, st8, pos, angle, scale, color, blend):
    k, kind, tex = get_tex(rid)
    if k != "tex":
        return 0
    tw, th, rgba = tex
    ta = np.frombuffer(rgba, np.uint8).reshape(th, tw, 4).astype(np.float32) / 255.0
    u0, v0, rw, rh = rect
    px, py = pos
    sx, sy = scale
    c0 = (rw >> 1) if st8 else 0
    c2 = (rh >> 1) if st8 else 0
    ca, sa = math.cos(angle), math.sin(angle)
    pts = quad_pts(pos, angle, scale, rect, st8)
    xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
    x0 = max(0, int(math.floor(min(xs))) - 1); x1 = min(W - 1, int(math.ceil(max(xs))) + 1)
    y0 = max(0, int(math.floor(min(ys))) - 1); y1 = min(H - 1, int(math.ceil(max(ys))) + 1)
    if x1 < x0 or y1 < y0:
        return 0
    yy, xx = np.mgrid[y0:y1 + 1, x0:x1 + 1].astype(np.float32)
    dx = xx - px; dy = yy - py
    Lx = ca * dx - sa * dy
    Ly = sa * dx + ca * dy
    X = Lx / sx + c0
    Y = Ly / sy + c2
    inside = (X >= -0.5) & (X <= rw + 0.5) & (Y >= -0.5) & (Y <= rh + 0.5)
    if not inside.any():
        return 0
    tu = np.clip(np.floor(u0 + X).astype(np.int32), 0, tw - 1)
    tv = np.clip(np.floor(v0 + Y).astype(np.int32), 0, th - 1)
    src = ta[tv, tu]                       # h*W*4 RGBA 0..1 (nearest, clamp)
    tr, tg, tb, tA = color[0] / 255.0, color[1] / 255.0, color[2] / 255.0, color[3] / 255.0
    scr = src[..., 0] * tr; scg = src[..., 1] * tg; scb = src[..., 2] * tb
    sa_ = src[..., 3] * tA                  # effective alpha = tintA * texA
    sub = canvas[y0:y1 + 1, x0:x1 + 1]
    m = inside
    if blend == 2:                          # additive: dst + src*a
        sub[m, 0] = np.clip(sub[m, 0] + scr[m] * sa_[m] * 255.0, 0, 255)
        sub[m, 1] = np.clip(sub[m, 1] + scg[m] * sa_[m] * 255.0, 0, 255)
        sub[m, 2] = np.clip(sub[m, 2] + scb[m] * sa_[m] * 255.0, 0, 255)
    elif blend == 1:                        # normal alpha
        a = sa_[m][:, None]
        sub[m, :] = sub[m, :] * (1 - a) + np.stack([scr[m], scg[m], scb[m]], 1) * 255.0 * a
    elif blend == 0:                        # opaque / no blend: overwrite src
        sub[m, :] = np.stack([scr[m], scg[m], scb[m]], 1) * 255.0
    else:
        return 0
    return int(m.sum())

def draw_quad_color(canvas, rect, st8, pos, angle, scale, color, blend):
    u, v, w, h = rect
    if w <= 0 or h <= 0:
        return 0
    r, gg, b, a255 = color
    a = a255 / 255.0
    px, py = pos; sx, sy = scale
    c0 = (w >> 1) if st8 else 0
    c2 = (h >> 1) if st8 else 0
    ca, sa = math.cos(angle), math.sin(angle)
    pts = quad_pts(pos, angle, scale, rect, st8)
    xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
    x0 = max(0, int(math.floor(min(xs))) - 1); x1 = min(W - 1, int(math.ceil(max(xs))) + 1)
    y0 = max(0, int(math.floor(min(ys))) - 1); y1 = min(H - 1, int(math.ceil(max(ys))) + 1)
    if x1 < x0 or y1 < y0:
        return 0
    yy, xx = np.mgrid[y0:y1 + 1, x0:x1 + 1].astype(np.float32)
    dx = xx - px; dy = yy - py
    Lx = ca * dx - sa * dy
    Ly = sa * dx + ca * dy
    X = Lx / sx + c0
    Y = Ly / sy + c2
    inside = (X >= -0.5) & (X <= w + 0.5) & (Y >= -0.5) & (Y <= h + 0.5)
    if not inside.any():
        return 0
    sub = canvas[y0:y1 + 1, x0:x1 + 1]
    m = inside
    coll = np.array([r, gg, b], np.float32)
    if blend == 2:
        sub[m, :] = np.clip(sub[m, :] + coll * a, 0, 255)
    elif blend in (0, 1):
        aa = a if blend == 1 else 1.0
        sub[m, :] = sub[m, :] * (1 - aa) + coll * aa
    else:
        return 0
    return int(m.sum())

def draw_outline(canvas, pts, rgb):
    """1px quad outline (for 754 placeholder / 792 extent)."""
    for i in range(4):
        x0, y0 = pts[i]; x1, y1 = pts[(i + 1) % 4]
        n = int(max(abs(x1 - x0), abs(y1 - y0)) * 2) + 1
        for j in range(n + 1):
            u = j / n
            x = int(round(x0 + (x1 - x0) * u)); y = int(round(y0 + (y1 - y0) * u))
            if 0 <= x < W and 0 <= y < H and (x + y) % 6 < 3:
                canvas[y, x] = rgb

def render(eid, sec):
    t = int(round(sec * 1920))
    layers, fades = layers_at(eid, t)
    canvas = np.empty((H, W, 3), np.float32)
    canvas[:, :] = (26, 28, 34)
    info = []
    # draw in TT order: op0x0d layers then op0x0e fades per TT (fade drawn as its own event)
    seq = []
    for L in layers:
        seq.append((L["tt"], 0, L))
    for f in fades:
        seq.append((f["tt"], 1, f))
    seq.sort(key=lambda z: (z[0], z[1]))
    for tt, kindk, obj in seq:
        if kindk == 0:
            L = obj
            rect = L["rect"] or (-1, -1, -1, -1)
            rec_ = L["rec"]
            if L["rid"] is None:
                col = L["color"] or (255, 255, 255, 255)
                if rect[2] <= 0 or rect[3] <= 0:
                    continue
                blend = {0: 0, 1: 1, 2: 2}.get(L["t9"], 1)
                draw_quad_color(canvas, rect, L["st8"], L["pos"], L["angle"], L["scale"], col, blend)
                info.append("tt%-2d UNTEX rec=%s color=%s rect=%s" % (L["tt"], rec_, col, rect))
            else:
                k, kindname, tex = get_tex(L["rid"])
                if k != "tex":
                    pts = quad_pts(L["pos"], L["angle"], L["scale"], rect, L["st8"]) if rect[2] > 0 else None
                    if pts:
                        draw_outline(canvas, pts, (255, 0, 200))
                    info.append("tt%-2d GRP#%d NON-TEXTURE (%s) -> placeholder, quad pts=%s" % (
                        L["tt"], L["rid"], kindname, [(round(a), round(b)) for a, b in pts] if pts else None))
                else:
                    blend = {0: 0, 1: 1, 2: 2}.get(L["t9"], 1)
                    n = draw_quad_tex(canvas, L["rid"], rect, L["st8"], L["pos"], L["angle"], L["scale"], L["color"], blend)
                    pts = quad_pts(L["pos"], L["angle"], L["scale"], rect, L["st8"])
                    if L["rid"] == 792:
                        draw_outline(canvas, pts, (0, 210, 255))   # annotation only: 792 samples fully-transparent texels
                    info.append("tt%-2d GRP#%d rect=%s pos=(%.1f,%.1f) ang=%.3f scale=(%.2f,%.2f) color=%s blend=%d px=%d corners=%s" % (
                        L["tt"], L["rid"], tuple(round(x, 1) for x in rect), L["pos"][0], L["pos"][1],
                        L["angle"], L["scale"][0], L["scale"][1], L["color"], blend, n,
                        [(round(a), round(b)) for a, b in pts]))
        else:
            f = obj
            r, gg, b, a = word_argb(f["interp"])
            a = a / 255.0
            # EVT fade types (histogram over whole EVT: 0:168, 1:216, 2:18, 3:0):
            # 0 and 1 = normal alpha overlay (type0 on the black/white alpha tracks, type1 on coloured
            # tracks; eid10 keys 1-7 form ONE continuous track split across type0/type1), 2 = additive.
            blend = {0: 1, 1: 1, 2: 2, 3: 3}.get(f["type"], 1)
            if blend == 3:
                info.append("tt%-2d FADE type=3(multiply) skip word=0x%08X" % (f["tt"], f["interp"]))
                continue
            if blend == 2:   # type2 = additive (spec 9.2): out = dst + RGB*a
                canvas[:, :] = np.clip(canvas[:, :] + np.array([r, gg, b], np.float32) * a, 0, 255)
            else:            # type0/type1 = alpha overlay: out = dst*(1-a) + RGB*a
                canvas[:, :] = canvas[:, :] * (1 - a) + np.array([r, gg, b], np.float32) * a
            info.append("tt%-2d FADE type=%d ratio=%.3f word 0x%08X->0x%08X interp=0x%08X = ARGB(%d,%d,%d,%d) a=%.2f" % (
                f["tt"], f["type"], f["ratio"], f["from"], f["to"], f["interp"], r, gg, b, a * 255, a))
    out = np.clip(canvas, 0, 255).astype(np.uint8)
    p = os.path.join(OUT, "p2d_eid%d_t%.1f.png" % (eid, sec))
    try:
        from PIL import Image
        Image.fromarray(out, "RGB").save(p)
        saved = os.path.basename(p)
    except Exception as e:
        saved = "SAVE-FAIL %r" % e
    return {"eid": eid, "t": t, "layers": layers, "fades": fades, "info": info, "png": saved}

CASES = [(10, 2.4), (10, 5.5), (12, 3.0), (14, 3.3), (18, 14.5), (34, 9.0), (38, 5.0),
         (14, 1.8), (34, 4.6), (18, 6.0), (10, 5.2), (12, 1.5), (38, 0.2), (14, 1.7)]
allout = {}
for eid, sec in CASES:
    r = render(eid, sec)
    allout["%d@%.1f" % (eid, sec)] = r
    print("\n=== eid %d @ %.1fs (t=%d) -> %s ===" % (eid, sec, r["t"], r["png"]))
    for line in r["info"]:
        print("  ", line)
    print("   layers:", [("tt%d" % L["tt"], "rid=%s" % L["rid"], "rec=%s" % (L["rec"],)) for L in r["layers"]])

with open(os.path.join(OUT, "p2d_layers.json"), "w", encoding="utf-8") as f:
    json.dump(allout, f, indent=1, ensure_ascii=False, default=str)
print("\nwrote out/p2d_layers.json")

# texture facts
print("\n=== texture facts ===")
for rid in (17, 14, 792, 541, 891, 754, 753):
    k = g.kind(rid)
    line = "GRP#%-3d kind=%-7s" % (rid, k)
    if k == "SHTXPS":
        ti = g.texinfo(rid)
        w, h, rgba = g.decode(rid)
        arr = np.frombuffer(rgba, np.uint8).reshape(h, w, 4)
        nz = arr[..., 3] > 0
        if nz.any():
            ys, xs = np.where(nz)
            line += " %dx%d fmt=%s bbox=(%d,%d)-(%d,%d) nz=%d/%d" % (
                w, h, ti.fmt, xs.min(), ys.min(), xs.max(), ys.max(), int(nz.sum()), w * h)
        else:
            line += " %dx%d ALL-TRANSPARENT" % (w, h)
    print(line)
