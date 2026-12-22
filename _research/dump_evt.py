# -*- coding: utf-8 -*-
"""dump_evt.py — 读取 EVT.BIN，按 entry dump 全部 TT（op/blob/keys），并做逐 op 统计。
用法:
  python dump_evt.py dump 10 12          # 完整 dump 指定 entry
  python dump_evt.py stats               # 逐 op key 长度/字段统计
  python dump_evt.py hex 10              # 原始解压 hex（含 TT 表）
"""
import os, sys, struct, io, collections

sys.path.insert(0, r"D:\DSHWorkplace\eboot-re\tools")
from fsys import Archive, USRDIR  # noqa
from bytecode import EvtEntry, rle_decode, u16, s16, u32  # noqa

EVT = os.path.join(USRDIR, "EVT.BIN")
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")
os.makedirs(OUT, exist_ok=True)


def load_entries():
    a = Archive(EVT)
    res = []
    for eid in range(a.count):
        raw = a.read(eid)
        if not raw:
            res.append((eid, b"", None))
            continue
        try:
            dec = rle_decode(raw)
        except Exception as ex:
            res.append((eid, raw, None))
            continue
        res.append((eid, dec, EvtEntry(dec)))
    return a, res


def hx(b):
    return " ".join("%02x" % x for x in b)


def dump_entry(eid, dec, e):
    L = []
    L.append("=" * 78)
    L.append("EVT entry %d  raw=%d  decoded=%d  n_scripts=%d n_tt=%d n_evs=%d end=0x%x errors=%s"
             % (eid, 0, len(dec), e.n_scripts, e.n_tt, e.n_evs, e.end, e.errors))
    for i, ev in enumerate(e.evs):
        L.append("  EVS[%d] len=%d: %s" % (i, len(ev), hx(ev[:64]) + ("..." if len(ev) > 64 else "")))
        if len(ev) >= 12:
            for k in range(0, min(len(ev), 24), 12):
                L.append("      rec@%02x: %s" % (k, hx(ev[k:k + 12])))
    for i, (aux, sc) in enumerate(e.scripts):
        L.append("  SCRIPT[%d] aux=0x%04x len=%d: %s" % (i, aux, len(sc), hx(sc[:32])))
    for ti, t in enumerate(e.tts):
        L.append("  TT[%02d] @0x%04x op=0x%02x b1=0x%02x script=%d blob_len=%d keys=%d"
                 % (ti, t["off"], t["op"], t["b1"], t["script"], t["blob_len"], t["key_count"]))
        if t["blob"]:
            for k in range(0, len(t["blob"]), 16):
                L.append("      blob+%03x: %s" % (k, hx(t["blob"][k:k + 16])))
        for ji, key in enumerate(t["keys"]):
            d = key["data"]
            L.append("      KEY[%02d] @0x%04x len=%d t0=%d(0x%x) t1=%d(0x%x)"
                     % (ji, key["off"], key["len"], key["t0"], key["t0"], key["t1"], key["t1"]))
            for k in range(0, len(d), 16):
                L.append("        +%03x: %s" % (k, hx(d[k:k + 16])))
    return "\n".join(L)


def main(argv):
    sys.stdout.reconfigure(encoding="utf-8")
    cmd = argv[1] if len(argv) > 1 else "stats"
    a, res = load_entries()
    if cmd == "dump":
        ids = [int(x) for x in argv[2:]] or [10, 12]
        for eid in ids:
            _, dec, e = res[eid]
            txt = dump_entry(eid, dec, e)
            print(txt)
            p = os.path.join(OUT, "entry%02d.txt" % eid)
            with open(p, "w", encoding="utf-8", newline="\n") as f:
                f.write(txt + "\n")
            print("  -> wrote", p)
    elif cmd == "hex":
        eid = int(argv[2]) if len(argv) > 2 else 10
        _, dec, e = res[eid]
        print("decoded %d bytes" % len(dec))
        for k in range(0, len(dec), 16):
            print("%04x: %s" % (k, hx(dec[k:k + 16])))
    elif cmd == "stats":
        hist = collections.Counter()
        klen = collections.defaultdict(collections.Counter)
        blen = collections.defaultdict(collections.Counter)
        for eid, dec, e in res:
            if e is None:
                continue
            for t in e.tts:
                hist[t["op"]] += 1
                blen[t["op"]][t["blob_len"]] += 1
                for k in t["keys"]:
                    klen[t["op"]][k["len"]] += 1
        print("op hist:", " ".join("%02x:%d" % (k, hist[k]) for k in sorted(hist)))
        for op in sorted(hist):
            print("op 0x%02x: n=%d blob_len=%s" % (op, hist[op], dict(blen[op])))
            print("        key_len=%s" % dict(klen[op]))
    elif cmd == "list":
        for eid, dec, e in res:
            if e is None:
                print("%2d: (no data)" % eid)
                continue
            ops = collections.Counter(t["op"] for t in e.tts)
            print("%2d: dec=%-6d n_tt=%-3d n_evs=%-2d n_scripts=%-2d ops=%s"
                  % (eid, len(dec), e.n_tt, e.n_evs, e.n_scripts,
                     " ".join("%02x:%d" % (k, ops[k]) for k in sorted(ops))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
