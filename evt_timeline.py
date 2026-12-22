"""EVTStudio — EVT 时间轴语义层：op 表、时间换算、窗口/事件抽取。

时间单位（2026-12-15 标定，eboot-re/docs/18_evt_deep_dive.md §12.1）：
    1 tick = 1/1920 秒；32 tick = 1 帧@60Hz（帧步长 32，由 GU_Sub_117F14 每帧注入）。
    所有 key 的 t0/t1 都是 32 的倍数或 32k−1，可直接用 1920 换算成秒。
"""
from __future__ import annotations

from evt_format import EvtProgram, Node, Key

UNITS_PER_SEC = 1920.0
UNITS_PER_FRAME = 32
FPS = 60.0

# 引擎声像/音量模型（EBOOT SND_Sub_E500 @0x0880E500，2026-12-16 核对）：
#   op0x14 的 vol%/pan% → P4=vol%*10, P5=pan%*10；
#   音量 = clamp(((P4+P5)/2000) * cue[+0x0C], 0, 127)   # cue[+0x0C]=每 cue 音量刻度
#   声像 = clamp(((P5-P4)/1000) * 64 + 64, 0, 127)      # 0=全左 64=中 127=全右
#   只有 SE（cue.kind=0）走 E500；语音走 SND_PlayVoice(cue,0,0)，不传 vol/pan。
ENGINE_VOL_DIV = 200.0
ENGINE_PAN_DIV = 100.0
ENGINE_PAN_CENTER = 64.0
ENGINE_MAX = 127


def engine_vol_pan(vol_pct, pan_pct, cue_vol: int = 127):
    """EVT 百分比 (vol%, pan%) + cue 音量刻度 → 引擎 (音量 0..127, 声像 0..127)。"""
    v = ((float(vol_pct) + float(pan_pct)) / ENGINE_VOL_DIV) * float(cue_vol)
    v = 0.0 if v < 0.0 else (float(ENGINE_MAX) if v > ENGINE_MAX else v)
    p = ((float(pan_pct) - float(vol_pct)) / ENGINE_PAN_DIV) * 64.0 + ENGINE_PAN_CENTER
    p = 0.0 if p < 0.0 else (float(ENGINE_MAX) if p > ENGINE_MAX else p)
    return int(round(v)), int(round(p))

# op -> 中文名（eboot-re/docs/13_evt_bytecode.md §13.3 / 18_evt_deep_dive.md §8）
OP_NAMES = {
    0x01: "时间轴跳帧",
    0x02: "采样入队",
    0x03: "相机参数插值",
    0x04: "空操作",
    0x05: "相机锚点 A",
    0x06: "相机锚点 B",
    0x07: "PWM 特效模型",
    0x08: "轨迹对象(全参数)",
    0x09: "轨迹对象(距离/时间)",
    0x0A: "粒子/群体",
    0x0B: "粒子特效 PTC",
    0x0C: "2D 特效状态",
    0x0D: "2D 特效绘制",
    0x0E: "全屏 fade",
    0x0F: "画面参数",
    0x10: "宿主回调",
    0x11: "时间步进",
    0x12: "条件跳转",
    0x13: "外部命令 0/1 (BGM)",
    0x14: "外部命令 2/3 (语音/SE)",
    0x15: "采样入队(21)",
    0x16: "无行为(22)",
    0x17: "VCE 视频加载",
    0x18: "无行为(24)",
}

# 分类 → 时间线配色（tkinter 颜色）
KINDS = {
    "audio": "#e08a00",      # op 0x13/0x14 语音/SE/BGM
    "ptc": "#c05a00",        # op 0x0b 粒子（PTC）
    "fade": "#333333",       # op 0x0e
    "fx2d": "#2e8b57",       # op 0x0c/0x0d
    "pwm": "#4a8f3c",        # op 0x07
    "obj": "#3b6fd8",        # op 0x08/0x09/0x0a
    "cam": "#8a63d2",        # op 0x05/0x06/0x03
    "callback": "#c83232",   # op 0x10
    "misc": "#7a7a7a",       # 其它
}

_KIND_OF_OP = {
    0x03: "cam", 0x05: "cam", 0x06: "cam",
    0x07: "pwm", 0x08: "obj", 0x09: "obj", 0x0A: "obj",
    0x0B: "ptc", 0x0C: "fx2d", 0x0D: "fx2d",
    0x0E: "fade", 0x10: "callback",
    0x13: "audio", 0x14: "audio",
}


