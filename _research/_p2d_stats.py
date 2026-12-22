import sys, struct
from collections import Counter
sys.path.insert(0, r"D:\DSHWorkplace\EVTStudio")
import evt_format, evt_timeline as T
EVT = r"E:\PPSSPP\魔法禁书目录系列\魔法禁书目录[苏帕尔莎汉化组]\UJS00329\UJS00329\PSP_GAME\USRDIR\EVT.BIN"
cont = evt_format.load_evt(EVT)
angs=Counter(); fades=[]; deg=[]
for ei, ent in enumerate(cont.entries):
    try: prog = cont.program(ei)
    except Exception: continue
    for ti, node in enumerate(prog.nodes):
        if node.op == 0x0d and len(node.blob)>=28:
            a = struct.unpack_from("<f", node.blob, 12)[0]
            angs[round(a,4)] += 1
        if node.op == 0x0e:
            for k in node.keys:
                d = bytes(k.data)
                if len(d)>=16:
                    frm = int.from_bytes(d[8:12],"little"); to = int.from_bytes(d[12:16],"little")
                    typ = d[16] if len(d)>16 else -1
                    fades.append((ei,ti,frm,to,typ))
print("ANGLE histogram (radians?, top):", angs.most_common(24))
print("FADES:", len(fades))
for x in fades[:26]:
    print("  eid=%d tt=%d from=0x%08X to=0x%08X type=%d" % x)
