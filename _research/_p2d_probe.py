# -*- coding: utf-8 -*-
"""Probe EVT 2D-effect layer data (op0x0c/0x0d/0x0e) for eids of interest.

Uses evt_format/evt_timeline read-only. Prints active layers at requested times
and writes out/p2d_layers.json for the renderer.
"""
import sys, os, json, struct
sys.path.insert(0, r"D:\DSHWorkplace\EVTStudio")
import evt_format, evt_timeline as T

EVT = r"E:\PPSSPP\魔法禁书目录系列\魔法禁书目录[苏帕尔莎汉化组]\UJS00329\UJS00329\PSP_GAME\USRDIR\EVT.BIN"
OUT = os.path.join(os.path.dirname(__file__), "out")
os.makedirs(OUT, exist_ok=True)

cont = evt_format.load_evt(EVT)
print("EVT entries:", len(cont.entries))


def u16(b, o):
    return int.from_bytes(b[o:o + 2], "little")


def s16(b, o):
    return int.from_bytes(b[o:o + 2], "little", signed=True)


def u32(b, o):
    return int.from_bytes(b[o:o + 4], "little")


def f32(b, o):
    return struct.unpack_from("<f", b, o)[0]


def parse_evs_all(prog):
    """Return list of (kind, raw_id, resolved) for EVS[0] records."""
    out = []
    if not prog.evs:
        return out
    e0 = prog.evs[0]
    if len(e0) < 4:
        return out
    cnt = u32(e0, 0)
    for i in range(min(cnt, 64)):
        o = 4 + 12 * i
        if o + 12 > len(e0):
            break
        out.append((s16(e0, o), s16(e0, o + 2), u32(e0, o + 4), u32(e0, o + 8)))
    return out


# ---- 1. EVS inventory: all kind/id pairs and which eids reference 754 / 792 ----
print("\n=== EVS[0] inventory (kind, id) per eid for 2D ops ===")
from collections import defaultdict
inv = defaultdict(set)         # (kind,id) -> eids
refs754 = []
refs792 = []
for ei, ent in enumerate(cont.entries):
    try:
        prog = cont.program(ei)
    except Exception as e:
        print("  eid %d parse err %r" % (ei, e))
        continue
    evs = parse_evs_all(prog)
    for i, (kind, rid, a, b) in enumerate(evs):
        inv[(kind, rid)].add(ei)
    for ti, node in enumerate(prog.nodes):
        if node.op in (0x0c, 0x0d):
            rec = T.evs_record(prog, node)
            if rec:
                if rec[1] == 754:
                    refs754.append((ei, ti, "op%02x" % node.op, rec))
                if rec[1] == 792:
                    refs792.append((ei, ti, "op%02x" % node.op, rec))
print("distinct EVS (kind,id):")
for (kind, rid), eids in sorted(inv.items()):
    print("  kind=%d id=%-4d eids=%s" % (kind, rid, sorted(eids)))
print("754 refs by op:", len(refs754), "eids:", sorted(set(x[0] for x in refs754)))
print("  kinds:", sorted(set(x[3] for x in refs754)))
print("792 refs by op:", len(refs792), "eids:", sorted(set(x[0] for x in refs792)))
print("  kinds:", sorted(set(x[3] for x in refs792)))

# ---- 2. Raw EVS bytes for eid 12 tt1 (754) and tt3 (792) ----
prog = cont.program(12)
e0 = prog.evs[0]
print("\n=== eid 12 EVS[0] raw (%dB) ===" % len(e0))
print("  ", e0[:64].hex())
for ti, node in enumerate(prog.nodes):
    sc = prog.scripts[node.script][1] if node.script is not None and 0 <= node.script < len(prog.scripts) else b""
    print("  tt=%d op=0x%02x script=%s sc[:16]=%s rec=%s" % (
        ti, node.op, node.script, sc[:16].hex() if sc else "-", T.evs_record(prog, node)))