def op_kind(op: int) -> str:
    return _KIND_OF_OP.get(op, "misc")


def op_color(op: int) -> str:
    return KINDS[op_kind(op)]


def units_to_sec(u: int) -> float:
    return u / UNITS_PER_SEC


def sec_to_units(s: float) -> int:
    return int(round(s * UNITS_PER_SEC))


def fmt_sec(u: int) -> str:
    return "%.3fs" % units_to_sec(u)


def node_end(node: Node) -> int:
    """节点所有 key 的最大 t1（无 key 返回 0）。"""
    return max((k.t1 for k in node.keys), default=0)


def prog_end(prog: EvtProgram) -> int:
    """时间轴自然结束点 = 所有节点 key 的最大 t1（tick）。"""
    return max((node_end(n) for n in prog.nodes), default=0)


def auto_end_units(prog: EvtProgram) -> int:
    """自动计算的结束时间：max t1 + 1（含最后一帧）。"""
    return max(1, prog_end(prog) + 1)


def _s16(b: bytes, o: int) -> int:
    return int.from_bytes(b[o:o + 2], "little", signed=True)


def _u16(b: bytes, o: int) -> int:
    return int.from_bytes(b[o:o + 2], "little", signed=False)


def _u32(b: bytes, o: int) -> int:
    return int.from_bytes(b[o:o + 4], "little", signed=False)


def _f32(b: bytes, o: int) -> float:
    import struct
    return struct.unpack_from("<f", b, o)[0]


def _tex2d_state(prog, node, d: bytes):
    """2D 特效公共解析：script 状态块 → st8 / 帧表 rect / key 帧号。

    布局（texture_spec.md 实证）：
      script: +4 s16 = EVS[0] 资源记录号；+8 s16 = st8 (=1 时 quad 以 pos 为中心，
              否则 pos 为左上角)；+0x0a 起每 8 字节一帧 (u, v, w, h) 四段 s16。
      key:    +9 s8 = type(1/2)；+10 s8 = 帧号；+11 s8 = tile_hi。
    返回 dict(script=script号, st8, frame, t9, tile_hi, rect)；无 script 时相应为 None。
    """
    out = {"script": None, "st8": 1, "frame": None, "t9": None,
           "tile_hi": None, "rect": None}
    if prog is None or node.script is None:
        return out
    if node.script < 0 or node.script >= len(prog.scripts):
        return out
    sc = prog.scripts[node.script][1]
    out["script"] = node.script
    if len(sc) >= 10:
        out["st8"] = _s16(sc, 8)
    frame = d[10] if len(d) > 10 else 0
    out["frame"] = frame
    out["t9"] = d[9] if len(d) > 9 else 0
    out["tile_hi"] = d[11] if len(d) > 11 else 0
    o = 0x0A + 8 * frame
    if len(sc) >= o + 8:
        out["rect"] = (_s16(sc, o), _s16(sc, o + 2), _s16(sc, o + 4), _s16(sc, o + 6))
    return out


class EvtEvent:
    """一条时间窗事件（= 某 TT 节点的某个 key）。"""

    __slots__ = ("tt", "op", "kind", "t0", "t1", "key_index", "node", "key",
                 "text", "title", "audio", "fade", "callback", "fx")

    def __init__(self, tt, op, t0, t1, key_index, node, key):
        self.tt = tt
        self.op = op
        self.kind = op_kind(op)
        self.t0 = t0
        self.t1 = t1
        self.key_index = key_index
        self.node = node
        self.key = key
        self.text = ""
        self.title = OP_NAMES.get(op, "op=0x%02x" % op)
        self.audio = None      # {"kind": "cue"/"bgm", "idx": int, "cue": int|None, "vol":int, "pan":int, "name":str}
        self.fade = None       # {"from": argb, "to": argb}
        self.callback = None   # {"index": int, "hint": ...}
        self.fx = None         # {"kind": "texture"/"ptc"/"model", "grp": int, "id": int}

    def sec(self):
        return units_to_sec(self.t0), units_to_sec(self.t1)

    def __repr__(self):
        return "<EvtEvent tt=%d op=0x%02x %.3f-%.3f %s>" % (
            self.tt, self.op, units_to_sec(self.t0), units_to_sec(self.t1), self.text)


