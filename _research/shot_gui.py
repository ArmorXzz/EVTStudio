import os, sys, time
sys.path.insert(0, r"D:\DSHWorkplace\EVTStudio")
import evt_studio as S
evt = r"E:\PPSSPP\魔法禁书目录系列\魔法禁书目录[苏帕尔莎汉化组]\UJS00329\UJS00329\PSP_GAME\USRDIR\EVT.BIN"
app = S.EvtStudioApp()
app.attributes("-topmost", True); app.lift(); app.update()
app._load_container(evt)
app.update()
app._select_entry(14)
app.update()
app._seek(1.8 * S.UNITS_PER_SEC)
app.update()
time.sleep(1.2); app.update()
from PIL import ImageGrab
x, y, w, h = app.winfo_rootx(), app.winfo_rooty(), app.winfo_width(), app.winfo_height()
os.makedirs("docs", exist_ok=True)
out = os.path.join("docs", "gui_main.png")
ImageGrab.grab(bbox=(x, y, x+w, y+h)).save(out)
print("shot", out, w, h)
app._on_close()