def node_layers(prog, t_units):
    """Return list of active layer dicts at time t for one program, in TT/node order."""
    layers = []
    # collect active 0x0c states and 0x0d draws
    states = []
    for ti, node in enumerate(prog.nodes):
        if node.op != 0x0c:
            continue
        for ki, key in enumerate(node.keys):
            d = bytes(key.data)
            if len(d) < 12:
                continue
            t0, t1 = u32(d, 0), u32(d, 4)
            if not (t0 <= t_units <= t1):
                continue
            st = T._tex2d_state(prog, node, d)
            rec = T.evs_record(prog, node)
            states.append({"tt": ti, "key": ki, "t0": t0, "t1": t1, "rect": st["rect"],
                           "st8": st["st8"], "frame": st["frame"], "type": st["t9"],
                           "tile_hi": st["tile_hi"], "rec": rec})
    for ti, node in enumerate(prog.nodes):
        if node.op != 0x0d:
            continue
        for ki, key in enumerate(node.keys):
            d = bytes(key.data)
            if len(d) < 28:
                continue
            t0, t1 = u32(d, 0), u32(d, 4)
            if not (t0 <= t_units <= t1):
                continue
            rec = T.evs_record(prog, node)
            pos = (f32(d, 4), f32(d, 8))
            angle = f32(d, 12)
            scale = (f32(d, 16), f32(d, 20))
            color = (d[24], d[25], d[26], d[27])
            # match state: same evs record, else last state with t0<=t
            cand = [s for s in states if s["rec"] == rec]
            if not cand:
                cand = [s for s in states if s["t0"] <= t0]
            st = cand[0] if cand else None
            layers.append({"tt": ti, "key": ki, "t0": t0, "t1": t1, "rec": rec,
                           "pos": pos, "angle": angle, "scale": scale, "color": color,
                           "rect": st["rect"] if st else None,
                           "st8": st["st8"] if st else 1,
                           "type": st["type"] if st else 0,
                           "tile_hi": st["tile_hi"] if st else 0,
                           "state_tt": st["tt"] if st else None})
    # fade events active
    fades = []
    for ti, node in enumerate(prog.nodes):
        if node.op != 0x0e:
            continue
        for ki, key in enumerate(node.keys):
            d = bytes(key.data)
            if len(d) < 12:
                continue
            t0, t1 = u32(d, 0), u32(d, 4)
            if not (t0 <= t_units <= t1):
                continue
            frm = u32(d, 8)
            to = u32(d, 12) if len(d) >= 16 else 0
            typ = d[16] if len(d) > 16 else 0
            fades.append({"tt": ti, "key": ki, "t0": t0, "t1": t1, "from": frm, "to": to, "type": typ})
    return layers, states, fades


CASES = [(10, 2.4), (10, 5.5), (12, 3.0), (14, 3.3), (18, 14.5), (34, 9.0), (38, 5.0)]
result = {}
for eid, sec in CASES:
    prog = cont.program(eid)
    t = int(round(sec * 1920))
    layers, states, fades = node_layers(prog, t)
    print("\n=== eid %d @ t=%.3fs (units %d) ===" % (eid, sec, t))
    print("  active 0x0c states:")
    for s in states:
        print("    tt=%-2d key=%d t=[%d,%d] rec=%s rect=%s st8=%d type=%s tile_hi=%s" % (
            s["tt"], s["key"], s["t0"], s["t1"], s["rec"], s["rect"], s["st8"], s["type"], s["tile_hi"]))
    print("  active 0x0d draws:")
    for L in layers:
        print("    tt=%-2d key=%d t=[%d,%d] rec=%s pos=(%.1f,%.1f) ang=%.4f scale=(%.3f,%.3f) color=%s rect=%s st8=%d type=%s" % (
            L["tt"], L["key"], L["t0"], L["t1"], L["rec"], L["pos"][0], L["pos"][1], L["angle"],
            L["scale"][0], L["scale"][1], L["color"], L["rect"], L["st8"], L["type"]))
    print("  active 0x0e fades:", fades)
    # all fades in this eid with windows (for context)
    allf = []
    for ti, node in enumerate(prog.nodes):
        if node.op == 0x0e:
            for ki, key in enumerate(node.keys):
                d = bytes(key.data)
                if len(d) >= 16:
                    allf.append((ti, ki, u32(d, 0), u32(d, 4), u32(d, 8), u32(d, 12), d[16] if len(d) > 16 else 0))
    if allf:
        print("  all 0x0e in eid:", [(a, b, "%.2f-%.2fs" % (c / 1920, e / 1920), "%08x" % f, "%08x" % g, h) for a, b, c, e, f, g, h in allf])
    result["%d@%.1f" % (eid, sec)] = {"eid": eid, "t": t, "layers": layers, "states": states, "fades": fades}

# all active layers per eid at all requested times
with open(os.path.join(OUT, "p2d_layers.json"), "w", encoding="utf-8") as f:
    json.dump(result, f, indent=1)
print("\nwrote", os.path.join(OUT, "p2d_layers.json"))
