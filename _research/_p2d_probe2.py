import sys, json, os
sys.path.insert(0, r"D:\DSHWorkplace\EVTStudio")
import evt_grp
G = r"E:\PPSSPP\魔法禁书目录系列\魔禁PSP解包\GRP\GRP.BIN"
g = evt_grp.GrpArchive(G)
print("len", len(g))
for i in (14,17,541,753,754,759,791,792,793,891):
    try:
        e = g.entry_info(i)
        print(i, e)
    except Exception as ex:
        print(i, "ERR", repr(ex))
print("--- 754 decoded ---")
raw = g.read(754)
dec = evt_grp.rle_decode(raw)
print("raw", len(raw), raw[:24].hex(), "dec", len(dec), dec[:48].hex())
print("dec printable:", "".join(chr(b) if 32<=b<127 else "." for b in dec[:120]))
print("--- 792 ---")
w,h,rgba = g.decode(792)
print("792", w,h, "alpha bbox", end=" ")
xs=[];ys=[]
for y in range(h):
    for x in range(w):
        if rgba[(y*w+x)*4+3]>0: xs.append(x); ys.append(y)
print((min(xs),min(ys),max(xs),max(ys)) if xs else None)
# rect 32,48,32,16 alpha
amax=0; nz=0
for y in range(48,64):
    for x in range(32,64):
        a=rgba[(y*w+x)*4+3]
        amax=max(amax,a); nz+= a>0
print("rect(32,48,32,16): amax",amax,"nonzero",nz)
print("--- other GRPs 754/792 ---")
for path in [r"E:\PPSSPP\魔法禁书目录系列\魔法禁书目录[苏帕尔莎汉化组]\UJS00329\UJS00329\PSP_GAME\USRDIR\GRP.BIN",
             r"E:\PPSSPP\魔法禁书目录系列\魔禁PSP解包\魔禁解包工程\字库\JP_Files\GRP.BIN",
             r"E:\PPSSPP\魔法禁书目录系列\toaruPSP\PSP_GAME\USRDIR\GRP.BIN",
             r"E:\PPSSPP\魔法禁书目录系列\英文版\Toaru_Majutsu_no_Index (English Patched  03_12_19_2)\PSP_GAME\USRDIR\GRP.BIN",
             r"E:\PPSSPP\魔法禁书目录系列\tpspMOD\PSP_GAME\USRDIR\GRP.BIN"]:
    try:
        gg = evt_grp.GrpArchive(path)
        out=[]
        for i in (753,754,791,792,793):
            try:
                e=gg.entry_info(i); out.append((i, e.get("kind"), e.get("raw_size") or e.get("size")))
            except Exception as ex: out.append((i,"ERR",str(ex)[:30]))
        print(os.path.basename(os.path.dirname(os.path.dirname(path))), len(gg), out)
    except Exception as ex:
        print(path[-40:], "ERR", repr(ex))