EVS_KIND_MODEL = 3       # 模型/特效（op 0x07/0x08/0x09 → MDL_LoadByKindNo）
EVS_KIND_TEXTURE = 6     # 贴图（op 0x0c/0x0d → GRP.BIN[id]）
EVS_KIND_PTC = 8         # 粒子（op 0x0b → PTC_AllocParticleData）


def evs_record(prog: EvtProgram, node: Node):
    """取节点 script+4 指向的 EVS[0] 资源记录 → (kind, id)；无/越界返回 None。

    布局（op_spec.md / texture_spec.md 实证）：
        EVS[0]: +0 u32 count；记录 r 在 +4+12r = {s16 kind, s16 id, u32, u32}。
        node.script 指向 script 块；script+4 (s16) = 记录序号。
    """
    if prog is None or not prog.evs:
        return None
    if node.script is None or node.script < 0 or node.script >= len(prog.scripts):
        return None
    sc = prog.scripts[node.script][1]
    if len(sc) < 6:
        return None
    ri = _s16(sc, 4)
    evs0 = prog.evs[0]
    if ri < 0 or len(evs0) < 4:
        return None
    count = _u32(evs0, 0)
    if ri >= count:
        return None
    off = 4 + 12 * ri
    if off + 4 > len(evs0):
        return None
    return _s16(evs0, off), _s16(evs0, off + 2)


