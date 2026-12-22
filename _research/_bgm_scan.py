# -*- coding: utf-8 -*-
"""Scan EVT.BIN for op 0x13 (BGM) nodes/keys and summarize audio events.

Read-only on the game data and on the tool modules; writes only _bgm_scan.json.
"""
from __future__ import annotations

import json
import os
import sys

STUDIO = r"D:\DSHWorkplace\EVTStudio"
sys.path.insert(0, STUDIO)

from evt_format import EvtContainer  # noqa: E402
import evt_timeline as TL  # noqa: E402
from evt_assets import Dat, DatTables, Assets  # noqa: E402

USRDIR = r"E:\PPSSPP\魔法禁书目录系列\魔法禁书目录[苏帕尔莎汉化组]\UJS00329\UJS00329\PSP_GAME\USRDIR"
EVT = os.path.join(USRDIR, "EVT.BIN")
DAT = os.path.join(USRDIR, "DAT.BIN")
PSND = r"E:\PPSSPP\魔法禁书目录系列\魔禁PSP解包\PSPSND\PSPSND_mod_fixed.BIN"
BGM = r"E:\PPSSPP\魔法禁书目录系列\魔禁PSP解包\PSPBGM\PSPBGM.BIN"
AT3 = r"D:\DSHWorkplace\bgm_work\at3tool.exe"

U = TL.UNITS_PER_SEC

c = EvtContainer(EVT)
dat = Dat(DAT)
tables = DatTables(dat)

print("=== EVT container ===")
print("count:", c.count, "entries non-empty:", sum(1 for e in c.entries if e.dec))
print("extra @0x800 bytes:", len(c.extra))

print("\n=== 2File44 (DAT member 45) ===")
d44 = dat.member(45)
print("len:", len(d44), "table0 raw:", list(tables.evt_bgm_tbl), "table1 len:", len(tables.evt_cue_tbl))
print("slot -> bgmno -> bgm_name -> bgm_track info:")
for slot in range(len(tables.evt_bgm_tbl)):
    bgmno = tables.evt_bgm_tbl[slot]
    print("  idx %d -> bgmno %3d -> name=%r" % (slot, bgmno, tables.bgm_name(bgmno)))
print("idx -1 / idx 4 / idx 99:", tables.evt_bgm(-1), tables.evt_bgm(4), tables.evt_bgm(99))
print("\nall 40 bgm_names:")
for i, n in enumerate(tables.bgm_names):
    mark = "  <-- table0" if i in tables.evt_bgm_tbl else ""
    print("  %2d: %r%s" % (i, n, mark))

# ---------------------------------------------------------------- scan
op13_occ = []
op13_nodes = []
per_entry = []
all_audio_names = {}
op_totals = {}
keylen_by_op = {}
for eid in range(c.count):
    ent = c.entries[eid]
    if not ent.dec:
        per_entry.append({"eid": eid, "empty": True})
        continue
    prog = c.program(eid)
    ops = {}
    nkeys = 0
    audio = []
    cb = []
    for ti, node in enumerate(prog.nodes):
        ops[node.op] = ops.get(node.op, 0) + 1
        op_totals[node.op] = op_totals.get(node.op, 0) + 1
        for ki, k in enumerate(node.keys):
            nkeys += 1
            d = bytes(k.data)
            keylen_by_op.setdefault(node.op, set()).add(len(d))
            if node.op == 0x13:
                idx = int.from_bytes(d[8:10], "little", signed=True) if len(d) >= 10 else None
                bgmno = tables.evt_bgm(idx) if idx is not None else None
                name = tables.bgm_name(bgmno) if bgmno is not None else ""
                rec = {
                    "eid": eid, "tt": ti, "ki": ki,
                    "t0": k.t0, "t1": k.t1,
                    "t0_sec": round(k.t0 / U, 3), "t1_sec": round(k.t1 / U, 3),
                    "key_len": len(d), "key_hex": d.hex(),
                    "idx": idx, "bgmno": bgmno, "name": name,
                }
                op13_occ.append(rec)
                op13_nodes.append((eid, ti))
            if node.op == 0x14:
                idx = int.from_bytes(d[8:10], "little", signed=True) if len(d) >= 10 else None
                cue = tables.evt_voice_cue(idx) if idx is not None else None
                name = tables.cue_name(cue) if cue is not None else ""
                audio.append({
                    "tt": ti, "ki": ki, "t0": k.t0, "t1": k.t1,
                    "idx": idx, "cue": cue, "name": name,
                    "vol": d[10] if len(d) > 10 else None,
                    "pan": d[11] if len(d) > 11 else None,
                })
                all_audio_names[name] = all_audio_names.get(name, 0) + 1
            if node.op == 0x10:
                pl = [int.from_bytes(d[o:o + 2], "little", signed=True)
                      for o in range(0x0A, min(len(d), 0x1C), 2)]
                cb.append({"tt": ti, "ki": ki, "t0": k.t0, "t1": k.t1, "payload": pl})
    per_entry.append({
        "eid": eid, "nodes": len(prog.nodes), "keys": nkeys,
        "ops": {("0x%02x" % o): n for o, n in sorted(ops.items())},
        "n_audio": len(audio), "n_bgm": sum(1 for ti in op13_nodes if ti[0] == eid),
        "audio": audio, "callbacks": cb,
        "tmax": TL.prog_end(prog), "tmax_sec": round(TL.prog_end(prog) / U, 3),
    })

