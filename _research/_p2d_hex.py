import sys, struct
sys.path.insert(0, r"D:\DSHWorkplace\EVTStudio")
import evt_format, evt_timeline as T
EVT = r"E:\PPSSPP\魔法禁书目录系列\魔法禁书目录[苏帕尔莎汉化组]\UJS00329\UJS00329\PSP_GAME\USRDIR\EVT.BIN"
cont = evt_format.load_evt(EVT)
prog = cont.program(12)
for ti, node in enumerate(prog.nodes):
    if node.op in (0x0c,0x0d):
        for ki,k in enumerate(node.keys):
            d=bytes(k.data)
            print("eid12 tt=%d op=%02x key=%d len=%d data=%s" % (ti,node.op,ki,len(d),d.hex()))
            if node.op==0x0d and len(d)>=36:
                print("   as t0,t1 + blob: pos=%s ang=%s scale=%s col=%s" % (
                    (struct.unpack_from("<ff",d,12)), struct.unpack_from("<f",d,20)[0],
                    struct.unpack_from("<ff",d,24), tuple(d[32:36])))