def _describe_event(ev: EvtEvent, tables=None, prog=None):
    """按 op 解析 key 数据，写 ev.text / ev.audio / ev.fade / ev.callback。"""
    d = bytes(ev.key.data)
    op = ev.op
    rec = evs_record(prog, ev.node) if prog is not None else None
    if op == 0x14 and len(d) >= 12:
        idx = _s16(d, 8)
        vol = d[10]
        pan = d[11]
        cue = None
        name = ""
        if tables is not None:
            try:
                cue = tables.evt_voice_cue(idx)
            except Exception:
                cue = None
            if cue is not None:
                try:
                    name = tables.cue_name(cue)
                except Exception:
                    name = ""
        cue_vol = 127
        cue_is_se = False
        if cue is not None and tables is not None:
            try:
                if hasattr(tables, "cue"):
                    c = tables.cue(cue)
                else:
                    c = tables.tables.cue(cue)
                if c is not None:
                    cue_vol = int(c[5]) if len(c) > 5 else 127
                    cue_is_se = (int(c[1]) == 0)
            except Exception:
                pass
        eng_vol = eng_pan = None
        if cue_is_se:
            eng_vol, eng_pan = engine_vol_pan(vol, pan, cue_vol)
            gain = eng_vol / float(ENGINE_MAX)
        else:
            gain = max(0.0, min(2.0, float(vol) / 100.0))
            eng_pan = 64
        ev.audio = {"kind": "cue", "idx": idx, "cue": cue, "vol": vol, "pan": pan,
                    "name": name, "cue_vol": cue_vol, "cue_is_se": cue_is_se,
                    "gain": gain, "eng_vol": eng_vol, "eng_pan": eng_pan}
        if cue_is_se:
            ev.text = "语音/SE  idx=%d → cue=%s%s  vol=%d pan=%d → 引擎 音量=%d 声像=%d" % (
                idx, ("%d" % cue) if cue is not None else "?",
                (" [" + name + "]") if name else "", vol, pan, eng_vol, eng_pan)
        else:
            ev.text = "语音/SE  idx=%d → cue=%s%s  vol=%d pan=%d (语音不传声像)" % (
                idx, ("%d" % cue) if cue is not None else "?",
                (" [" + name + "]") if name else "", vol, pan)
    elif op == 0x13 and len(d) >= 10:
        idx = _s16(d, 8)
        bgmno = None
        name = ""
        if tables is not None:
            try:
                bgmno = tables.evt_bgm(idx)
            except Exception:
                bgmno = None
            if bgmno is not None:
                try:
                    name = tables.bgm_name(bgmno)
                except Exception:
                    name = ""
        ev.audio = {"kind": "bgm", "idx": idx, "bgmno": bgmno, "name": name}
        ev.text = "BGM  idx=%d → bgmno=%s%s" % (
            idx, bgmno if bgmno is not None else "?", (" [" + name + "]") if name else "")
    elif op == 0x0E and len(d) >= 17:
        a = _u32(d, 8)
        b = _u32(d, 12)
        c = _u32(d, 16) if len(d) >= 20 else d[16]
        ftype = d[16] & 0xFF   # preview2d_spec §9.1: type = u8@16 (0/1 alpha, 2 add)
        ev.fade = {"from": a, "to": b, "extra": c, "type": ftype}
        ev.text = "fade  ARGB 0x%08X → 0x%08X  type=%d" % (a, b, ftype)
    elif op == 0x0B and len(d) >= 12:
        if rec is not None and rec[0] == EVS_KIND_PTC:
            ev.fx = {"kind": "ptc", "id": rec[1]}
            ev.text = "粒子特效 PTC id=%d (key %d 字节)" % (rec[1], len(d))
        else:
            ev.text = "粒子特效 PTC (EVS %s, key %d 字节)" % (
                ("kind=%d,id=%d" % rec) if rec else "未引用", len(d))
    elif op == 0x10 and len(d) >= 12:
        cb_index = _u16(d, 8)
        ev.callback = {"index": cb_index}
        ev.text = "宿主回调  index=%d" % cb_index
    elif op == 0x0C and len(d) >= 12:
        st = _tex2d_state(prog, ev.node, d)
        grp = rec[1] if (rec is not None and rec[0] == EVS_KIND_TEXTURE) else None
        ev.fx = {"kind": "texture", "role": "state", "grp": grp,
                 "evs_rec": rec, "script": st["script"], "st8": st["st8"],
                 "frame": st["frame"], "t9": st["t9"], "tile_hi": st["tile_hi"],
                 "rect": st["rect"]}
        if grp is not None:
            ev.text = "2D 特效状态 贴图 GRP#%d rect=%s frame=%d type=%d" % (
                grp, st["rect"], st["frame"] or 0, st["t9"] or 0)
        else:
            ev.text = "2D 特效状态 无贴图(叠加层) rect=%s type=%d" % (
                st["rect"], st["t9"] or 0)
    elif op == 0x0D and len(d) >= 12:
        st = _tex2d_state(prog, ev.node, d)
        grp = rec[1] if (rec is not None and rec[0] == EVS_KIND_TEXTURE) else None
        # op0x0d 运行时只读 node.blob（28 B，op_spec §3.5/§3.6）：
        #   +0 u16 mask(0x1212) | +4 f32 x | +8 f32 y | +12 f32 angle
        #   +16 f32 sx | +20 f32 sy | +24 RGBA(4B；RGB 随 script+4>=0 归一化)
        # 绘制几何：halfw=rect.w>>1, halfh=rect.h>>1；quad=(±halfw*sx, ±halfh*sy)
        # 旋转 angle 后平移 (x,y)；st8=1 时 (x,y) 为 quad 中心，否则 pos 为左上角。
        blob = bytes(ev.node.blob or b"")
        pos = (0.0, 0.0)
        angle = 0.0
        scale = (1.0, 1.0)
        color = (255, 255, 255, 255)
        src_b = blob if len(blob) >= 28 else d
        try:
            if len(src_b) >= 28:
                pos = (_f32(src_b, 4), _f32(src_b, 8))
                angle = _f32(src_b, 12)
                scale = (_f32(src_b, 16), _f32(src_b, 20))
                color = (src_b[24], src_b[25], src_b[26], src_b[27])
        except Exception:
            pass
        ev.fx = {"kind": "texture", "role": "draw", "grp": grp,
                 "evs_rec": rec, "script": st["script"], "st8": st["st8"],
                 "frame": st["frame"], "t9": st["t9"], "tile_hi": st["tile_hi"],
                 "rect": st["rect"], "pos": pos, "angle": angle,
                 "scale": scale, "color": color, "blob": blob}
        if grp is not None:
            ev.text = "2D 特效绘制 贴图 GRP#%d rect=%s pos=(%.0f,%.0f) scale=(%.2f,%.2f) color=(%d,%d,%d,%d)" % (
                grp, st["rect"], pos[0], pos[1], scale[0], scale[1],
                color[0], color[1], color[2], color[3])
        else:
            ev.text = "2D 特效绘制 无贴图(叠加层) rect=%s pos=(%.0f,%.0f) scale=(%.2f,%.2f) color=(%d,%d,%d,%d)" % (
                st["rect"], pos[0], pos[1], scale[0], scale[1],
                color[0], color[1], color[2], color[3])
    elif op == 0x07:
        if rec is not None and rec[0] == EVS_KIND_MODEL:
            ev.fx = {"kind": "model", "id": rec[1]}
            ev.text = "PWM 特效 模型/特效 id=%d (key %d 字节)" % (rec[1], len(d))
        else:
            ev.text = "PWM 特效 (key %d 字节)" % len(d)
    elif op in (0x08, 0x09, 0x0A):
        if rec is not None and rec[0] == EVS_KIND_MODEL:
            ev.fx = {"kind": "model", "id": rec[1]}
            ev.text = ev.title + " 模型/特效 id=%d (key %d 字节)" % (rec[1], len(d))
        else:
            ev.text = ev.title + " (key %d 字节)" % len(d)
    elif op in (0x05, 0x06):
        ev.text = ev.title
    else:
        ev.text = ev.title


