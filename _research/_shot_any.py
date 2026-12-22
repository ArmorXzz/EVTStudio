import os, sys, time
sys.path.insert(0, r"D:\DSHWorkplace\EVTStudio")
import evt_studio as S
from PIL import ImageGrab, Image
evt = r"E:\PPSSPP\魔法禁书目录系列\魔法禁书目录[苏帕尔莎汉化组]\UJS00329\UJS00329\PSP_GAME\USRDIR\EVT.BIN"
eid = int(sys.argv[1]); t = float(sys.argv[2]); out = sys.argv[3]
app = S.EvtStudioApp()
app.attributes("-topmost", True); app.lift(); app.update()
app._load_container(evt); app.update()
app._select_entry(eid); app.update()
app._seek(t * S.UNITS_PER_SEC); app.update()
time.sleep(0.8); app.update()
x, y, w, h = app.winfo_rootx(), app.winfo_rooty(), app.winfo_width(), app.winfo_height()
ImageGrab.grab(bbox=(x, y, x+w, y+h)).save(out)
# crop pv canvas region
pv = app.pv
px, py = pv.winfo_rootx() - x, pv.winfo_rooty() - y
pw, ph = pv.winfo_width(), pv.winfo_height()
im = Image.open(out)
im.crop((px-6, py-24, px+pw+6, py+ph+60)).resize(((pw+12)*2, (ph+84)*2), Image.NEAREST).save(out.replace(".png", "_pv.png"))
print("shot", out, "eid", eid, "t", t, "pv", px, py, pw, ph)
app._on_close()
