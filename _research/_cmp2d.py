# -*- coding: utf-8 -*-
"""对比 Tk 预览合成结果与 _research 参考渲染（p2d_*.png）。"""
import os, sys, time
sys.path.insert(0, r"D:\DSHWorkplace\EVTStudio")
import evt_studio as S
from PIL import Image, ImageChops, ImageStat

EVT = r"E:\PPSSPP\魔法禁书目录系列\魔法禁书目录[苏帕尔莎汉化组]\UJS00329\UJS00329\PSP_GAME\USRDIR\EVT.BIN"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")
REF = OUT
CASES = [
    (14, 1.7, "eid14_t1.7"),
    (14, 1.8, "eid14_t1.8"),
    (34, 4.55, "eid34_t4.55"),
    (34, 4.6, "eid34_t4.6"),
    (18, 6.0, "eid18_t6.0"),
    (18, 5.0, "eid18_t5.0"),
    (10, 5.2, "eid10_t5.2"),
    (12, 1.5, "eid12_t1.5"),
    (10, 2.4, "eid10_t2.4"),
    (10, 5.5, "eid10_t5.5"),
    (12, 3.0, "eid12_t3.0"),
    (14, 3.3, "eid14_t3.3"),
    (38, 5.0, "eid38_t5.0"),
]

app = S.EvtStudioApp()
app.withdraw()
app.update()
app._load_container(EVT)
app.update()
for eid, t, tag in CASES:
    app._select_entry(eid)
    app.update()
    app._seek(t * S.UNITS_PER_SEC)
    app.update()
    img = getattr(app, "_pv_last", None)
    if img is None:
        print("%-14s no _pv_last" % tag)
        continue
    txt = os.path.join(OUT, "tk_%s.png" % tag)
    img.convert("RGB").save(txt)
    refp = os.path.join(REF, "p2d_%s.png" % tag)
    if os.path.exists(refp):
        ref = Image.open(refp).convert("RGB")
        if ref.size != img.size:
            ref = ref.resize(img.size)
        d = ImageChops.difference(ref, img.convert("RGB"))
        st = ImageStat.Stat(d)
        m = sum(st.mean) / 3.0
        mx = max(st.extrema[i][1] for i in range(3))
        # pixels differing by > 12 in any channel
        n = 0
        for px in d.getdata():
            if px[0] > 12 or px[1] > 12 or px[2] > 12:
                n += 1
        pct = 100.0 * n / (img.size[0] * img.size[1])
        print("%-14s mean=%5.2f max=%3d diffpix=%5.2f%%  fade=[%s]" % (
            tag, m, mx, pct, app.lbl_fade.cget("text")))
    else:
        print("%-14s (no ref)" % tag)
app._on_close()