def extract_events(prog: EvtProgram, tables=None) -> list[EvtEvent]:
    """把程序所有 TT 节点的 key 展开为事件列表（按 t0, tt 排序）。"""
    out: list[EvtEvent] = []
    for ti, node in enumerate(prog.nodes):
        for ki, k in enumerate(node.keys):
            d = bytes(k.data)
            ev = EvtEvent(ti, node.op, k.t0, k.t1, ki, node, k)
            _describe_event(ev, tables, prog)
            out.append(ev)
    # 0x0d 绘制与 0x0c 状态成对（同 script）：UV 矩形/贴图/st8/帧号来自 0x0c 事件。
    # 运行时 op0x0d 只读全局 2D 状态（由 0x0c 写入）+ 自己的 blob（op_spec §3.6）。
    states = {}
    for e in out:
        if e.op == 0x0C and e.fx and e.fx.get("role") == "state":
            states.setdefault(e.fx.get("script"), e)
    for e in out:
        if e.op != 0x0D or not e.fx or e.fx.get("role") != "draw":
            continue
        st = states.get(e.fx.get("script"))
        if st is None:
            continue
        for key in ("rect", "st8", "frame", "t9", "tile_hi", "grp"):
            v = st.fx.get(key)
            if v is not None:
                e.fx[key] = v
        pos, sc, col = e.fx.get("pos"), e.fx.get("scale"), e.fx.get("color")
        try:
            if e.fx.get("grp") is not None:
                e.text = ("2D 特效绘制 贴图 GRP#%d rect=%s pos=(%.0f,%.0f) "
                          "angle=%.2f scale=(%.2f,%.2f) color=(%d,%d,%d,%d)") % (
                    e.fx["grp"], e.fx.get("rect"), pos[0], pos[1],
                    e.fx.get("angle", 0.0), sc[0], sc[1],
                    col[0], col[1], col[2], col[3])
            else:
                e.text = ("2D 特效绘制 无贴图(叠加层) rect=%s pos=(%.0f,%.0f) "
                          "angle=%.2f scale=(%.2f,%.2f) color=(%d,%d,%d,%d)") % (
                    e.fx.get("rect"), pos[0], pos[1],
                    e.fx.get("angle", 0.0), sc[0], sc[1],
                    col[0], col[1], col[2], col[3])
        except Exception:
            pass
    out.sort(key=lambda e: (e.t0, e.tt, e.key_index))
    return out


def events_active(events, t: int) -> list[EvtEvent]:
    """t 时刻（tick）窗口命中的事件（t0 <= t <= t1）。"""
    return [e for e in events if e.t0 <= t <= e.t1]


def events_covering(events, t: int) -> list[EvtEvent]:
    """t 时刻处于"插值中"的事件（同一 key 内 t0 < t < t1）。"""
    return [e for e in events if e.t0 < t < e.t1]


def audio_starts(events, t: int) -> list[EvtEvent]:
    """t 时刻应当开始播放的音频事件：窗口起点恰在 t，或 t 首次落入窗口。"""
    return [e for e in events if e.audio and e.t0 <= t <= e.t1 and t == e.t0]


def timeline_rows(prog: EvtProgram) -> list[dict]:
    """给时间线画布用的行信息：每行一个 TT 节点。"""
    rows = []
    for ti, node in enumerate(prog.nodes):
        rows.append({
            "tt": ti,
            "op": node.op,
            "name": OP_NAMES.get(node.op, "op=0x%02x" % node.op),
            "color": op_color(node.op),
            "keys": [(k.t0, k.t1) for k in node.keys],
            "end": node_end(node),
        })
    return rows
