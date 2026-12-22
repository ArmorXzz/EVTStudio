import sys, struct
sys.path.insert(0, r"D:\DSHWorkplace\EVTStudio")
import evt_format, evt_timeline as T
EVT = r"E:\PPSSPP\魔法禁书目录系列\魔法禁书目录[苏帕尔莎汉化组]\UJS00329\UJS00329\PSP_GAME\USRDIR\EVT.BIN"
cont = evt_format.load_evt(EVT)
prog = cont.program(12)
for ti, node in enumerate(prog.nodes):
    if node.op == 0x0d:
        b = bytes(node.blob or b"")
        print("tt=%d node.blob len=%d hex=%s" % (ti, len(b), b.hex()))
        if len(b) >= 28:
            print("   pos=%s angle=%s scale=%s color=%s flags=%04x" % (
              struct.unpack_from("<ff", b, 4), struct.unpack_from("<f", b, 12)[0],
              struct.unpack_from("<ff", b, 16), tuple(b[24:28]), struct.unpack_from("<H", b, 0)[0]))
        for ki, k in enumerate(node.keys):
            d = bytes(k.data)
            print("   key%d len=%d d[8:16]=%s" % (ki, len(d), d[8:16].hex()))