# extra program @0x800
x = c.extra_program()
extra13 = 0
extra_ops = {}
if x is not None:
    for node in x.nodes:
        extra_ops[node.op] = extra_ops.get(node.op, 0) + 1
        for k in node.keys:
            if node.op == 0x13:
                extra13 += 1

print("\n=== op totals across 63 entries ===")
for o in sorted(op_totals):
    print("  op 0x%02x %-24s nodes=%4d keylens=%s" % (
        o, TL.OP_NAMES.get(o, "?"), op_totals[o], sorted(keylen_by_op.get(o, []))))
print("extra program @0x800: ops=%s op13_keys=%d" % (
    {("0x%02x" % o): n for o, n in sorted(extra_ops.items())}, extra13))

print("\n=== op 0x13 (BGM) occurrences ===")
print("count:", len(op13_occ), "nodes:", len(op13_nodes), "extra:", extra13)
for r in op13_occ:
    print("  eid=%d tt=%d ki=%d %.3f-%.3f idx=%s bgmno=%s name=%r" % (
        r["eid"], r["tt"], r["ki"], r["t0_sec"], r["t1_sec"],
        r["idx"], r["bgmno"], r["name"]))

print("\n=== entry table (eid: nodes/keys, 0x14 audio count, 0x13 count, tmax, first audio names) ===")
for r in per_entry:
    if r.get("empty"):
        print("  eid %2d: EMPTY" % r["eid"])
        continue
    names = []
    for a in r["audio"]:
        if a["name"] and a["name"] not in names:
            names.append(a["name"])
    print("  eid %2d: nodes=%3d keys=%4d 0x14=%2d 0x13=%d tmax=%6.2fs  %s" % (
        r["eid"], r["nodes"], r["keys"], r["n_audio"], r["n_bgm"], r["tmax_sec"],
        ", ".join(names[:4]) + (" …(%d)" % len(names) if len(names) > 4 else "")))

print("\n=== audio-name prefixes (op0x14 cue names) ===")
pref = {}
for n, cnt in all_audio_names.items():
    p = n.split("_")[0] if n else "(empty)"
    pref[p] = pref.get(p, 0) + cnt
for p, cnt in sorted(pref.items(), key=lambda kv: -kv[1]):
    print("  %-10s %d" % (p, cnt))
print("any audio name starts with BGM_:", [n for n in all_audio_names if n.startswith("BGM_")])
print("any audio name contains FIN:", [n for n in all_audio_names if "FIN" in n][:20])
print("any audio name contains BGM:", [n for n in all_audio_names if "BGM" in n][:20])

# entry 10/11 detail
for eid in (10, 11):
    r = per_entry[eid]
    print("\n=== eid %d audio events (op0x14) ===" % eid)
    for a in r["audio"]:
        print("  tt=%2d ki=%d %.3f-%.3f idx=%3d cue=%4d vol=%s pan=%s name=%r" % (
            a["tt"], a["ki"], a["t0"] / U, a["t1"] / U, a["idx"], a["cue"],
            a["vol"], a["pan"], a["name"]))
    print("  callbacks:")
    for cb in r["callbacks"]:
        print("    tt=%2d ki=%d %.3f-%.3f payload=%s" % (
            cb["tt"], cb["ki"], cb["t0"] / U, cb["t1"] / U, cb["payload"]))

out = {
    "evt": EVT, "count": c.count,
    "evt_bgm_tbl": list(tables.evt_bgm_tbl),
    "bgm_names": list(tables.bgm_names),
    "op_totals": {("0x%02x" % o): n for o, n in sorted(op_totals.items())},
    "op13": op13_occ,
    "extra_op13": extra13,
    "per_entry": per_entry,
}
with open(os.path.join(STUDIO, "_research", "_bgm_scan.json"), "w", encoding="utf-8") as f:
    json.dump(out, f, ensure_ascii=False, indent=1)
print("\nwrote _bgm_scan.json")
