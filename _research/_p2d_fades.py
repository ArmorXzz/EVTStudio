import sys
from collections import Counter
sys.path.insert(0, r"D:\DSHWorkplace\EVTStudio")
import evt_format
EVT = r"E:\PPSSPP\魔法禁书目录系列\魔法禁书目录[苏帕尔莎汉化组]\UJS00329\UJS00329\PSP_GAME\USRDIR\EVT.BIN"
cont = evt_format.load_evt(EVT)
c = Counter(); ex={}
for ei, ent in enumerate(cont.entries):
    try: prog = cont.program(ei)
    except Exception: continue
    for node in prog.nodes:
        if node.op == 0x0e:
            for k in node.keys:
                d = bytes(k.data)
                if len(d)>=16:
                    for off in (8,12):
                        w = int.from_bytes(d[off:off+4],"little"); c[w]+=1; ex.setdefault(w, ei)
for w,n in c.most_common(40):
    print("0x%08X  x%-3d eid=%s" % (w,n,ex[w]))
