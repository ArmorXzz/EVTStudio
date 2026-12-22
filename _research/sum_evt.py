# -*- coding: utf-8 -*-
"""sum_evt.py — 紧凑视图：TT 列表 / script 引用 / 每 op 字段统计。"""
import os, sys, struct, collections

sys.path.insert(0, r"D:\DSHWorkplace\eboot-re\tools")
from fsys import Archive, USRDIR  # noqa
from bytecode import EvtEntry, rle_decode  # noqa

EVT = os.path.join(USRDIR, "EVT.BIN")


def load():
    a = Archive(EVT)
    res = []
    for eid in range(a.count):
        raw = a.read(eid)
        if not raw:
            res.append((eid, b"", None)); continue
        dec = rle_decode(raw)
        res.append((eid, dec, EvtEntry(dec)))
    return a, res


def hx(b, n=32):
    return " ".join("%02x" % x for x in b[:n]) + ("..." if len(b) > n else "")


def main(argv):
    sys.stdout.reconfigure(encoding="utf-8")
    cmd = argv[1] if len(argv) > 1 else "tt"
    a, res = load()
    if cmd == "tt":
        for eid in [int(x) for x in argv[2:]] or [10, 12]:
            _, dec, e = res[eid]
            print("=" * 70)
            print("entry %d  dec=%d n_tt=%d n_evs=%d n_scripts=%d" % (eid, len(dec), e.n_tt, e.n_evs, e.n_scripts))
            for ti, t in enumerate(e.tts):
                ks = " ".join("[%d..%d len%d]" % (k["t0"], k["t1"], k["len"]) for k in t["keys"])
                print("TT[%02d] op=%02x script=%2d blen=%d blob=%s keys(%d): %s"
                      % (ti, t["op"], t["script"], t["blob_len"], hx(t["blob"], 24), t["key_count"], ks))
    elif cmd == "scripts":
        # 对每个 entry 列出被引用的 script 与内容摘要
        for eid in [int(x) for x in argv[2:]] or [10, 12]:
            _, dec, e = res[eid]
            print("=" * 70)
            print("entry %d scripts (referenced by TT):" % eid)
            used = {}
            for t in e.tts:
                if t["script"] >= 0:
                    used.setdefault(t["script"], []).append((t["op"], t["off"]))
            for si in sorted(used):
                aux, sc = e.scripts[si]
                print("SCRIPT[%d] aux=0x%04x len=%d used_by=%s" % (si, aux, len(sc), used[si]))
                for k in range(0, min(len(sc), 128), 16):
                    print("   +%03x: %s" % (k, hx(sc[k:k + 16], 16)))
    elif cmd == "op":
        op = int(argv[2], 0)
        eid = int(argv[3]) if len(argv) > 3 else 10
        _, dec, e = res[eid]
        for ti, t in enumerate(e.tts):
            if t["op"] != op:
                continue
            print("=" * 70)
            print("entry %d TT[%02d] op=%02x script=%d blob_len=%d blob=%s" % (eid, ti, op, t["script"], t["blob_len"], hx(t["blob"], 256)))
            if t["script"] >= 0:
                aux, sc = e.scripts[t["script"]]
                print("  SCRIPT[%d] len=%d: %s" % (t["script"], len(sc), hx(sc, 96)))
            for ji, k in enumerate(t["keys"]):
                print("  KEY[%d] len=%d t0=%d t1=%d" % (ji, k["len"], k["t0"], k["t1"]))
                d = k["data"]
                for o in range(0, len(d), 16):
                    print("    +%03x: %s" % (o, hx(d[o:o + 16], 16)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
