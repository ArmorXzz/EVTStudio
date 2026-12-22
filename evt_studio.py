#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""EVTStudio — 魔禁 PSP EVT 时间轴预览器 / 编辑器（tkinter GUI）。

用法：
    python evt_studio.py                 # 启动 GUI（文件 → 打开 EVT.BIN…）
    python evt_studio.py --evt EVT.BIN   # 启动并直接打开
    python evt_studio.py --selftest      # 无窗口自检（时间线/资产/编辑往返）

资产文件全部由用户导入（本工具不内置任何资产数据），路径保存在同目录的
evtstudio_settings.json 里；打开 EVT.BIN 时会自动探测同目录下的
DAT.BIN / PSPSND.BIN / PSPBGM.BIN / GRP.BIN，也可在「资产设置」里手动指定。

功能：
  * 左侧 EVT 条目列表（63 条 + 0x800 处索引外额外程序），显示时长/节点/事件数/类型提示
  * 时间线画布：顶部时间刻度 + 音频类型轨（♪ BGM / ♪ 语音 / ♪ 命中 SE / ♪ 角色 SE / ♪ 通用 SE / ♪ 其他，
    同类音频按时间窗智能分轨：重叠的音频各占一条子轨、不挤在同一条轨道）+ 每行一个 TT 节点；
    key 时间窗按 op 类型着色；支持 缩放(Ctrl+滚轮 / + - / 0)、平移(Shift+滚轮 / 横向滚动条)、
    拖动色块改时间窗、拖动空白/刻度刷选播放头、双击色块或刻度跳转、M 静音框
  * 播放：播放/暂停/停止/循环/速度(0.25x..4x)；音频走 waveOut 混音（后台解码预热）
  * 预览：2D 贴图多层合成（op0x0c 状态 + op0x0d 绘制 → EVS kind6 → GRP SHTXPS：
    裁剪 UV → 缩放 → 颜色/alpha → 旋转 → 按 st8 锚定 → 480×272 合成 → 缩放显示），
    再叠加全屏 fade；GRP#754(PSC6) 显示占位框；粒子/模型/PWM 显示统计
  * 音频轨：语音/SE（cue→DAT cue表→2File44→PSPSND 段/记录→PS-ADPCM）与 BGM
    （op0x13→2File44 table0→PSPBGM→at3tool（仅 op0x13；EVT 实际不含 BGM，BGM 由宿主播，
    可「♪ 试听宿主 BGM」试听 4 首））；可按轨/按节点/全局静音
  * 区间：开始时间可手动编辑或还原(0)，结束时间可自定义或「自动」(= 最后一帧)
  * 编辑：选中 key 修改 开始/结束 时间（60fps 帧对齐，也可直接拖动），还原单个/全部，保存 EVT.BIN
  * 字体：全局统一使用本机已安装的 OPPO Sans 4.0（缺失时自动回退，见 _apply_global_font）
"""
from __future__ import annotations

import argparse
import ctypes
import json
import math
import os
import queue
import sys
import tempfile
import threading
import time
import traceback
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from tkinter import font as tkfont

APP_DIR = os.path.dirname(os.path.abspath(__file__))
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)

# Make CLI text output (e.g. --help) safe on consoles / pipes that default to a
# legacy code page (Windows cp1252 / cp936, CI pipes): print UTF-8 with
# replacement instead of crashing with UnicodeEncodeError.
for _stream in (sys.stdout, sys.stderr):
    try:
        if _stream is not None and hasattr(_stream, "reconfigure"):
            _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

from evt_format import EvtContainer, EvtProgram  # noqa: E402
from evt_timeline import (  # noqa: E402
    OP_NAMES, UNITS_PER_SEC, auto_end_units, events_active, extract_events,
    op_color, prog_end, units_to_sec,
)
from evt_assets import Assets, autodetect  # noqa: E402
from evt_audio import AudioPlayer  # noqa: E402

try:  # Pillow：用于「2D 合成预览」渲染（可选；缺失时退回 fade 色块预览）
    from PIL import Image as _PILImage, ImageChops as _PILImageChops, ImageDraw as _PILDraw  # type: ignore
    from PIL import ImageTk as _PILImageTk  # type: ignore
except Exception:  # pragma: no cover
    _PILImage = None
    _PILImageChops = None
    _PILDraw = None
    _PILImageTk = None

SETTINGS_PATH = os.path.join(APP_DIR, "evtstudio_settings.json")
TEMP_AUDIO_DIR = os.path.join(tempfile.gettempdir(), "evtstudio_audio")
UNITS_PER_MS = UNITS_PER_SEC / 1000.0   # 1.92 tick / ms
# 全局界面字体：优先使用本机已安装的 OPPO Sans 4.0（按权重依次回退）
FONT_FAMILIES = (
    "OPPO Sans 4.0", "OPPO Sans 4.0 Medium", "OPPO Sans 4.0 SemiBold",
    "OPPO Sans 4.0 Light", "Microsoft YaHei UI", "Microsoft YaHei",
    "Segoe UI", "TkDefaultFont",
)
FONT_FAMILY = "OPPO Sans 4.0"
FONT_UI = (FONT_FAMILY, 9)
FONT_MONO = (FONT_FAMILY, 9)
FONT_SMALL = (FONT_FAMILY, 8)
BG = "#f5f5f2"
CANVAS_BG = "#fbfbf7"
SCREEN_W = 480          # PSP 屏幕尺寸（2D 特效坐标/UV 基准）
SCREEN_H = 272
PV_W = 300              # 预览画布显示尺寸（480×272 缩放）
PV_H = 170
HOST_BGM_DESC = {11: "战斗胜利结算 FINISH", 13: "战斗失败 BTLLOST",
                 12: "战斗胜利 BTLWON", 0: "标题/主菜单 TITLE"}


def _apply_global_font(root):
    """把整个 Tk 界面统一切换到本机可用的全局字体（优先 OPPO Sans 4.0）。

    覆盖三类：模块内 FONT_* 常量（所有显式 font= 的控件）、Tk 命名默认字体
    （菜单/标题/对话框/内置控件）、ttk 样式与 option 数据库（下拉框列表/菜单）。
    找不到候选字体时保持原样（Tk 自动回退），返回实际使用的字体族名或 None。
    """
    global FONT_FAMILY, FONT_UI, FONT_MONO, FONT_SMALL
    try:
        fams = set(tkfont.families(root))
    except Exception:
        fams = set()
    family = None
    for fam in FONT_FAMILIES:
        if fam in fams:
            family = fam
            break
    if not family:
        return None
    FONT_FAMILY = family
    FONT_UI = (family, 9)
    FONT_MONO = (family, 9)
    FONT_SMALL = (family, 8)
    for name in ("TkDefaultFont", "TkTextFont", "TkFixedFont", "TkMenuFont",
                 "TkHeadingFont", "TkCaptionFont", "TkSmallCaptionFont",
                 "TkIconFont", "TkTooltipFont"):
        try:
            tkfont.nametofont(name).configure(family=family)
        except Exception:
            pass
    try:
        root.option_add("*Font", (family, 9))
        root.option_add("*Menu.font", (family, 9))
        root.option_add("*TCombobox*Listbox.font", (family, 9))
    except Exception:
        pass
    try:
        ttk.Style(root).configure("TCombobox", font=(family, 9))
    except Exception:
        pass
    return family


def _float_in(s: str):
    try:
        return float(s.strip())
    except Exception:
        return None


# ---- 音频轨：类型分组（分类分轨）+ 同类智能分轨（重叠音频各占一条子轨）
AUDIO_TOP = 24
AUDIO_GRP_H = 18
AUDIO_LANE_H = 14
AUDIO_TYPE_ORDER = ("bgm", "voice", "hit", "char", "common", "misc")
AUDIO_TYPE_LABELS = {
    "bgm": "♪ BGM",
    "voice": "♪ 语音",
    "hit": "♪ 命中 SE",
    "char": "♪ 角色 SE",
    "common": "♪ 通用 SE",
    "misc": "♪ 其他",
}
AUDIO_TYPE_COLORS = {
    "bgm": "#2f7fd0",
    "voice": "#d9534f",
    "hit": "#e08a2e",
    "char": "#8e6fd0",
    "common": "#2e9e5b",
    "misc": "#7f8c8d",
}
AUDIO_TYPE_OUTLINES = {
    "bgm": "#1c4d7a",
    "voice": "#7a2a1e",
    "hit": "#7a4a12",
    "char": "#4a3577",
    "common": "#1c5c36",
    "misc": "#444444",
}
AUDIO_EMPTY_TEXT = {
    "bgm": "（本条目无 BGM 指令；EVT.BIN 全量 0 条——BGM 由战斗宿主播放，可用「♪ 试听宿主 BGM」）",
}
SE_CHAR_CODES = frozenset((
    "TOMA", "MIKO", "STYL", "KANZ", "ACEL", "MISA", "KURO",
    "TSUC", "SASH", "ORIA", "ITSU", "KAZA", "AQUA", "MUGI"))
CHAR_LABEL_ZH = {
    "TOMA": "上条", "MIKO": "美琴", "STYL": "ステイル", "KANZ": "神裂",
    "ACEL": "一方通行", "MISA": "御坂妹", "KURO": "白井黒子", "TSUC": "土御門",
    "SASH": "サーシャ", "ORIA": "オリアナ", "ITSU": "五和", "KAZA": "風斬",
    "AQUA": "アックア", "MUGI": "麦野",
}


def audio_type_of(ev) -> str:
    """把一个音频事件归入类型轨：bgm / voice / hit / char / common / misc。"""
    a = ev.audio or {}
    if a.get("kind") == "bgm":
        return "bgm"
    nm = (a.get("name") or "").upper()
    if nm.startswith("VCE_"):
        return "voice"
    if nm.startswith("SE_HIT_"):
        return "hit"
    if nm.startswith("SE_"):
        pfx = nm[3:].split("_")[0]
        if pfx in SE_CHAR_CODES:
            return "char"
        return "common"
    return "misc"


def _pack_audio_lanes(evs):
    """同类音频智能分轨：按 t0 排序后贪心放进“第一条已空闲”的子轨（重叠则另起子轨）。

    返回子轨列表（每条按时间升序）；子轨数 = 该类型时间窗的最大并发数（最少子轨）。
    """
    lanes = []
    last = []
    for e in sorted(evs, key=lambda x: (x.t0, x.t1)):
        for i, t1 in enumerate(last):
            if e.t0 > t1:
                lanes[i].append(e)
                last[i] = e.t1
                break
        else:
            lanes.append([e])
            last.append(e.t1)
    return lanes


def build_audio_layout(events):
    """把音频事件按类型分组、同类按时间窗分轨（供时间线绘制与命中测试）。

    返回 (layout, rows, node_top)：
      layout: [{type,label,color,outline,count,lanes:[[ev,...],...]}]，按 AUDIO_TYPE_ORDER 排列；
              BGM 轨恒存在（无事件时显示提示）；其余类型仅在有事件时出现。
      rows:   [{y0,y1,kind:'hdr'|'lane',type,gi,lane,evs:[...]}]，供绘制/命中测试。
      node_top: TT 节点区起始 y。
    """
    groups = {tid: [] for tid in AUDIO_TYPE_ORDER}
    for e in events:
        if e.audio:
            groups[audio_type_of(e)].append(e)
    layout = []
    rows = []
    y = AUDIO_TOP
    for tid in AUDIO_TYPE_ORDER:
        evs = groups[tid]
        if not evs and tid != "bgm":
            continue
        lanes = _pack_audio_lanes(evs) if evs else []
        label = AUDIO_TYPE_LABELS[tid]
        if tid == "char":
            codes = []
            for e in evs:
                pfx = (e.audio.get("name") or "").upper()[3:].split("_")[0]
                if pfx not in codes:
                    codes.append(pfx)
            if len(codes) == 1:
                label += "·" + CHAR_LABEL_ZH.get(codes[0], codes[0])
        gi = len(layout)
        layout.append({"type": tid, "label": label,
                       "color": AUDIO_TYPE_COLORS[tid],
                       "outline": AUDIO_TYPE_OUTLINES[tid],
                       "count": len(evs), "lanes": lanes})
        rows.append({"y0": y, "y1": y + AUDIO_GRP_H, "kind": "hdr",
                     "type": tid, "gi": gi, "lane": -1, "evs": []})
        y += AUDIO_GRP_H
        for li, lane in enumerate(lanes):
            rows.append({"y0": y, "y1": y + AUDIO_LANE_H, "kind": "lane",
                         "type": tid, "gi": gi, "lane": li, "evs": lane})
            y += AUDIO_LANE_H
    node_top = y + 4
    return layout, rows, node_top


class EntryInfo:
    __slots__ = ("index", "prog", "events", "label", "extra", "n_nodes")

    def __init__(self, index, prog, events, label, extra=False):
        self.index = index
        self.prog = prog
        self.events = events
        self.label = label
        self.extra = extra
        self.n_nodes = len(prog.nodes) if prog is not None else 0


def _entry_hint(events) -> str:
    names = [e.audio.get("name", "") for e in events if e.audio]
    for n in names:
        if "_FIN_" in n:
            return "角色 FIN 演出"
    for n in names:
        if "_CALL_" in n:
            return "通话语音"
    for n in names:
        if n.startswith("VCE_"):
            return "语音"
    for n in names:
        if n.startswith("BGM_"):
            return "BGM"
    for n in names:
        if n.startswith("SE_"):
            return "SE"
    return ""


def find_twin_groups(container) -> dict[int, list[int]]:
    """EVT 中成对存在的“同内容变体”条目（key 时间窗之外逐字节相同）。

    多个 EVT 条目成对存在（如角色 FIN 的左右机位变体：EVS 11/12 = entry 10/11，
    见 EBOOT `Tbl_210BB0_Callback_11` 事件 0xc：按 `Chara_Sub_5C868()` 的符号
    二选一执行 EVS 0xb / 0xc）。检测方式：把每条目的 key 时间窗 (t0/t1) 归零后
    比较整条 dec——因此已经只改过其中一个变体的文件也能识别。
    返回 {首条目: [所有条目...]}，只保留 ≥2 个的组。
    """
    groups: dict[bytes, list[int]] = {}
    for i in range(len(container.entries)):
        ent = container.entries[i]
        if not ent.dec:
            continue
        try:
            p = EvtProgram.parse(ent.dec)      # 独立对象，不改容器缓存
            for node in p.nodes:
                for k in node.keys:
                    k.t0 = 0
                    k.t1 = 0
            sig = p.pack()
        except Exception:
            sig = b"dec:" + ent.dec
        groups.setdefault(sig, []).append(i)
    return {m[0]: m for m in groups.values() if len(m) > 1}


def capture_entry_orig(program) -> dict[tuple[int, int], tuple[int, int]]:
    out = {}
    for tt, node in enumerate(program.nodes):
        for ki, k in enumerate(node.keys):
            out[(tt, ki)] = (k.t0, k.t1)
    return out


def sync_program_keys(src, dst) -> int:
    """把 src 的所有 key 时间窗（t0/t1）镜像到结构相同的 dst；返回改动数。"""
    n = 0
    for tt, snode in enumerate(src.nodes):
        if tt >= len(dst.nodes):
            break
        dnode = dst.nodes[tt]
        for ki, sk in enumerate(snode.keys):
            if ki >= len(dnode.keys):
                break
            dk = dnode.keys[ki]
            if dk.t0 != sk.t0:
                dk.t0 = sk.t0
                n += 1
            if dk.t1 != sk.t1:
                dk.t1 = sk.t1
                n += 1
    return n


class EvtStudioApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.font_family = _apply_global_font(self)
        self.title("EVTStudio — EVT 时间轴预览/编辑器")
        self.geometry("1380x880")
        self.minsize(1100, 700)
        self.configure(bg=BG)
        try:
            if os.name == "nt":
                self.state("zoomed") if False else None
        except Exception:
            pass
        self.settings = self._load_settings()
        # ---- 数据状态
        self.container: EvtContainer | None = None
        self.entries: list[EntryInfo] = []
        self.entry_row: int | None = None
        self.entry_index: int | None = None     # -1 = 0x800 extra
        self.prog = None
        self.events = []
        self.orig: dict[tuple[int, int], tuple[int, int]] = {}
        # 同内容变体条目（如 FIN 的 EVS 11/12 = EVT 10/11），编辑时联动同步
        self.twin_of: dict[int, list[int]] = {}
        self.entry_orig: dict[int, dict[tuple[int, int], tuple[int, int]]] = {}
        self.sel_key: tuple[int, int] | None = None
        self.total_units = 1
        self.start_units = 0
        self.end_units = 1
        self._end_auto = True
        # ---- 播放状态
        self.t = 0.0
        self.playing = False
        self._t_base = 0.0
        self._wall0 = 0.0
        self._speed = 1.0
        self._tick_after = None
        # ---- 音频
        self.assets = Assets()
        self.assets_loaded = False
        self.player = AudioPlayer()
        self._active_audio: dict[tuple[int, int], object] = {}
        self._slots: dict[tuple[int, int], list[str]] = {}
        self._cue_wav_cache: dict[tuple[int, int, int], str] = {}
        self._audio_note = ""
        # ---- 异步预加载：VAG 解码 / at3tool / 贴图放后台线程，播放线程只做混音
        self._preload_q: "queue.Queue" = queue.Queue()
        self._preload_gen = 0
        self._preload_cues: set[int] = set()
        self._preload_bgms: set[int] = set()
        self._preload_texs: set[int] = set()
        self._cue_ready: set[int] = set()
        self._bgm_ready: dict[int, str | None] = {}
        self._tex_ready: set[int] = set()
        for _i in range(2):
            threading.Thread(target=self._preload_worker,
                             name="evt-preload-%d" % _i, daemon=True).start()
        self._ev_sig = None
        self._smoke = False
        self._tex_img = None
        self._tex_item = None
        self._tex_info = None
        self._tex_shown = None
        # ---- 时间线视图 / 交互 / 静音（v1.2）
        self._zoom = 1.0            # 1.0 = 适应窗口；>1 放大
        self._view_x = 0.0          # 水平滚动偏移（像素，相对内容起点）
        self._fit_w = 900.0
        self._tl_w = 900.0
        self._scale = 1.0           # 像素 / tick
        self._drag = None           # 当前拖动状态 dict
        self._hover_cursor = ""
        self._muted_lanes: set[str] = set()   # 静音的类型轨：bgm/voice/hit/char/common/misc
        self._muted_tts: set[int] = set()
        self._mute_all = False
        self._audio_bar_items: dict[tuple[int, int], int] = {}
        self._m_box_items: dict[tuple[str, object], int] = {}
        self._pv_item = None
        self._pv_sig = None
        self._pv_img = None
        self._tick_stats: list[float] = []
        self._audition_slot: str | None = None
        self._pv_layer_sig = None
        self._pv_base = None
        self._2d_cache: dict = {}
        self._grp_pil_cache: dict = {}
        self._tex_rgba: dict = {}
        # ---- 画布几何
        self._ruler_h = 24
        self._audio_top = AUDIO_TOP
        self._grp_h = AUDIO_GRP_H
        self._lane_h = AUDIO_LANE_H
        self._node_top = 60         # 由 _ensure_audio_layout() 按音频轨布局动态计算
        self._audio_layout: list[dict] = []
        self._audio_rows: list[dict] = []
        self._audio_layout_src = None
        self._row_h = 22
        self._left = 172
        self._bar_items: dict[tuple[int, int], int] = {}
        self._ph_items: list[int] = []
        self._range_items: list[int] = []
        self._after_redraw = None
        # ---- 构建界面
        self._build_ui()
        # 提高 Windows 定时器分辨率（默认 15.6ms 粒度会把 after(16) 拉成 ~31ms）
        self._timer_period = False
        try:
            ctypes.windll.winmm.timeBeginPeriod(1)
            self._timer_period = True
        except Exception:
            pass
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._bind_keys()
        self.after(80, self._startup)

    # ============================================================ 设置
    @staticmethod
    def _load_settings() -> dict:
        try:
            with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
                d = json.load(f)
            if isinstance(d, dict):
                return d
        except Exception:
            pass
        return {}

    def _save_settings(self):
        try:
            with open(SETTINGS_PATH, "w", encoding="utf-8") as f:
                json.dump(self.settings, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    # ============================================================ 界面
    def _build_ui(self):
        # ---- 顶部工具条
        tb = tk.Frame(self, bg=BG)
        tb.pack(side="top", fill="x", padx=6, pady=(6, 2))
        for text, cmd in (
            ("打开 EVT.BIN…", self._ask_open_evt),
            ("资产设置…", self._open_assets_dialog),
            ("重新加载资产", self._reload_assets_click),
            ("保存 EVT.BIN…", self.save_evt),
        ):
            tk.Button(tb, text=text, command=cmd, font=FONT_UI,
                      padx=8, pady=2).pack(side="left", padx=3)
        tk.Label(tb, text="  |  ", bg=BG, fg="#888").pack(side="left")
        tk.Label(tb, text="时间单位：1 帧@60Hz = 32 tick，1 秒 = 1920 tick",
                 bg=BG, fg="#666", font=FONT_SMALL).pack(side="left", padx=4)
        self.var_status = tk.StringVar(value="EVT: 未导入")
        tk.Label(tb, textvariable=self.var_status, bg=BG, fg="#333",
                 font=FONT_SMALL, anchor="e").pack(side="right", padx=4)

        # ---- 主区域
        main = tk.PanedWindow(self, orient="horizontal", bg=BG,
                              sashwidth=5, sashrelief="raised")
        main.pack(side="top", fill="both", expand=True, padx=6, pady=(2, 4))

        # 左：条目列表
        lf = tk.Frame(main, bg=BG)
        tk.Label(lf, text="EVT 条目（++ = 0x800 索引外程序）",
                 bg=BG, font=FONT_SMALL, anchor="w").pack(side="top", fill="x")
        lframe = tk.Frame(lf, bg=BG)
        lframe.pack(side="top", fill="both", expand=True)
        self.lb_entries = tk.Listbox(lframe, font=FONT_MONO, width=39,
                                     activestyle="none", exportselection=False,
                                     selectbackground="#cfe3ff",
                                     selectforeground="#000000")
        sb = tk.Scrollbar(lframe, command=self.lb_entries.yview)
        self.lb_entries.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.lb_entries.pack(side="left", fill="both", expand=True)
        self.lb_entries.bind("<<ListboxSelect>>", self._on_entry_select)
        main.add(lf, minsize=300, width=326)

        # 右：时间线 + 控制 + 预览/事件/编辑
        rf = tk.Frame(main, bg=BG)
        main.add(rf, minsize=700)

        # ---- 传输控制条
        tr = tk.Frame(rf, bg=BG)
        tr.pack(side="top", fill="x", pady=(0, 3))
        self.btn_play = tk.Button(tr, text="▶ 播放", font=FONT_UI, width=8,
                                  command=self._toggle_play, bg="#e8f0e0")
        self.btn_play.pack(side="left", padx=2)
        tk.Button(tr, text="⏹ 停止", font=FONT_UI, width=7,
                  command=self._stop_play).pack(side="left", padx=2)
        self.var_loop = tk.BooleanVar(value=True)
        tk.Checkbutton(tr, text="循环", variable=self.var_loop, bg=BG,
                       font=FONT_UI).pack(side="left", padx=(8, 2))
        tk.Label(tr, text="速度", bg=BG, font=FONT_UI).pack(side="left", padx=(8, 0))
        self.var_speed = tk.StringVar(value="1.0x")
        ttk.Combobox(tr, textvariable=self.var_speed, values=("0.25x", "0.5x", "1.0x", "2.0x", "4.0x"),
                     width=5, state="readonly", font=FONT_UI).pack(side="left", padx=2)
        self.var_speed.trace_add("write", self._on_speed_change)
        tk.Label(tr, text="  开始", bg=BG, font=FONT_UI).pack(side="left", padx=(10, 0))
        self.var_start = tk.StringVar(value="0.000")
        self.ed_start = tk.Entry(tr, textvariable=self.var_start, width=7, font=FONT_MONO)
        self.ed_start.pack(side="left", padx=2)
        self.ed_start.bind("<Return>", lambda e: self._apply_range_user())
        self.ed_start.bind("<FocusOut>", lambda e: self._apply_range_user())
        tk.Button(tr, text="还原", font=FONT_SMALL, command=self._reset_start,
                  padx=4).pack(side="left", padx=1)
        tk.Label(tr, text="结束", bg=BG, font=FONT_UI).pack(side="left", padx=(8, 0))
        self.var_end = tk.StringVar(value="0.000")
        self.ed_end = tk.Entry(tr, textvariable=self.var_end, width=7, font=FONT_MONO)
        self.ed_end.pack(side="left", padx=2)
        self.ed_end.bind("<Return>", lambda e: self._apply_range_user())
        self.ed_end.bind("<FocusOut>", lambda e: self._apply_range_user())
        tk.Button(tr, text="自动", font=FONT_SMALL, command=self._auto_end,
                  padx=4).pack(side="left", padx=1)
        self.lbl_range = tk.Label(tr, text="帧 0 – 0 / 0", bg=BG, fg="#555",
                                  font=FONT_SMALL)
        self.lbl_range.pack(side="left", padx=6)
        self.btn_mute_all = tk.Button(tr, text="M 全部静音", font=FONT_SMALL,
                                      command=self._mute_all_click, padx=5)
        self.btn_mute_all.pack(side="left", padx=(8, 2))
        self.mb_bgm = tk.Menubutton(tr, text="♪ 试听宿主 BGM ▾", font=FONT_SMALL,
                                    relief="raised", padx=4)
        m_bgm = tk.Menu(self.mb_bgm, tearoff=False)
        for n in (11, 13, 12, 0):
            m_bgm.add_command(
                label="BGM %d · %s" % (n, HOST_BGM_DESC.get(n, self.assets.bgm_name(n) or "?")),
                command=lambda k=n: self._audition_bgm(k))
        m_bgm.add_separator()
        m_bgm.add_command(label="停止试听", command=self._stop_audition)
        self.mb_bgm["menu"] = m_bgm
        self.mb_bgm.pack(side="left", padx=2)

        # ---- 时间线画布（垂直 + 水平滚动条）
        cf = tk.Frame(rf, bg=BG)
        cf.pack(side="top", fill="both", expand=True)
        self.canvas = tk.Canvas(cf, bg=CANVAS_BG, highlightthickness=1,
                                highlightbackground="#b8b8b8", height=300)
        vsb = tk.Scrollbar(cf, orient="vertical", command=self.canvas.yview)
        self.hsb = tk.Scrollbar(cf, orient="horizontal", command=self.canvas.xview)
        self.canvas.configure(yscrollcommand=vsb.set, xscrollcommand=self.hsb.set)
        vsb.pack(side="right", fill="y")
        self.hsb.pack(side="bottom", fill="x")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.canvas.bind("<Button-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_motion)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        self.canvas.bind("<Double-Button-1>", self._on_double)
        self.canvas.bind("<Motion>", self._on_hover)
        self.canvas.bind("<Configure>", self._on_canvas_configure)
        self.canvas.bind("<MouseWheel>", self._on_canvas_wheel)

        # ---- 时间信息行
        info = tk.Frame(rf, bg=BG)
        info.pack(side="top", fill="x", pady=(3, 1))
        self.lbl_pos = tk.Label(info, text="00.000 / 00.000 s    帧 0 / 0",
                                bg=BG, fg="#222", font=FONT_MONO, anchor="w")
        self.lbl_pos.pack(side="left")
        self.lbl_audio = tk.Label(info, text="发声: —", bg=BG, fg="#444",
                                  font=FONT_SMALL, anchor="e")
        self.lbl_audio.pack(side="right")

        # ---- 底部：事件列表 | 预览 | 编辑
        low = tk.PanedWindow(rf, orient="horizontal", bg=BG,
                             sashwidth=5, height=250)
        low.pack(side="top", fill="x", pady=(2, 0))

        ef = tk.Frame(low, bg=BG)
        tk.Label(ef, text="当前时间命中事件", bg=BG, font=FONT_SMALL,
                 anchor="w").pack(side="top", fill="x")
        eframe = tk.Frame(ef, bg=BG)
        eframe.pack(side="top", fill="both", expand=True)
        self.lb_events = tk.Listbox(eframe, font=FONT_MONO, height=8,
                                    activestyle="none", exportselection=False)
        esb = tk.Scrollbar(eframe, command=self.lb_events.yview)
        self.lb_events.configure(yscrollcommand=esb.set)
        esb.pack(side="right", fill="y")
        self.lb_events.pack(side="left", fill="both", expand=True)
        low.add(ef, minsize=300, width=336)

        pf = tk.Frame(low, bg=BG)
        tk.Label(pf, text="画面预览（2D 合成 + fade；480×272 → %d×%d）" % (PV_W, PV_H),
                 bg=BG, font=FONT_SMALL, anchor="w").pack(side="top", fill="x")
        self.pv = tk.Canvas(pf, width=PV_W, height=PV_H, bg="#151515",
                            highlightthickness=1, highlightbackground="#888")
        self.pv.pack(side="top", anchor="w")
        self.pv_rect = self.pv.create_rectangle(0, 0, PV_W, PV_H,
                                                fill="", outline="")
        self.pv_text = self.pv.create_text(PV_W // 2, PV_H // 2, text="",
                                           fill="#dddddd", font=FONT_UI)
        self.lbl_fade = tk.Label(pf, text="fade: —", bg=BG, fg="#444",
                                 font=FONT_SMALL, anchor="w", wraplength=340,
                                 justify="left")
        self.lbl_fade.pack(side="top", anchor="w", pady=(2, 0))
        self.lbl_fx = tk.Label(pf, text="", bg=BG, fg="#444", font=FONT_SMALL,
                               anchor="w", wraplength=322, justify="left")
        self.lbl_fx.pack(side="top", anchor="w")
        low.add(pf, minsize=330, width=338)

        xf = tk.Frame(low, bg=BG)
        tk.Label(xf, text="选中 key 的时间窗（60fps 帧对齐；单位：秒）",
                 bg=BG, font=FONT_SMALL, anchor="w").pack(side="top", fill="x")
        self.lbl_sel = tk.Label(xf, text="（在时间线上点击一个色块选择 key）",
                                bg=BG, fg="#333", font=FONT_SMALL, anchor="w",
                                justify="left", wraplength=340)
        self.lbl_sel.pack(side="top", anchor="w", pady=(1, 3))
        row = tk.Frame(xf, bg=BG)
        row.pack(side="top", anchor="w")
        tk.Label(row, text="开始", bg=BG, font=FONT_UI).pack(side="left")
        self.var_t0 = tk.StringVar(value="")
        self.ed_t0 = tk.Entry(row, textvariable=self.var_t0, width=8,
                              font=FONT_MONO)
        self.ed_t0.pack(side="left", padx=3)
        tk.Label(row, text="结束", bg=BG, font=FONT_UI).pack(side="left", padx=(8, 0))
        self.var_t1 = tk.StringVar(value="")
        self.ed_t1 = tk.Entry(row, textvariable=self.var_t1, width=8,
                              font=FONT_MONO)
        self.ed_t1.pack(side="left", padx=3)
        for text, cmd in (("应用", self._on_apply_key),
                          ("还原该键", self._on_revert_key),
                          ("还原全部", self._on_revert_all)):
            tk.Button(row, text=text, font=FONT_SMALL, command=cmd,
                      padx=6).pack(side="left", padx=2)
        self.var_sync_twins = tk.BooleanVar(value=True)
        twinrow = tk.Frame(xf, bg=BG)
        twinrow.pack(side="top", anchor="w", pady=(4, 0))
        self.chk_sync_twins = tk.Checkbutton(
            twinrow, text="同步同内容变体条目", variable=self.var_sync_twins,
            bg=BG, font=FONT_SMALL, activebackground=BG)
        self.chk_sync_twins.pack(side="left")
        self.lbl_twin = tk.Label(xf, text="", bg=BG, fg="#555", font=FONT_SMALL,
                                 anchor="w", justify="left", wraplength=344)
        self.lbl_twin.pack(side="top", anchor="w")
        self.lbl_edit_hint = tk.Label(
            xf, text="提示：空格 播放/暂停；←/→ 快退/进 0.5s（Shift 0.1s）；Home/End 跳开始/结束；PgUp/PgDn ±2s；"
                     "+/- 缩放，0 适配；Ctrl+滚轮 缩放，Shift+滚轮 平移；拖色块改时间窗（拖两端=改起止）；"
                     "拖刻度/空白=刷播放头；双击跳转；M 框=静音；修改后「应用」，再「保存 EVT.BIN…」。",
            bg=BG, fg="#777", font=FONT_SMALL, anchor="w", justify="left",
            wraplength=344)
        self.lbl_edit_hint.pack(side="top", anchor="w", pady=(4, 0))
        low.add(xf, minsize=350, width=386)

        # ---- 底部状态条
        self.var_msg = tk.StringVar(value="就绪：请先「打开 EVT.BIN…」并配置资产（资产设置…）")
        tk.Label(self, textvariable=self.var_msg, bg="#e6e6e0", fg="#222",
                 font=FONT_SMALL, anchor="w", padx=6,
                 relief="sunken").pack(side="bottom", fill="x")

    # ============================================================ 启动/键盘
    def _startup(self):
        evt = self.settings.get("evt", "")
        if evt and os.path.exists(evt):
            self._load_container(evt)
        else:
            self._msg("就绪：请先「打开 EVT.BIN…」并配置资产（资产设置…）；"
                      "资产文件不会随脚本附带，需要你自己提供。")
            self._update_status()

    def _bind_keys(self):
        self.bind("<space>", self._key_space)
        self.bind("<Left>", self._key_left)
        self.bind("<Right>", self._key_right)
        self.bind("<Home>", self._key_home)
        self.bind("<End>", self._key_end)
        self.bind("<Prior>", self._key_pgup)
        self.bind("<Next>", self._key_pgdn)
        self.bind("<KeyPress-plus>", lambda e: self._zoom_key(1.25))
        self.bind("<KeyPress-equal>", lambda e: self._zoom_key(1.25))
        self.bind("<KeyPress-minus>", lambda e: self._zoom_key(0.8))
        self.bind("<KeyPress-0>", lambda e: self._zoom_key(None))

    def _typing(self) -> bool:
        try:
            w = self.focus_get()
            return isinstance(w, (tk.Entry, tk.Spinbox, tk.Text))
        except Exception:
            return False

    def _key_space(self, event):
        if not self._typing():
            self._toggle_play()
            return "break"

    def _key_left(self, event):
        if self._typing() or not self.prog:
            return
        step = 0.1 if (event.state & 0x0001) else 0.5
        self._seek(self.t - step * UNITS_PER_SEC)
        return "break"

    def _key_right(self, event):
        if self._typing() or not self.prog:
            return
        step = 0.1 if (event.state & 0x0001) else 0.5
        self._seek(self.t + step * UNITS_PER_SEC)
        return "break"

    def _key_home(self, event):
        if self._typing() or not self.prog:
            return
        self._seek(float(self.start_units) if not (event.state & 0x0001) else 0.0)
        return "break"

    def _key_end(self, event):
        if self._typing() or not self.prog:
            return
        self._seek(float(self.end_units))
        return "break"

    def _key_pgup(self, event):
        if self._typing() or not self.prog:
            return
        self._seek(self.t - 2.0 * UNITS_PER_SEC)
        return "break"

    def _key_pgdn(self, event):
        if self._typing() or not self.prog:
            return
        self._seek(self.t + 2.0 * UNITS_PER_SEC)
        return "break"

    def _zoom_key(self, factor):
        if self._typing() or not self.prog:
            return
        if factor is None:
            self._fit_view()
        else:
            self._zoom_by(factor)

    def _reset_mutes(self):
        self._muted_lanes.clear()
        self._muted_tts.clear()
        self._mute_all = False
        try:
            self.btn_mute_all.config(text="M 全部静音", bg=BG)
        except Exception:
            pass

    # ============================================================ 状态/消息
    def _msg(self, s: str):
        self.var_msg.set(s)

    def _update_status(self):
        parts = []
        if self.container is None:
            parts.append("EVT: 未导入")
        else:
            parts.append("EVT: %s (%d 条)" % (
                os.path.basename(self.container.path or "?"), self.container.count))
        a = self.assets
        parts.append("资产: DAT%s PSPSND%s PSPBGM%s GRP%s at3%s" % tuple(
            "✓" if x else "✗" for x in (
                a.dat is not None, a.psnd is not None, a.bgm is not None,
                a.grp is not None, bool(a.at3tool and os.path.exists(a.at3tool)))))
        if a.errors:
            parts.append("资产错误: " + "; ".join(a.errors[:2]))
        self.var_status.set("  ".join(parts))

    # ============================================================ 打开/资产
    def _ask_open_evt(self):
        init = os.path.dirname(self.settings.get("evt", "")) or APP_DIR
        p = filedialog.askopenfilename(
            title="选择 EVT.BIN", initialdir=init,
            filetypes=[("EVT.BIN", "EVT.BIN;*.bin;*.BIN"), ("所有文件", "*.*")])
        if p:
            self._load_container(p)

    def _load_container(self, path: str):
        try:
            c = EvtContainer(path)
        except Exception as e:
            messagebox.showerror("EVT 加载失败", "%s\n\n%s" % (path, e))
            return
        self._stop_play()
        self.player.stop_all()
        self._active_audio.clear()
        self._slots.clear()
        self.container = c
        self.twin_of = find_twin_groups(c)
        self.entry_orig = {}
        for _i in range(len(c.entries)):
            _ent = c.entries[_i]
            if _ent.dec:
                try:
                    self.entry_orig[_i] = capture_entry_orig(c.program(_i))
                except Exception:
                    pass
        self.settings["evt"] = path
        hints = autodetect(path)
        for k in ("dat", "psnd", "bgm", "grp", "at3tool"):
            if not self.settings.get(k) and hints.get(k):
                self.settings[k] = hints[k]
        self._save_settings()
        self._load_assets()
        self._fill_entries()
        self._update_status()

    def _load_assets(self):
        a = Assets(
            evt_path=self.settings.get("evt", ""),
            dat_path=self.settings.get("dat", ""),
            psnd_path=self.settings.get("psnd", ""),
            bgm_path=self.settings.get("bgm", ""),
            grp_path=self.settings.get("grp", ""),
            at3tool=self.settings.get("at3tool", ""))
        a.load()
        self.assets = a
        self.assets_loaded = True
        self._cue_wav_cache.clear()
        self._active_audio.clear()
        self._slots.clear()
        self._reset_preload_state()

    def _reload_assets_click(self):
        self._load_assets()
        if self.container is not None:
            # 重新抽取事件（带名称），并刷新条目提示
            save_idx = self.entry_row
            self._fill_entries(select_row=save_idx if save_idx is not None else None)
        self._update_status()
        self._msg("资产已重新加载。")

    def _open_assets_dialog(self):
        dlg = tk.Toplevel(self)
        dlg.title("资产设置 — 导入 EVT 引用的外部资产")
        dlg.configure(bg=BG)
        dlg.transient(self)
        dlg.resizable(False, False)
        tk.Label(dlg, text="以下文件都需要你自己提供（脚本不自带任何资产内容）。\n"
                           "可只填部分文件；缺失时对应预览降级（无声/无名称）。",
                 bg=BG, font=FONT_SMALL, justify="left").pack(
            side="top", anchor="w", padx=10, pady=(8, 4))
        vars_ = {}
        rows = (
            ("evt", "EVT.BIN（必选，事件脚本）", "EVT.BIN", [("EVT.BIN", "EVT.BIN"), ("所有文件", "*.*")]),
            ("dat", "DAT.BIN（名称表/声音表）", "DAT.BIN", [("DAT.BIN", "DAT.BIN"), ("所有文件", "*.*")]),
            ("psnd", "PSPSND.BIN（音效/语音样本）", "PSPSND.BIN", [("PSPSND.BIN", "PSPSND*.BIN"), ("所有文件", "*.*")]),
            ("bgm", "PSPBGM.BIN（BGM 曲目）", "PSPBGM.BIN", [("PSPBGM.BIN", "PSPBGM.BIN"), ("所有文件", "*.*")]),
            ("grp", "GRP.BIN（贴图容器，可选）", "GRP.BIN", [("GRP.BIN", "GRP.BIN"), ("所有文件", "*.*")]),
            ("at3tool", "at3tool.exe（BGM 解码器，可选）", "at3tool.exe", [("at3tool", "at3tool.exe"), ("所有文件", "*.*")]),
        )
        for key, label, _name, ftypes in rows:
            f = tk.Frame(dlg, bg=BG)
            f.pack(side="top", fill="x", padx=10, pady=2)
            tk.Label(f, text=label, bg=BG, font=FONT_SMALL, width=34,
                     anchor="w").pack(side="left")
            var = tk.StringVar(value=self.settings.get(key, ""))
            vars_[key] = var
            tk.Entry(f, textvariable=var, width=64, font=FONT_MONO).pack(
                side="left", padx=3)

            def browse(k=key, v=var, ft=ftypes):
                p = filedialog.askopenfilename(title="选择文件", filetypes=ft)
                if p:
                    v.set(p)
            tk.Button(f, text="浏览…", font=FONT_SMALL,
                      command=browse).pack(side="left")

        def auto_fill():
            hints = autodetect(vars_["evt"].get() or None)
            for k, v in vars_.items():
                if hints.get(k):
                    v.set(hints[k])

        bf = tk.Frame(dlg, bg=BG)
        bf.pack(side="top", fill="x", padx=10, pady=8)
        tk.Button(bf, text="自动探测", font=FONT_UI, command=auto_fill).pack(
            side="left", padx=2)

        def ok():
            for k, v in vars_.items():
                self.settings[k] = v.get().strip()
            self._save_settings()
            dlg.destroy()
            evt = self.settings.get("evt", "")
            if evt and os.path.exists(evt) and (
                    self.container is None
                    or os.path.abspath(evt) != os.path.abspath(self.container.path or "")):
                self._load_container(evt)
            else:
                self._reload_assets_click()

        def cancel():
            dlg.destroy()

        tk.Button(bf, text="确定", font=FONT_UI, width=8,
                  command=ok).pack(side="right", padx=2)
        tk.Button(bf, text="取消", font=FONT_UI, width=8,
                  command=cancel).pack(side="right", padx=2)
        dlg.grab_set()

    # ============================================================ 异步预加载
    def _reset_preload_state(self):
        """资产/条目切换时作废旧预加载任务（后台线程跳过旧 generation）。"""
        self._preload_gen += 1
        self._preload_cues.clear()
        self._preload_bgms.clear()
        self._preload_texs.clear()
        self._cue_ready.clear()
        self._bgm_ready.clear()
        self._tex_ready.clear()
        self._tex_info = None
        self._tex_shown = None
        while True:
            try:
                self._preload_q.get_nowait()
            except queue.Empty:
                break
            try:
                self._preload_q.task_done()
            except Exception:
                pass

    def _preload_worker(self):
        """后台线程：解码 cue（PS-ADPCM→WAV）+ 预载混音片段 / BGM（at3tool）/ 贴图。"""
        while True:
            job = self._preload_q.get()
            if job is None:
                return
            gen, kind, payload = job
            try:
                if gen != self._preload_gen:
                    continue
                if kind == "cue":
                    cue = payload
                    try:
                        samples = self.assets.cue_audio(cue) if (
                            self.assets.dat is not None and
                            self.assets.psnd is not None) else []
                        for s in samples:
                            wav = self._ensure_cue_wav(s)
                            if wav:
                                self.player.preload(wav)
                    finally:
                        if gen == self._preload_gen:
                            self._cue_ready.add(cue)
                elif kind == "bgm":
                    bgmno = payload
                    wav = None
                    try:
                        wav = self.assets.bgm_wav(bgmno) if self.assets.bgm is not None else None
                        if wav:
                            self.player.preload(wav)
                    except Exception:
                        wav = None
                    if gen == self._preload_gen:
                        self._bgm_ready[bgmno] = wav
                elif kind == "tex":
                    tid = payload
                    try:
                        if self.assets.grp_textures is not None:
                            self.assets.grp_texture(int(tid), TEMP_AUDIO_DIR)
                    except Exception:
                        pass
                    if gen == self._preload_gen:
                        self._tex_ready.add(tid)
            except Exception:
                pass
            finally:
                try:
                    self._preload_q.task_done()
                except Exception:
                    pass

    def _enqueue_cue(self, cue: int):
        if cue in self._preload_cues:
            return
        self._preload_cues.add(cue)
        self._preload_q.put((self._preload_gen, "cue", cue))

    def _enqueue_bgm(self, bgmno: int):
        if bgmno in self._preload_bgms:
            return
        self._preload_bgms.add(bgmno)
        self._preload_q.put((self._preload_gen, "bgm", bgmno))

    def _preload_entry_assets(self):
        """选中条目后把该 EVT 用到的 cue / BGM / 贴图全部丢给后台线程预热。"""
        if self.prog is None:
            return
        gen = self._preload_gen
        for e in self.events:
            a = e.audio or {}
            if a.get("kind") == "cue" and a.get("cue") is not None:
                self._enqueue_cue(a["cue"])
            elif a.get("kind") == "bgm" and a.get("bgmno") is not None:
                self._enqueue_bgm(a["bgmno"])
            if e.op in (0x0C, 0x0D) and e.fx and e.fx.get("kind") == "texture" \
                    and e.fx.get("grp") is not None:
                tid = int(e.fx["grp"])
                if tid not in self._preload_texs:
                    self._preload_texs.add(tid)
                    self._preload_q.put((gen, "tex", tid))

    # ============================================================ 条目列表
    def _fill_entries(self, select_row: int | None = None):
        if self.container is None:
            return
        self._fill_summaries()
        self.lb_entries.delete(0, "end")
        for e in self.entries:
            self.lb_entries.insert("end", e.label)
        row = select_row
        if row is None or row < 0 or row >= len(self.entries) or \
                self.entries[row].prog is None:
            row = None
            for k, e in enumerate(self.entries):
                if e.prog is not None and not e.extra:
                    row = k
                    break
        if row is not None:
            self.lb_entries.selection_clear(0, "end")
            self.lb_entries.selection_set(row)
            self.lb_entries.see(row)
            self._select_entry(row)

    def _fill_summaries(self):
        c = self.container
        self.entries = []
        self._msg("正在解析 EVT 条目…")
        self.update_idletasks()
        for i in range(c.count):
            ent = c.entries[i]
            if not ent.dec:
                self.entries.append(EntryInfo(i, None, [], "%2d  (空)" % i))
                continue
            try:
                prog = c.program(i)
                events = extract_events(prog, self.assets)
                dur = auto_end_units(prog) / UNITS_PER_SEC
                hint = _entry_hint(events)
                _tw = self.twin_of.get(i)
                if _tw:
                    hint = (hint + "  ⇄" + "/".join(str(t) for t in _tw)).strip()
                label = "%2d  %6.2fs  %2d节点 %4d事件  %s" % (
                    i, dur, len(prog.nodes), len(events), hint)
                self.entries.append(EntryInfo(i, prog, events, label))
            except Exception as e:
                self.entries.append(EntryInfo(
                    i, None, [], "%2d  (解析失败: %s)" % (i, str(e)[:24])))
        if c.extra:
            try:
                ep = c.extra_program()
                if ep is not None:
                    evs = extract_events(ep, self.assets)
                    dur = auto_end_units(ep) / UNITS_PER_SEC
                    label = "++  extra@0x800  %5.2fs  %2d节点 %4d事件  %s" % (
                        dur, len(ep.nodes), len(evs), _entry_hint(evs))
                    self.entries.append(EntryInfo(-1, ep, evs, label, extra=True))
            except Exception:
                pass

    def _on_entry_select(self, event=None):
        sel = self.lb_entries.curselection()
        if not sel:
            return
        row = sel[0]
        if self.entry_row == row:
            return
        self._select_entry(row)

    def _select_entry(self, row: int):
        if row < 0 or row >= len(self.entries):
            return
        info = self.entries[row]
        if info.prog is None:
            self._msg("该条目为空或解析失败。")
            return
        self._stop_play()
        self.player.stop_all()
        self._active_audio.clear()
        self._slots.clear()
        self.entry_row = row
        self.entry_index = info.index
        self.prog = info.prog
        # 事件从当前 prog 重新抽取（切换条目/编辑同步后 info.events 可能是旧值）
        self.events = extract_events(self.prog, self.assets)
        info.events = self.events
        self._preload_entry_assets()
        self.orig = self.entry_orig.get(info.index)
        if self.orig is None:
            self.orig = capture_entry_orig(self.prog)
        self.sel_key = None
        self.t = 0.0
        self.start_units = 0
        self._end_auto = True
        self.total_units = auto_end_units(self.prog)
        self.end_units = self.total_units
        self._fmt_range()
        self._ev_sig = None
        self._pv_sig = None
        self._pv_layer_sig = None
        self._pv_base = None
        self._2d_cache.clear()
        self.__dict__.setdefault("_2d_final_cache", {}).clear()
        self._grp_pil_cache.clear()
        self._tex_rgba.clear()
        self._zoom = 1.0
        self._reset_mutes()
        self._fill_edit()
        self._redraw()
        try:
            self.canvas.xview_moveto(0.0)
        except Exception:
            pass
        self._set_time(0.0, force_audio=True)
        self._update_title()
        self._msg("条目 %s：%d 个 TT 节点 / %d 个事件 / 时长 %.3fs%s" % (
            ("extra@0x800" if info.extra else "EVT %d" % info.index),
            len(self.prog.nodes), len(self.events),
            units_to_sec(self.total_units),
            "（0x800 额外区，只读）" if info.extra else ""))

    def _update_title(self):
        if self.container is None:
            self.title("EVTStudio — EVT 时间轴预览/编辑器")
            return
        nm = os.path.basename(self.container.path or "EVT.BIN")
        if self.entry_index is None:
            self.title("EVTStudio — %s" % nm)
        elif self.entry_index < 0:
            self.title("EVTStudio — %s · extra@0x800" % nm)
        else:
            self.title("EVTStudio — %s · EVT %d" % (nm, self.entry_index))

    # ============================================================ 时间线画布
    def _on_canvas_configure(self, event=None):
        if self._after_redraw:
            self.after_cancel(self._after_redraw)
        self._after_redraw = self.after(60, self._redraw)

    def _on_canvas_wheel(self, event):
        if event.state & 0x0004:      # Ctrl → 缩放（以鼠标为锚点）
            self._zoom_by(1.25 if event.delta > 0 else 0.8,
                          anchor_x=self.canvas.canvasx(event.x))
            return
        if event.state & 0x0001:      # Shift → 水平平移
            self.canvas.xview_scroll(-2 if event.delta > 0 else 2, "units")
            return
        self.canvas.yview_scroll(-3 if event.delta > 0 else 3, "units")

    def _ensure_audio_layout(self):
        """事件列表变化时重算音频轨布局：类型分组 + 同类智能分轨 + 更新 _node_top（TT 区起点）。"""
        ev = self.events
        if self._audio_layout_src is ev:
            return
        self._audio_layout, self._audio_rows, self._node_top = build_audio_layout(ev)
        self._audio_layout_src = ev

    def _row_y(self, ti: int) -> int:
        self._ensure_audio_layout()
        return self._node_top + ti * self._row_h

    def _total_h(self) -> int:
        self._ensure_audio_layout()
        n = len(self.prog.nodes) if self.prog is not None else 0
        return self._node_top + n * self._row_h + 12

    def _content_w(self, w: int) -> float:
        avail = max(120.0, w - self._left - 14.0)
        return max(avail * 0.3, avail * max(0.25, self._zoom))

    def _x_of(self, units: float, w: int) -> float:
        self._fit_w = float(max(120, w - self._left - 14))
        dom = float(max(1, self.total_units))
        return self._left + (units / dom) * self._content_w(w)

    def _units_at(self, x: float, w: int) -> float:
        dom = float(max(1, self.total_units))
        u = (x - self._left) / self._content_w(w) * dom
        return max(0.0, min(dom, u))

    def _zoom_by(self, factor: float, anchor_x=None):
        if self.prog is None:
            return
        w = max(300, self.canvas.winfo_width())
        if anchor_x is None:
            anchor_x = self.canvas.canvasx(w / 2.0)
        t_anchor = self._units_at(anchor_x, w)
        self._zoom = max(0.25, min(64.0, self._zoom * factor))
        self._redraw()
        nx = self._x_of(t_anchor, w)
        total_w = max(float(w), self._left + self._content_w(w) + 20.0)
        try:
            self.canvas.xview_moveto(max(0.0, min(1.0, (nx - anchor_x) / total_w)))
        except Exception:
            pass
        self._msg("时间线缩放：%.2fx（Ctrl+滚轮 / + - 缩放；0 还原）" % self._zoom)

    def _fit_view(self):
        self._zoom = 1.0
        self._redraw()
        try:
            self.canvas.xview_moveto(0.0)
        except Exception:
            pass
        self._msg("时间线已适应窗口（zoom=1.00x）。")

    def _redraw(self):
        c = self.canvas
        c.delete("all")
        self._bar_items = {}
        self._audio_bar_items = {}
        self._ph_items = []
        self._range_items = []
        if self.prog is None:
            return
        w = max(300, c.winfo_width())
        self._ensure_audio_layout()
        n = len(self.prog.nodes)
        content_w = self._content_w(w)
        total_w = max(float(w), self._left + content_w + 20.0)
        total_h = self._node_top + n * self._row_h + 12
        c.configure(scrollregion=(0, 0, total_w, max(total_h, 100)))
        # --- 时间刻度
        total_s = self.total_units / UNITS_PER_SEC
        px_per_s = content_w / max(0.001, total_s)
        step = 1.0
        for cand in (0.25, 0.5, 1.0, 2.0, 5.0, 10.0, 15.0, 30.0, 60.0):
            if cand * px_per_s >= 64:
                step = cand
                break
        k = 0
        while k * step <= total_s + 1e-6:
            x = self._x_of(k * step * UNITS_PER_SEC, w)
            c.create_line(x, 16, x, max(total_h, 20), fill="#e2e2dc")
            c.create_line(x, 16, x, 22, fill="#888")
            c.create_text(x, 8, text=("%g" % (k * step)), fill="#555",
                          font=FONT_SMALL)
            k += 1
        c.create_text(self._left - 6, 8, text="秒", anchor="e", fill="#555",
                      font=FONT_SMALL)
        # --- 音频轨：按类型分组（分类分轨）+ 同类智能分轨（重叠音频各占一条子轨）
        for gi, grp in enumerate(self._audio_layout):
            tid = grp["type"]
            rows = [r for r in self._audio_rows if r["gi"] == gi]
            if not rows:
                continue
            hdr = rows[0]
            y0, y1 = hdr["y0"], hdr["y1"]
            muted = (tid in self._muted_lanes) or self._mute_all
            c.create_rectangle(0, y0, total_w, y1, fill="#f7f6f0", outline="")
            c.create_rectangle(8, y0 + 2, 24, y1 - 2,
                               fill="#ffffff", outline="#999", width=1)
            c.create_text(16, (y0 + y1) // 2, text="M",
                          fill="#c0392b" if muted else "#999", font=FONT_SMALL)
            label = grp["label"]
            if grp["count"]:
                label += " ×%d" % grp["count"]
            c.create_text(30, (y0 + y1) // 2, anchor="w", text=label,
                          fill="#c0392b" if muted else "#333", font=FONT_SMALL)
            if not grp["lanes"]:
                c.create_text(self._left + 6, (y0 + y1) // 2, anchor="w",
                              text=AUDIO_EMPTY_TEXT.get(tid, "（无事件）"),
                              fill="#999", font=FONT_SMALL)
            col = "#cfcfcf" if muted else grp["color"]
            ocol = "#9a9a9a" if muted else grp["outline"]
            for li, lane in enumerate(grp["lanes"]):
                lr = rows[1 + li] if 1 + li < len(rows) else hdr
                ly = lr["y0"]
                c.create_line(0, ly, total_w, ly, fill="#f0efe9")
                for e in lane:
                    x0 = self._x_of(e.t0, w)
                    x1 = self._x_of(e.t1 + 1, w)
                    if x1 - x0 < 5:
                        x1 = x0 + 5
                    sel = self.sel_key == (e.tt, e.key_index)
                    rid = c.create_rectangle(
                        x0, ly + 1, x1, ly + self._lane_h - 1, fill=col,
                        outline="#101010" if sel else ocol, width=2 if sel else 1)
                    self._audio_bar_items[(e.tt, e.key_index)] = rid
                    if x1 - x0 >= 36:
                        nm = e.audio.get("name") or ""
                        if len(nm) > 12:
                            nm = nm[:11] + "…"
                        if nm:
                            c.create_text(x0 + 3, ly + self._lane_h // 2 + 1,
                                          anchor="w", text=nm, fill="#ffffff",
                                          font=FONT_SMALL)
            c.create_line(0, y1, total_w, y1, fill="#e6e6e0")
        # --- 区间线
        for units, colr in ((self.start_units, "#1a7f37"),
                            (self.end_units, "#c0392b")):
            x = self._x_of(units, w)
            self._range_items.append(c.create_line(
                x, 14, x, max(total_h, 20), fill=colr, dash=(4, 3), width=2))
        # --- TT 行标签 + M 框 + key 色块
        for ti, node in enumerate(self.prog.nodes):
            y = self._row_y(ti)
            c.create_line(0, y, total_w, y, fill="#efefe9")
            muted = (ti in self._muted_tts) or self._mute_all
            c.create_rectangle(8, y + 4, 24, y + self._row_h - 4,
                               fill="#ffffff", outline="#999", width=1)
            c.create_text(16, y + self._row_h // 2, text="M",
                          fill="#c0392b" if muted else "#999", font=FONT_SMALL)
            name = OP_NAMES.get(node.op, "op=%02x" % node.op)
            label = "TT%02d %s" % (ti, name)
            if len(label) > 16:
                label = label[:15] + "…"
            c.create_text(30, y + self._row_h // 2, anchor="w", text=label,
                          fill="#888" if muted else "#333", font=FONT_SMALL)
            col = op_color(node.op)
            for ki, key in enumerate(node.keys):
                x0 = self._x_of(key.t0, w)
                x1 = self._x_of(key.t1 + 1, w)
                if x1 - x0 < 2.5:
                    x1 = x0 + 2.5
                sel = self.sel_key == (ti, ki)
                outline = "#101010" if sel else "#555555"
                width = 3 if sel else 1
                rid = c.create_rectangle(x0, y + 3, x1, y + self._row_h - 3,
                                         fill=col, outline=outline,
                                         width=width, tags=("bar",))
                self._bar_items[(ti, ki)] = rid
        # --- 播放头（最上层）
        px = self._x_of(self.t, w)
        self._ph_items.append(c.create_line(px, 14, px, max(total_h, 20),
                                            fill="#d62728", width=2))
        self._ph_items.append(c.create_polygon(px - 5, 14, px + 5, 14, px, 22,
                                               fill="#d62728", outline=""))

    def _move_playhead(self):
        if not self.prog:
            return
        w = max(300, self.canvas.winfo_width())
        px = self._x_of(self.t, w)
        bottom = max(20, self._total_h())
        if len(self._ph_items) >= 2:
            self.canvas.coords(self._ph_items[0], px, 14, px, bottom)
            self.canvas.coords(self._ph_items[1], px - 5, 14, px + 5, 14, px, 22)
            if self.playing:
                try:
                    vx0 = self.canvas.canvasx(0)
                    vw = w
                    if px < vx0 + self._left - 10 or px > vx0 + vw - 20:
                        total_w = max(float(vw), self._left + self._content_w(vw) + 20.0)
                        self.canvas.xview_moveto(max(0.0, min(1.0, (px - self._left) / total_w)))
                except Exception:
                    pass
        else:
            self._redraw()

    # ------------------------------------------------ 命中测试 / 交互
    def _hit_test(self, cx: float, cy: float):
        """返回 (kind, payload[, mode])：m / ph / ruler / abar / bar / ttl / bg。"""
        w = max(300, self.canvas.winfo_width())
        if self.prog is None:
            return ("bg", None)
        total_h = self._total_h()
        px = self._x_of(self.t, w)
        if 4 <= cy <= total_h and abs(cx - px) <= 4:
            return ("ph", None)
        if cy < self._ruler_h:
            return ("ruler", None)
        # 音频轨（类型分组 + 同类子轨）
        self._ensure_audio_layout()
        if self._audio_top <= cy < self._node_top:
            for r in self._audio_rows:
                if not (r["y0"] <= cy < r["y1"]):
                    continue
                if r["kind"] == "hdr":
                    if 4 <= cx <= 26:
                        return ("m", ("lane", r["type"]))
                    return ("bg", None)
                best = None
                bestd = 1e18
                for e in r["evs"]:
                    x0 = self._x_of(e.t0, w)
                    x1 = self._x_of(e.t1 + 1, w)
                    if x1 - x0 < 5:
                        x1 = x0 + 5
                    if x0 - 1 <= cx <= x1 + 1:
                        return ("abar", e)
                    d = min(abs(cx - x0), abs(cx - x1))
                    if d < bestd:
                        bestd = d
                        best = e
                if best is not None and bestd <= 8:
                    return ("abar", best)
                return ("bg", None)
            return ("bg", None)
        # TT 行
        row = int((cy - self._node_top) // self._row_h)
        if row < 0 or row >= len(self.prog.nodes):
            return ("bg", None)
        node = self.prog.nodes[row]
        if cx <= self._left:
            if 4 <= cx <= 26:
                return ("m", ("tt", row))
            return ("ttl", row)
        for ki, key in enumerate(node.keys):
            x0 = self._x_of(key.t0, w)
            x1 = self._x_of(key.t1 + 1, w)
            if x1 - x0 < 6:
                x0 -= 3.0
                x1 += 3.0
            if x0 <= cx <= x1:
                wpx = x1 - x0
                if wpx >= 18 and cx - x0 <= 5:
                    return ("bar", (row, ki), "resize_l")
                if wpx >= 18 and x1 - cx <= 5:
                    return ("bar", (row, ki), "resize_r")
                return ("bar", (row, ki), "move")
        best = None
        bestd = 1e18
        for ki, key in enumerate(node.keys):
            x0 = self._x_of(key.t0, w)
            x1 = self._x_of(key.t1 + 1, w)
            d = min(abs(cx - x0), abs(cx - x1))
            if d < bestd:
                bestd = d
                best = ki
        if best is not None and bestd <= 6:
            return ("bar", (row, best), "move")
        return ("bg", None)

    def _ev_for_tt(self, tt: int, ki: int):
        return self._event_of(tt, ki)

    def _on_press(self, event):
        if not self.prog:
            return
        c = self.canvas
        cx, cy = c.canvasx(event.x), c.canvasy(event.y)
        self._drag = {"mode": "none", "press_x": cx, "moved": False}
        hit = self._hit_test(cx, cy)
        k = hit[0]
        if k == "m":
            self._toggle_mute(hit[1])
            return
        if k == "ph":
            self._drag = {"mode": "scrub", "press_x": cx, "moved": False}
            self._seek(self._units_at(cx, max(300, c.winfo_width())))
            return
        if k == "ruler":
            self._drag = {"mode": "scrub", "press_x": cx, "moved": False}
            self._seek(self._units_at(cx, max(300, c.winfo_width())))
            return
        if k == "abar":
            ev = hit[1]
            self._select_key(ev.tt, ev.key_index)
            self._drag = {"mode": "scrub", "press_x": cx, "moved": False}
            self._seek(float(ev.t0))
            return
        if k == "ttl":
            row = hit[1]
            node = self.prog.nodes[row]
            if node.keys:
                self._select_key(row, 0)
            return
        if k == "bar":
            (tt, ki), mode = hit[1], hit[2]
            self._select_key(tt, ki)
            key = self.prog.nodes[tt].keys[ki]
            self._drag = {"mode": mode, "tt": tt, "ki": ki, "press_x": cx,
                          "t0": key.t0, "t1": key.t1, "moved": False}
            return
        self._drag = {"mode": "scrub", "press_x": cx, "moved": False}
        self._seek(self._units_at(cx, max(300, c.winfo_width())))

    def _on_motion(self, event):
        d = self._drag
        if d is None or not self.prog:
            return
        c = self.canvas
        w = max(300, c.winfo_width())
        cx = c.canvasx(event.x)
        mode = d.get("mode")
        if mode == "scrub":
            if abs(cx - d["press_x"]) > 1:
                d["moved"] = True
            self._seek(self._units_at(cx, w))
            return
        if mode in ("move", "resize_l", "resize_r") and "tt" in d:
            tt, ki = d["tt"], d["ki"]
            node = self.prog.nodes[tt]
            if ki >= len(node.keys):
                return
            key = node.keys[ki]
            dt = self._units_at(cx, w) - self._units_at(d["press_x"], w)
            t0, t1 = d["t0"], d["t1"]
            if mode == "move":
                nt0 = int(max(0, round((t0 + dt) / 32.0)) * 32)
                key.t0 = nt0
                key.t1 = nt0 + (t1 - t0)
            elif mode == "resize_l":
                nt0 = int(min(t1 - 31, max(0, round((t0 + dt) / 32.0) * 32)))
                key.t0 = nt0
            else:
                nt1 = int(max(t0 + 31, round((t1 + 1 + dt) / 32.0) * 32 - 1))
                key.t1 = nt1
            if abs(cx - d["press_x"]) > 1:
                d["moved"] = True
            ev = self._event_of(tt, ki)
            if ev is not None:
                ev.t0, ev.t1 = key.t0, key.t1
            self._ev_sig = None
            self._redraw()
            self._fill_edit()
            self._msg("拖动 %s：TT%02d key#%d → %.3fs – %.3fs（松开鼠标生效）" % (
                "移动" if mode == "move" else "改起点" if mode == "resize_l" else "改终点",
                tt, ki, key.t0 / UNITS_PER_SEC, (key.t1 + 1) / UNITS_PER_SEC))

    def _on_release(self, event):
        d = self._drag
        self._drag = None
        if not d:
            return
        mode = d.get("mode")
        if mode in ("move", "resize_l", "resize_r") and d.get("moved"):
            tt, ki = d["tt"], d["ki"]
            key = self.prog.nodes[tt].keys[ki]
            self._after_edit("已拖动：TT%02d key#%d → %.3f–%.3fs（帧 %d–%d）" % (
                tt, ki, key.t0 / UNITS_PER_SEC, (key.t1 + 1) / UNITS_PER_SEC,
                key.t0 // 32, (key.t1 + 1) // 32), sel=(tt, ki))
        elif mode == "scrub" and d.get("moved"):
            self._msg("定位：%.3f s（帧 %d）" % (self.t / UNITS_PER_SEC, int(self.t // 32)))

    def _on_double(self, event):
        if not self.prog:
            return
        c = self.canvas
        w = max(300, c.winfo_width())
        cx, cy = c.canvasx(event.x), c.canvasy(event.y)
        self._drag = None
        hit = self._hit_test(cx, cy)
        k = hit[0]
        if k == "abar":
            ev = hit[1]
            self._select_key(ev.tt, ev.key_index)
            self._seek(float(ev.t0))
        elif k == "bar":
            (tt, ki) = hit[1]
            self._select_key(tt, ki)
            self._seek(float(self.prog.nodes[tt].keys[ki].t0))
        elif k in ("ruler", "bg"):
            self._seek(self._units_at(cx, w))

    def _on_hover(self, event):
        if not self.prog or self._drag is not None:
            return
        c = self.canvas
        cx, cy = c.canvasx(event.x), c.canvasy(event.y)
        hit = self._hit_test(cx, cy)
        k = hit[0]
        cur = "arrow"
        if k == "m":
            cur = "hand2"
        elif k in ("ph", "ruler"):
            cur = "sb_h_double_arrow"
        elif k == "abar":
            cur = "hand2"
        elif k == "bar":
            cur = "fleur" if hit[2] == "move" else "sb_h_double_arrow"
        elif k == "ttl":
            cur = "hand2"
        if cur != self._hover_cursor:
            self._hover_cursor = cur
            try:
                c.configure(cursor=cur)
            except Exception:
                pass

    def _on_canvas_click(self, event):
        """（保留兼容旧入口）单击 = 左键按下。"""
        self._on_press(event)

    # ------------------------------------------------ 静音
    def _is_muted(self, ev, kind: str = "") -> bool:
        """静音判断：全局 / 所在类型轨 / 所在 TT 节点（kind 参数保留兼容：cue/bgm）。"""
        if self._mute_all:
            return True
        if ev.tt in self._muted_tts:
            return True
        try:
            tid = audio_type_of(ev)
        except Exception:
            tid = kind or ""
        return tid in self._muted_lanes

    def _toggle_mute(self, sid):
        if isinstance(sid, tuple) and sid and sid[0] == "tt":
            ti = int(sid[1])
            if ti in self._muted_tts:
                self._muted_tts.discard(ti)
                self._msg("TT%02d 轨道取消静音。" % ti)
            else:
                self._muted_tts.add(ti)
                self._msg("TT%02d 轨道已静音（仅静音该节点触发的音频）。" % ti)
        else:
            which = sid[1] if isinstance(sid, tuple) else sid
            label = AUDIO_TYPE_LABELS.get(which, which)
            if which in self._muted_lanes:
                self._muted_lanes.discard(which)
                self._msg("音频轨「%s」取消静音。" % label)
            else:
                self._muted_lanes.add(which)
                self._msg("音频轨「%s」已静音。" % label)
        self._resync_audio()
        self._redraw()

    def _mute_all_click(self):
        self._mute_all = not self._mute_all
        try:
            self.btn_mute_all.config(text="M 全部静音" if self._mute_all else "M 静音",
                                     bg="#f0d0c8" if self._mute_all else BG)
        except Exception:
            pass
        self._msg("全部音频%s。" % ("已静音" if self._mute_all else "恢复发声"))
        self._resync_audio()
        self._redraw()

    def _resync_audio(self):
        self.player.stop_all()
        self._active_audio.clear()
        self._slots.clear()
        self.lbl_audio.config(text="发声: —")
        self._ev_sig = None
        if self.prog is not None:
            act = events_active(self.events, int(round(self.t)))
            self._update_audio(act, int(round(self.t)), force=True)

    def _audio_label_for(self, ev) -> str:
        a = ev.audio or {}
        if a.get("kind") == "bgm":
            return "BGM %s" % (a.get("name") or ("bgmno=%s" % a.get("bgmno")))
        nm = a.get("name") or ("cue %s" % a.get("cue"))
        if a.get("cue_is_se"):
            return "%s [音量%d 声像%d]" % (nm, int(a.get("eng_vol") or 0),
                                      int(a.get("eng_pan") or 64))
        return nm

    def _bgm_label(self, bgmno: int) -> str:
        nm = ""
        try:
            nm = self.assets.bgm_name(int(bgmno)) or ""
        except Exception:
            nm = ""
        return "BGM %d · %s%s" % (
            int(bgmno), HOST_BGM_DESC.get(int(bgmno), ""),
            (" / " + nm) if nm else "")

    def _audition_bgm(self, bgmno: int):
        if self.assets.bgm is None:
            self._msg("未导入 PSPBGM.BIN：无法试听宿主 BGM（在「资产设置…」里指定）。")
            return
        self._stop_audition()
        wav = None
        try:
            wav = self.assets.bgm_wav(int(bgmno))
        except Exception:
            wav = None
        if not wav:
            self._msg("BGM[%d] 解码失败（缺 at3tool.exe 或 PSPBGM.BIN）。" % bgmno)
            return
        slot = "audition:%d" % int(bgmno)
        if self.player.play(slot, wav, volume=100, from_ms=0, loop=True):
            self._audition_slot = slot
            self._msg("试听宿主 BGM：%s（循环播放；菜单里选「停止试听」或开始播放时间线即停）" %
                      self._bgm_label(bgmno))
        else:
            self._msg("试听 BGM 失败（音频设备不可用）。")

    def _stop_audition(self):
        slot = getattr(self, "_audition_slot", None)
        if slot:
            try:
                self.player.stop(slot)
            except Exception:
                pass
            self._audition_slot = None
            self._msg("已停止试听 BGM。")

    def _select_key(self, tt: int, ki: int):
        self.sel_key = (tt, ki)
        self._redraw()
        self._fill_edit()
        self._msg("已选中 TT%02d key#%d（可编辑时间窗 / 拖动色块）" % (tt, ki))

    def _event_of(self, tt: int, ki: int):
        for e in self.events:
            if e.tt == tt and e.key_index == ki:
                return e
        return None

    def _fill_edit(self):
        editable = self.prog is not None and self.entry_index is not None \
            and self.entry_index >= 0
        if self.sel_key is None or self.prog is None:
            self.lbl_sel.config(text="（在时间线上点击一个色块选择 key）")
            self.var_t0.set("")
            self.var_t1.set("")
            self._set_edit_state(False)
            self._fill_twin_note(editable)
            return
        tt, ki = self.sel_key
        node = self.prog.nodes[tt]
        key = node.keys[ki]
        ev = self._event_of(tt, ki)
        desc = ev.text if ev is not None else ""
        self.lbl_sel.config(
            text="TT%02d · op=0x%02x %s · key#%d\n%s\n时间窗 %.3f–%.3f s（帧 %d–%d）" % (
                tt, node.op, OP_NAMES.get(node.op, "?"), ki, desc,
                key.t0 / UNITS_PER_SEC, (key.t1 + 1) / UNITS_PER_SEC,
                key.t0 // 32, (key.t1 + 1) // 32))
        self.var_t0.set("%.3f" % (key.t0 / UNITS_PER_SEC))
        self.var_t1.set("%.3f" % ((key.t1 + 1) / UNITS_PER_SEC))
        self._set_edit_state(editable)
        self._fill_twin_note(editable)

    def _set_edit_state(self, on: bool):
        st = "normal" if on else "disabled"
        for w in (self.ed_t0, self.ed_t1):
            w.configure(state=st)

    def _fill_twin_note(self, editable: bool = True):
        """更新编辑面板里的“同内容变体”提示与复选框状态。"""
        info = None
        if self.entry_row is not None and 0 <= self.entry_row < len(self.entries):
            info = self.entries[self.entry_row]
        twins = None
        if info is not None and not info.extra and info.index is not None:
            twins = self.twin_of.get(info.index)
        if twins:
            others = [t for t in twins if t != info.index]
            names = " / ".join("EVT %d" % t for t in others) if others \
                else " / ".join("EVT %d" % t for t in twins)
            self.lbl_twin.config(
                text="本条目与 %s 除 key 时间窗外逐字节相同（原版完全一致；成对变体，"
                     "实机可能只运行其中之一）；勾选后编辑会同步到 %s。" % (names, names))
            self.chk_sync_twins.configure(state="normal" if editable else "disabled")
        else:
            self.lbl_twin.config(text="（本条目无同内容变体条目）")
            self.chk_sync_twins.configure(state="disabled")

    # ============================================================ 区间（开始/结束）
    def _fmt_range(self):
        total = self.total_units / UNITS_PER_SEC
        self.var_start.set("%.3f" % (self.start_units / UNITS_PER_SEC))
        self.var_end.set("%.3f" % (self.end_units / UNITS_PER_SEC))
        self.lbl_range.config(text="帧 %d – %d / %d" % (
            self.start_units // 32, self.end_units // 32, self.total_units // 32))

    def _commit_range(self, by_user: bool = False) -> bool:
        total_s = self.total_units / UNITS_PER_SEC
        s = _float_in(self.var_start.get())
        e = _float_in(self.var_end.get())
        if s is None or e is None:
            self._fmt_range()
            return False
        s = max(0.0, min(total_s, s))
        e = max(0.0, min(total_s, e))
        if e <= s:
            e = min(total_s, s + 1.0 / 60.0)
            if e <= s:
                s = max(0.0, e - 1.0 / 60.0)
        self.start_units = int(round(s * UNITS_PER_SEC))
        self.end_units = max(self.start_units + 1, int(round(e * UNITS_PER_SEC)))
        if by_user:
            self._end_auto = abs(e - total_s) < 0.005
        self._fmt_range()
        self._redraw()
        return True

    def _apply_range_user(self):
        self._commit_range(by_user=True)

    def _reset_start(self):
        self.start_units = 0
        self.end_units = max(self.end_units, 1)
        self._fmt_range()
        self._redraw()
        self._msg("开始时间已还原为 0.000s。")

    def _auto_end(self):
        self._end_auto = True
        self.end_units = self.total_units
        if self.start_units >= self.end_units:
            self.start_units = 0
        self._fmt_range()
        self._redraw()
        self._msg("结束时间已自动计算：%.3fs（最后一帧）。" % (self.total_units / UNITS_PER_SEC))

    def _on_speed_change(self, *args):
        v = _float_in(self.var_speed.get().rstrip("x"))
        self._speed = v if v and v > 0 else 1.0
        if self.playing:
            self._t_base = self.t
            self._wall0 = time.perf_counter()

    # ============================================================ 播放
    def _toggle_play(self):
        if not self.prog:
            self._msg("请先打开 EVT.BIN 并选择一个条目。")
            return
        if self.playing:
            self._pause_play()
        else:
            self._start_play()

    def _start_play(self):
        if not self.prog:
            return
        self._commit_range()
        if self.t < self.start_units - 0.5 or self.t >= self.end_units - 0.5:
            self.t = float(self.start_units)
        self.playing = True
        self._t_base = self.t
        self._wall0 = time.perf_counter()
        self.btn_play.config(text="⏸ 暂停", bg="#f0e0c8")
        self.player.stop_all()
        self._active_audio.clear()
        self._slots.clear()
        self._set_time(self.t, force_audio=True)
        self._msg("播放中：%.3f – %.3f s（循环%s）" % (
            self.start_units / UNITS_PER_SEC, self.end_units / UNITS_PER_SEC,
            "开" if self.var_loop.get() else "关"))
        self._schedule_tick()

    def _schedule_tick(self):
        if self._tick_after is not None:
            try:
                self.after_cancel(self._tick_after)
            except Exception:
                pass
        self._tick_after = self.after(16, self._tick)

    def _pause_play(self):
        self.playing = False
        if self._tick_after is not None:
            try:
                self.after_cancel(self._tick_after)
            except Exception:
                pass
            self._tick_after = None
        self.player.stop_all()
        self._active_audio.clear()
        self._slots.clear()
        self.btn_play.config(text="▶ 播放", bg="#e8f0e0")
        self.lbl_audio.config(text="发声: —")
        self._msg("已暂停。")

    def _stop_play(self):
        was = self.playing
        self.playing = False
        if self._tick_after is not None:
            try:
                self.after_cancel(self._tick_after)
            except Exception:
                pass
            self._tick_after = None
        self.player.stop_all()
        self._active_audio.clear()
        self._slots.clear()
        self.btn_play.config(text="▶ 播放", bg="#e8f0e0")
        self.lbl_audio.config(text="发声: —")
        if self.prog is not None:
            self.t = float(self.start_units)
            self._set_time(self.t, force_audio=False)
        if was:
            self._msg("已停止。")

    def _tick(self):
        self._tick_after = None
        if not self.playing:
            return
        if self._smoke:
            self._tick_stats.append(time.perf_counter())
        self.player.poll()
        now = time.perf_counter()
        self.t = self._t_base + (now - self._wall0) * self._speed * UNITS_PER_SEC
        start, end = float(self.start_units), float(self.end_units)
        if self.t >= end:
            if self.var_loop.get() and end > start:
                span = end - start
                self.t = start + ((self.t - end) % span)
                self._t_base = self.t
                self._wall0 = now
            else:
                self.t = end
                self._set_time(self.t, force_audio=False)
                self._pause_play()
                self._msg("播放到结束时间。")
                return
        self._set_time(self.t)
        self._schedule_tick()

    def _seek(self, units: float):
        self.t = max(0.0, min(float(self.total_units), float(units)))
        if self.playing:
            self._t_base = self.t
            self._wall0 = time.perf_counter()
            self._set_time(self.t, force_audio=True)
        else:
            self._set_time(self.t, force_audio=False)

    # ============================================================ 时间推进
    def _set_time(self, t: float, force_audio: bool = False):
        if self.prog is None:
            return
        self.t = max(0.0, min(float(self.total_units), float(t)))
        ti = int(round(self.t))
        self._move_playhead()
        pos_txt = "%06.3f / %06.3f s    帧 %4d / %4d" % (
            self.t / UNITS_PER_SEC, self.total_units / UNITS_PER_SEC,
            int(self.t // 32), self.total_units // 32)
        now = time.perf_counter()
        if pos_txt != getattr(self, "_pos_txt", None) and (
                not self.playing or now >= getattr(self, "_pos_next", 0.0)):
            self._pos_txt = pos_txt
            self._pos_next = now + 0.1
            self.lbl_pos.config(text=pos_txt)
        act = events_active(self.events, ti)
        self._update_events(ti, act)
        self._update_preview(ti, act)
        self._update_audio(act, ti, force_audio)

    def _update_audio(self, act, ti, force=False):
        active = [e for e in act
                  if e.audio and e.audio.get("kind") in ("cue", "bgm")]
        new = {(e.tt, e.key_index): e for e in active}
        if force:
            self.player.stop_all()
            self._active_audio.clear()
            self._slots.clear()
        if force or set(new.keys()) != set(self._active_audio.keys()):
            self._sync_audio(new, ti)

    def _update_events(self, ti: int, act=None):
        if act is None:
            act = events_active(self.events, ti)
        sig = tuple((e.tt, e.key_index) for e in act)
        if sig == self._ev_sig:
            return
        self._ev_sig = sig
        lb = self.lb_events
        lb.delete(0, "end")
        for e in act[:120]:
            lb.insert("end", "%7.3f-%7.3f  TT%02d  %s" % (
                e.t0 / UNITS_PER_SEC, (e.t1 + 1) / UNITS_PER_SEC, e.tt, e.text))
            lb.itemconfig("end", foreground=op_color(e.op))

    def _preview_items(self, ti: int, act=None):
        """收集当前时刻的 2D 层与 fade 事件并排成合成序列（供预览与自检复用）。"""
        if act is None:
            act = events_active(self.events, ti)
        # ---- 2D 层：0x0d 绘制；同节点同 script 的 0x0c 状态提供 frame/rect/t9
        draws = [e for e in act if e.op == 0x0D and e.fx
                 and e.fx.get("kind") == "texture"]
        states = [e for e in act if e.op == 0x0C and e.fx
                  and e.fx.get("kind") == "texture"]
        layers = []
        for ev in draws:
            f = dict(ev.fx)
            for s in states:
                if s.tt == ev.tt and s.fx.get("script") == f.get("script"):
                    for kk in ("frame", "rect", "t9"):
                        if s.fx.get(kk) is not None:
                            f[kk] = s.fx[kk]
                    break
            f["_tt"] = ev.tt
            f["_op"] = 0x0D
            layers.append(f)
        # ---- fade 事件（与层按 TT 混排）
        fades = []
        for ev in act:
            if not ev.fade:
                continue
            f = ev.fade
            fromc, toc = f["from"], f["to"]
            u = 0.0 if ev.t1 <= ev.t0 else (ti - ev.t0) / float(ev.t1 - ev.t0)
            u = max(0.0, min(1.0, u))
            a0, a1 = (fromc >> 24) & 0xFF, (toc >> 24) & 0xFF
            r0, g0, b0 = (fromc >> 16) & 0xFF, (fromc >> 8) & 0xFF, fromc & 0xFF
            r1, g1, b1 = (toc >> 16) & 0xFF, (toc >> 8) & 0xFF, toc & 0xFF
            fades.append({"from": fromc, "to": toc,
                          "type": int(f.get("type") or 0), "u": u,
                          "a": a0 + (a1 - a0) * u,
                          "r": r0 + (r1 - r0) * u,
                          "g": g0 + (g1 - g0) * u,
                          "b": b0 + (b1 - b0) * u,
                          "_tt": ev.tt, "_op": 0x0E})
        items = sorted(layers + fades, key=lambda it: (it["_tt"], it["_op"]))
        return items, layers, fades, act

    def _update_preview(self, ti: int, act=None):
        """画面预览：2D 层（op0x0c 状态 + op0x0d 绘制）+ 全屏 fade（op0x0e）按 TT 顺序合成。

        语义见 _research/preview2d_spec.md：
          - 层：rect/帧来自同 script 的 0x0c 状态；pos/angle/scale/color 来自 0x0d blob；
            t9=1 普通 alpha、t9=2 加色；754 PSC6 占位；792 rect 内全透明→无可见输出。
          - fade：type0/1 普通 alpha 叠加、type2 加色；与层按 TT 升序混排（同 TT：层先 fade 后）。
        """
        items, layers, fades, act = self._preview_items(ti, act)
        # ---- 文字
        desc = []
        for L in layers:
            d = self._describe_layer(L)
            if d:
                desc.append(d)
        if desc:
            txt = " | ".join(desc[:4])
            if len(desc) > 4:
                txt += "  … +%d" % (len(desc) - 4)
        else:
            n0b = sum(1 for e in act if e.op == 0x0B)
            n07 = sum(1 for e in act if e.op == 0x07)
            txt = "无 2D 贴图层 · 粒子×%d · PWM×%d" % (n0b, n07)
        if txt != getattr(self, "_fx_txt", None):
            self._fx_txt = txt
            self.lbl_fx.config(text=txt)
        f0 = fades[0] if fades else None
        if f0 is not None:
            fade_txt = ("fade: 0x%08X → 0x%08X  type=%d  u=%.2f  当前 A=%d RGB=(%d,%d,%d)" % (
                f0["from"], f0["to"], f0["type"], f0["u"],
                int(round(f0["a"])), int(round(f0["r"])),
                int(round(f0["g"])), int(round(f0["b"]))))
        else:
            fade_txt = "fade: —"
        if fade_txt != getattr(self, "_fade_txt", None):
            self._fade_txt = fade_txt
            self.lbl_fade.config(text=fade_txt)
        # ---- 合成签名（按顺序的层参数 + fade 量化；顺序敏感）
        sig_parts = []
        for it in items:
            if it.get("_op") == 0x0E:
                sig_parts.append(("fade", it["type"], int(round(it["a"] / 4.0)),
                                  int(round(it["r"])), int(round(it["g"])),
                                  int(round(it["b"]))))
            else:
                sig_parts.append(("layer", it.get("grp"), it.get("rect"),
                                  it.get("st8"), it.get("pos"), it.get("angle"),
                                  it.get("scale"), it.get("color"), it.get("t9")))
        sig = tuple(sig_parts)
        if sig == self._pv_sig:
            return
        self._pv_sig = sig
        # PIL 合成路径
        if _PILImage is not None and _PILImageTk is not None:
            try:
                out = self._compose_layers(items)
                self._pv_last = out
                out = out.resize((PV_W, PV_H), _PILImage.BILINEAR)
                photo = _PILImageTk.PhotoImage(out)
                if self._pv_item is None:
                    self._pv_item = self.pv.create_image(0, 0, anchor="nw")
                self.pv.itemconfig(self._pv_item, image=photo)
                self._pv_img = photo
                self.pv.itemconfig(self.pv_rect, fill="", stipple="")
                self.pv.itemconfig(self.pv_text, text="")
                return
            except Exception:
                pass
        # 回退：仅 fade 色块（无 PIL 或合成异常）
        cv = self.pv
        if self._pv_item is not None:
            try:
                cv.itemconfig(self._pv_item, image="")
            except Exception:
                pass
        if f0 is None or f0["a"] < 8:
            cv.itemconfig(self.pv_rect, fill="", stipple="")
            cv.itemconfig(self.pv_text, text="（无 PIL：仅文本）" if layers else "无 fade")
        else:
            color = "#%02x%02x%02x" % (int(round(f0["r"])), int(round(f0["g"])),
                                       int(round(f0["b"])))
            a = f0["a"]
            if a >= 235:
                cv.itemconfig(self.pv_rect, fill=color, stipple="")
            else:
                st = "gray75" if a >= 180 else ("gray50" if a >= 120 else
                                                ("gray25" if a >= 60 else "gray12"))
                cv.itemconfig(self.pv_rect, fill=color, stipple=st)
            cv.itemconfig(self.pv_text, text="fade A=%d" % int(round(a)))

    # ------------------------------------------------ 2D 预览渲染实现
    def _tex_size(self, g: int):
        grp = self.assets.grp_textures
        if grp is None:
            return None
        try:
            ti = grp.texinfo(int(g))
            return (int(ti.width), int(ti.height))
        except Exception:
            return None

    def _grp_rgba(self, g: int):
        c = self._tex_rgba.get(int(g))
        if c is not None:
            return c
        grp = self.assets.grp_textures
        if grp is None:
            return None
        ti = grp.texinfo(int(g))
        w, h, rgba = ti.to_rgba()
        c = (int(w), int(h), bytes(rgba))
        self._tex_rgba[int(g)] = c
        return c

    def _grp_pil(self, g: int):
        c = self._grp_pil_cache.get(int(g))
        if c is not None:
            return c
        w, h, rgba = self._grp_rgba(int(g))
        if _PILImage is None or w <= 0 or h <= 0:
            return None
        img = _PILImage.frombytes("RGBA", (w, h), rgba)
        self._grp_pil_cache[int(g)] = img
        return img

    def _rect_alpha_max(self, g: int, rect):
        """rect 内最大 alpha（0 = 整块全透明 → 无可见输出）；结果缓存。"""
        cache = getattr(self, "_rect_alpha_cache", None)
        if cache is None:
            self._rect_alpha_cache = cache = {}
        key = (int(g), tuple(rect) if rect else None)
        if key in cache:
            return cache[key]
        try:
            w, h, rgba = self._grp_rgba(int(g))
            u, v, rw, rh = [int(x) for x in rect] if rect else (0, 0, w, h)
            u = max(0, min(w, u))
            v = max(0, min(h, v))
            rw = max(0, min(w - u, rw))
            rh = max(0, min(h - v, rh))
            mx = 0
            if rw > 0 and rh > 0:
                for yy in range(v, v + rh):
                    row = rgba[(yy * w + u) * 4 + 3:(yy * w + u + rw) * 4:4]
                    if row:
                        m = max(row)
                        if m > mx:
                            mx = m
                            if mx == 255:
                                break
            cache[key] = mx
        except Exception:
            cache[key] = 255
        return cache[key]

    def _describe_layer(self, L: dict) -> str:
        g = L.get("grp")
        rect = L.get("rect")
        if g is None:
            return "无贴图叠加层 rect=%s" % (rect,)
        if int(g) == 754:
            return "GRP#754 PSC6 模型占位（非贴图；运行时畸形 quad，不复现）"
        grp = self.assets.grp_textures
        if grp is None:
            return "GRP#%d（未导入 GRP.BIN）" % int(g)
        try:
            k = grp.kind(int(g))
        except Exception:
            k = "?"
        if k != "SHTXPS":
            return "GRP#%d %s（非 SHTXPS，跳过）" % (int(g), k)
        s = "GRP#%d SHTXPS rect=%s" % (int(g), rect)
        sz = self._tex_size(int(g))
        if rect and sz:
            w, h = sz
            u, v, rw, rh = rect
            if u < 0 or v < 0 or rw <= 0 or rh <= 0 or u + rw > w or v + rh > h:
                s += " [rect 越界→裁剪]"
            elif self._rect_alpha_max(int(g), rect) == 0:
                s += " [rect 内 alpha 全 0 → 无可见输出]"
        return s

    @staticmethod
    def _paste_clip(canvas, img, px: int, py: int):
        x0 = max(0, px)
        y0 = max(0, py)
        x1 = min(canvas.width, px + img.width)
        y1 = min(canvas.height, py + img.height)
        if x1 <= x0 or y1 <= y0:
            return
        crop = img.crop((x0 - px, y0 - py, x1 - px, y1 - py))
        canvas.alpha_composite(crop, (x0, y0))

    @staticmethod
    def _paste_cover(canvas, img, px: int, py: int):
        """t9=0 覆盖模式：quad 内直接以 src RGB 替换（alpha 忽略）。"""
        x0 = max(0, px)
        y0 = max(0, py)
        x1 = min(canvas.width, px + img.width)
        y1 = min(canvas.height, py + img.height)
        if x1 <= x0 or y1 <= y0:
            return
        crop = img.crop((x0 - px, y0 - py, x1 - px, y1 - py)).convert("RGB")
        canvas.paste(crop, (x0, y0))

    @staticmethod
    def _blend_add(canvas, img, px: int, py: int):
        """t9=2 加色模式：out = dst + src*a（clamp 255）。返回新 canvas。"""
        x0 = max(0, px)
        y0 = max(0, py)
        x1 = min(canvas.width, px + img.width)
        y1 = min(canvas.height, py + img.height)
        if x1 <= x0 or y1 <= y0:
            return canvas
        lay = _PILImage.new("RGBA", (canvas.width, canvas.height), (0, 0, 0, 0))
        lay.alpha_composite(img.crop((x0 - px, y0 - py, x1 - px, y1 - py)), (x0, y0))
        r, g, b, a = lay.split()
        pr = _PILImageChops.multiply(r, a)
        pg = _PILImageChops.multiply(g, a)
        pb = _PILImageChops.multiply(b, a)
        cr, cg, cb, ca = canvas.split()
        cr = _PILImageChops.add(cr, pr)
        cg = _PILImageChops.add(cg, pg)
        cb = _PILImageChops.add(cb, pb)
        return _PILImage.merge("RGBA", (cr, cg, cb, ca))

    @staticmethod
    def _apply_fade(canvas, f: dict):
        """0x0e 全屏 fade：type2 加色，其余普通 alpha 叠加。返回新 canvas。"""
        a = int(max(0, min(255, round(f["a"]))))
        if a <= 0:
            return canvas
        r = int(max(0, min(255, round(f["r"]))))
        g = int(max(0, min(255, round(f["g"]))))
        b = int(max(0, min(255, round(f["b"]))))
        if int(f.get("type") or 0) == 2:
            fill = _PILImage.new("RGB", (canvas.width, canvas.height), (r, g, b))
            am = _PILImage.new("L", (canvas.width, canvas.height), a)
            am3 = _PILImage.merge("RGB", (am, am, am))
            prem = _PILImageChops.multiply(fill, am3)
            cr, cg, cb, ca = canvas.split()
            rgb = _PILImage.merge("RGB", (cr, cg, cb))
            rgb = _PILImageChops.add(rgb, prem)
            cr2, cg2, cb2 = rgb.split()
            return _PILImage.merge("RGBA", (cr2, cg2, cb2, ca))
        ov = _PILImage.new("RGBA", (canvas.width, canvas.height), (r, g, b, a))
        canvas.alpha_composite(ov)
        return canvas

    def _layer_pil(self, L: dict, idx: int):
        """把一个 2D 层变成 (PIL RGBA Image, 中心 x, 中心 y, 混合模式)。

        几何（preview2d_spec §3.2）：
          quad 角点 = (px + cosθ·Lx + sinθ·Ly, py − sinθ·Lx + cosθ·Ly)，
          Lx∈[0,qw]/[−qw/2,qw/2]，Ly 同理（st8=0 原点左上 / st8=1 原点中心）。
          PIL 旋转围绕图像中心，因此 st8=0 且旋转时按公式换算图像中心。
        """
        if _PILImage is None:
            return None
        g = L.get("grp")
        rect = L.get("rect")
        st8 = L.get("st8", 1)
        try:
            st8 = int(st8) if st8 is not None else 1
        except Exception:
            st8 = 1
        t9 = L.get("t9")
        pos = L.get("pos") or (SCREEN_W / 2.0, SCREEN_H / 2.0)
        try:
            cx0, cy0 = float(pos[0]), float(pos[1])
        except Exception:
            cx0, cy0 = SCREEN_W / 2.0, SCREEN_H / 2.0
        angle = float(L.get("angle") or 0.0)
        ca_, sa_ = math.cos(angle), math.sin(angle)

        def _center(qw_: float, qh_: float):
            if st8:
                return cx0, cy0
            return (cx0 + ca_ * qw_ / 2.0 + sa_ * qh_ / 2.0,
                    cy0 - sa_ * qw_ / 2.0 + ca_ * qh_ / 2.0)

        scale = L.get("scale") or (1.0, 1.0)
        try:
            sx, sy = float(scale[0]), float(scale[1])
        except Exception:
            sx, sy = 1.0, 1.0
        color = L.get("color") or (255, 255, 255, 255)
        try:
            cr, cg, cb, ca = [int(x) for x in color]
        except Exception:
            cr = cg = cb = ca = 255
        # 无贴图叠加层（EVS rec = -1）：纯色层，尺寸 = rect × scale
        if g is None:
            u, v, rw, rh = rect if rect else (0, 0, SCREEN_W, SCREEN_H)
            qw = max(1, int(round(abs(rw * sx))))
            qh = max(1, int(round(abs(rh * sy))))
            cx, cy = _center(qw, qh)
            if qw * qh > 4000000:
                k = (4000000.0 / (qw * qh)) ** 0.5
                qw = max(1, int(qw * k))
                qh = max(1, int(qh * k))
            img = _PILImage.new("RGBA", (qw, qh), (cr, cg, cb, ca))
            blend = "cover" if t9 == 0 else ("add" if t9 == 2 else "alpha")
            return (img, cx, cy, blend)
        g = int(g)
        # PSC6 模型占位：虚线框 + 标注（spec C3：运行时畸形 quad 不可复现 → 占位）
        if g == 754:
            u, v, rw, rh = rect if rect else (0, 0, 48, 48)
            qw = max(6, int(round(abs(rw * sx))))
            qh = max(6, int(round(abs(rh * sy))))
            cx, cy = _center(qw, qh)
            qw = min(qw, SCREEN_W)
            qh = min(qh, SCREEN_H)
            img = _PILImage.new("RGBA", (qw, qh), (40, 90, 120, 80))
            dx = _PILDraw.Draw(img)
            dx.rectangle([1, 1, qw - 2, qh - 2], outline=(120, 200, 230, 235))
            dx.text((4, 3), "PSC6", fill=(230, 245, 250, 245))
            dx.text((4, 13), "GRP754", fill=(230, 245, 250, 235))
            return (img, cx, cy, "alpha")
        grp = self.assets.grp_textures
        if grp is None:
            return None
        try:
            k = grp.kind(g)
        except Exception:
            return None
        if k != "SHTXPS":
            return None
        try:
            base = self._grp_pil(g)
        except Exception:
            return None
        if base is None or base.width <= 0 or base.height <= 0:
            return None
        w, h = base.width, base.height
        if rect is None:
            rect = (0, 0, w, h)
        u, v, rw, rh = [int(x) for x in rect]
        u = max(0, min(w, u))
        v = max(0, min(h, v))
        rw = max(0, min(w - u, rw))
        rh = max(0, min(h - v, rh))
        if rw <= 0 or rh <= 0:
            return None
        qw0 = int(round(rw * abs(sx)))
        qh0 = int(round(rh * abs(sy)))
        if qw0 <= 0 or qh0 <= 0:
            return None
        key = (g, u, v, rw, rh, cr, cg, cb, ca, sx < 0, sy < 0)
        cache = self._2d_cache
        src = cache.get(key)
        if src is None:
            src = base.crop((u, v, u + rw, v + rh))
            if sx < 0:
                src = src.transpose(_PILImage.FLIP_LEFT_RIGHT)
            if sy < 0:
                src = src.transpose(_PILImage.FLIP_TOP_BOTTOM)
            if (cr, cg, cb, ca) != (255, 255, 255, 255):
                r, g2, b, a = src.split()
                r = r.point(lambda x, k2=cr: x * k2 // 255)
                g2 = g2.point(lambda x, k2=cg: x * k2 // 255)
                b = b.point(lambda x, k2=cb: x * k2 // 255)
                a = a.point(lambda x, k2=ca: x * k2 // 255)
                src = _PILImage.merge("RGBA", (r, g2, b, a))
            if len(cache) > 80:
                cache.clear()
            cache[key] = src
        # 最终图像（缩放+旋转结果）也缓存：播放时 key 边界/淡入淡出期间重复命中
        fcache = self.__dict__.setdefault("_2d_final_cache", {})
        fkey = (key, qw0, qh0, round(float(angle), 5))
        fin = fcache.get(fkey)
        if fin is None:
            qw, qh = qw0, qh0
            if qw * qh > 4000000:
                kk = (4000000.0 / (qw * qh)) ** 0.5
                qw = max(1, int(qw * kk))
                qh = max(1, int(qh * kk))
            fin = src
            if (qw, qh) != (rw, rh):
                fin = fin.resize((qw, qh), _PILImage.NEAREST)
            if abs(angle) > 1e-4:
                fin = fin.rotate(math.degrees(angle), expand=True,
                                 resample=_PILImage.NEAREST)
            if len(fcache) > 160:
                fcache.clear()
            fcache[fkey] = fin
        cx, cy = _center(qw0, qh0)
        blend = "add" if t9 == 2 else "alpha"
        return (fin, cx, cy, blend)

    def _compose_layers(self, items):
        """按 TT 顺序合成 480×272 RGBA 图像（黑底）：items 为层 dict 与 fade dict 混排。"""
        canvas = _PILImage.new("RGBA", (SCREEN_W, SCREEN_H), (26, 28, 34, 255))
        for i, it in enumerate(items):
            if it.get("_op") == 0x0E:
                try:
                    canvas = self._apply_fade(canvas, it)
                except Exception:
                    pass
                continue
            try:
                res = self._layer_pil(it, i)
            except Exception:
                res = None
            if res is None:
                continue
            img, cx, cy, blend = res
            px = int(round(cx - img.width / 2.0))
            py = int(round(cy - img.height / 2.0))
            try:
                if blend == "add":
                    canvas = self._blend_add(canvas, img, px, py)
                elif blend == "cover":
                    self._paste_cover(canvas, img, px, py)
                elif px >= 0 and py >= 0 and px + img.width <= SCREEN_W \
                        and py + img.height <= SCREEN_H:
                    canvas.alpha_composite(img, (px, py))
                else:
                    self._paste_clip(canvas, img, px, py)
            except Exception:
                pass
        return canvas

    # ============================================================ 音频
    def _ensure_cue_wav(self, asset: dict) -> str | None:
        key = (asset["cue"], asset["section"], asset["record"])
        p = self._cue_wav_cache.get(key)
        if p and os.path.exists(p):
            return p
        try:
            os.makedirs(TEMP_AUDIO_DIR, exist_ok=True)
            p = os.path.join(TEMP_AUDIO_DIR, "cue_%d_s%d_r%d.wav" % key)
            with open(p, "wb") as f:
                f.write(_wav_bytes(asset["pcm"], asset["rate"]))
            self._cue_wav_cache[key] = p
            return p
        except Exception:
            return None

    def _sync_audio(self, new_active: dict, ti: int):
        """按当前时间窗启停音频；静音过滤（轨道/节点/全局）与后台预加载、自动重试。"""
        # 停止离开窗口的（以及被静音的）
        for key in list(self._active_audio.keys()):
            ev = self._active_audio.get(key)
            kind = (ev.audio or {}).get("kind") if ev is not None else None
            if key not in new_active or (ev is not None and self._is_muted(ev, kind)):
                for slot in self._slots.pop(key, []):
                    self.player.stop(slot)
                self._active_audio.pop(key, None)
        notes = []
        pending = []
        started = dict(self._active_audio)
        for key, ev in new_active.items():
            a = ev.audio or {}
            kind = a.get("kind")
            if kind not in ("cue", "bgm"):
                continue
            if self._is_muted(ev, kind):
                continue
            if key in self._active_audio:
                continue
            tt, ki = key
            if kind == "cue":
                cue = a.get("cue")
                if cue is None:
                    notes.append("idx=%s 无 cue 映射" % a.get("idx"))
                    self._slots[key] = []
                    started[key] = ev
                    continue
                if cue not in self._cue_ready:
                    self._enqueue_cue(cue)
                    pending.append("%s（解码中…）" % (a.get("name") or ("cue %d" % cue)))
                    continue
                samples = self.assets.cue_audio(cue) if self.assets.dat is not None \
                    and self.assets.psnd is not None else []
                slots = []
                from_ms = int(max(0.0, (ti - ev.t0) / UNITS_PER_MS))
                gain = a.get("gain")
                if gain is None:
                    gain = max(0.0, min(2.0, float(a.get("vol", 100)) / 100.0))
                pan = int(a.get("eng_pan", 64))
                for j, s in enumerate(samples):
                    wav = self._ensure_cue_wav(s)
                    if not wav:
                        continue
                    slot = "cue:%d:%d:%d" % (tt, ki, j)
                    if self.player.play(slot, wav, from_ms=from_ms,
                                        gain=gain, pan=pan):
                        slots.append(slot)
                self._slots[key] = slots
                started[key] = ev
                if not samples:
                    notes.append("cue %d 无样本" % cue)
                elif not slots:
                    notes.append("cue %d 播放失败（音频设备？）" % cue)
            else:
                bgmno = a.get("bgmno")
                if bgmno is None:
                    notes.append("BGM idx=%s 无映射" % a.get("idx"))
                    self._slots[key] = []
                    started[key] = ev
                    continue
                if bgmno not in self._bgm_ready:
                    self._enqueue_bgm(bgmno)
                    pending.append("BGM[%d] 解码中…" % bgmno)
                    continue
                wav = self._bgm_ready.get(bgmno)
                slots = []
                if wav:
                    slot = "bgm:%d:%d" % (tt, ki)
                    from_ms = int(max(0.0, (ti - ev.t0) / UNITS_PER_MS))
                    if self.player.play(slot, wav, volume=100,
                                        from_ms=from_ms, loop=True):
                        slots.append(slot)
                self._slots[key] = slots
                started[key] = ev
                if not wav:
                    notes.append("BGM %s 无法解码（缺 at3tool/PSPBGM）" % (
                        a.get("name") or ("#%d" % bgmno)))
        self._active_audio = started
        nslots = sum(len(v) for v in self._slots.values())
        names = []
        for key, ev in started.items():
            if key in new_active:
                nm = self._audio_label_for(ev)
                if nm not in names:
                    names.append(nm)
        bits = []
        if names:
            bits.append(" · ".join(names[:4]))
        if pending:
            bits.append("；".join(dict.fromkeys(pending[:3])))
        if notes:
            bits.append("；".join(notes[:3]))
        head = "发声: %d 路" % nslots if nslots else "发声: —"
        if bits:
            head += " · " + " | ".join(bits)
        if head != getattr(self, "_audio_txt", None):
            self._audio_txt = head
            self.lbl_audio.config(text=head)

    # ============================================================ 编辑 key
    def _on_apply_key(self):
        if self.sel_key is None or self.prog is None or self.entry_index is None \
                or self.entry_index < 0:
            return
        tt, ki = self.sel_key
        node = self.prog.nodes[tt]
        if ki >= len(node.keys):
            return
        v0 = _float_in(self.var_t0.get())
        v1 = _float_in(self.var_t1.get())
        if v0 is None or v1 is None:
            messagebox.showwarning("输入无效", "开始/结束时间需要是数字（秒）。")
            self._fill_edit()
            return
        f0 = int(round(v0 * 60))
        f1 = int(round(v1 * 60))
        if f1 <= f0:
            messagebox.showwarning("时间窗无效", "结束时间必须晚于开始时间（至少 1 帧）。")
            self._fill_edit()
            return
        t0 = max(0, f0 * 32)
        t1 = max(t0, f1 * 32 - 1)
        key = node.keys[ki]
        key.t0 = t0
        key.t1 = t1
        self._after_edit("已应用：TT%02d key#%d → %.3f–%.3fs（帧 %d–%d）" % (
            tt, ki, t0 / UNITS_PER_SEC, (t1 + 1) / UNITS_PER_SEC, f0, f1),
            sel=(tt, ki))

    def _sync_twins(self):
        """把当前条目的 key 时间窗镜像到同内容变体条目（勾选时）。

        返回 [(变体条目 index, 改动 key 数), ...]。
        """
        if self.prog is None or self.entry_index is None or self.entry_index < 0:
            return []
        if not self.var_sync_twins.get():
            return []
        twins = self.twin_of.get(self.entry_index)
        if not twins:
            return []
        out = []
        for t in twins:
            if t == self.entry_index or t < 0 or t >= len(self.entries):
                continue
            info = self.entries[t]
            if info.prog is None or info.extra:
                continue
            n = sync_program_keys(self.prog, info.prog)
            info.events = extract_events(info.prog, self.assets)
            out.append((t, n))
        return out

    def _after_edit(self, msg: str = "", sel=None, sync: bool = True):
        self.events = extract_events(self.prog, self.assets)
        synced = self._sync_twins() if sync else []
        self._preload_entry_assets()
        new_total = auto_end_units(self.prog)
        self.total_units = new_total
        if self._end_auto:
            self.end_units = new_total
        self.start_units = max(0, min(self.start_units, new_total - 1))
        self.end_units = max(self.start_units + 1, min(self.end_units, new_total))
        if sel is not None:
            self.sel_key = tuple(sel)
        self._fmt_range()
        self._ev_sig = None
        self._pv_sig = None
        self._pv_layer_sig = None
        self.player.stop_all()
        self._active_audio.clear()
        self._slots.clear()
        self._redraw()
        self._fill_edit()
        self._set_time(min(self.t, float(self.end_units)), force_audio=True)
        if msg:
            if synced:
                parts = []
                for t, n in synced:
                    parts.append("EVT %d（%d 个 key）" % (t, n) if n
                                 else "EVT %d（已一致）" % t)
                msg += "；已同步变体 " + "、".join(parts)
            self._msg(msg + "（未保存）")

    def _on_revert_key(self):
        if self.sel_key is None or self.prog is None or self.entry_index is None \
                or self.entry_index < 0:
            return
        tt, ki = self.sel_key
        o = self.orig.get((tt, ki))
        if o is None:
            return
        key = self.prog.nodes[tt].keys[ki]
        key.t0, key.t1 = o
        self._after_edit("已还原 TT%02d key#%d" % (tt, ki), sel=(tt, ki))

    def _on_revert_all(self):
        if self.prog is None or self.entry_index is None or self.entry_index < 0:
            return
        n = 0
        for tt, node in enumerate(self.prog.nodes):
            for ki, key in enumerate(node.keys):
                o = self.orig.get((tt, ki))
                if o is not None and (key.t0, key.t1) != o:
                    key.t0, key.t1 = o
                    n += 1
        self._after_edit("已还原全部修改（%d 个 key）" % n)

    def _dirty_keys(self):
        n = 0
        if self.prog is not None:
            for tt, node in enumerate(self.prog.nodes):
                for ki, key in enumerate(node.keys):
                    o = self.orig.get((tt, ki))
                    if o is not None and (key.t0, key.t1) != o:
                        n += 1
        return n

    def _entry_dirty_count(self, info) -> int:
        """条目相对原始 key 时间窗的改动 key 数（含被同步的变体条目）。"""
        if info is None or info.prog is None or info.extra or info.index is None \
                or info.index < 0:
            return 0
        orig = self.entry_orig.get(info.index)
        if orig is None:
            return 0
        n = 0
        for tt, node in enumerate(info.prog.nodes):
            for ki, key in enumerate(node.keys):
                o = orig.get((tt, ki))
                if o is not None and (key.t0, key.t1) != o:
                    n += 1
        return n

    def _dirty_entries(self):
        """所有有改动的条目（含被同步的变体）：[(EntryInfo, 改动 key 数), ...]"""
        out = []
        for info in self.entries:
            if info.extra or info.index is None or info.index < 0:
                continue
            n = self._entry_dirty_count(info)
            if n:
                out.append((info, n))
        return out

    # ============================================================ 保存
    def save_evt(self):
        if self.container is None:
            self._msg("尚未导入 EVT.BIN。")
            return
        dirty_entries = self._dirty_entries()
        for info, _n in dirty_entries:
            self.container.set_dec(info.index, info.prog.pack())
        dirty = sum(n for _info, n in dirty_entries)
        blob = self.container.rebuild()
        orig_path = self.container.path or ""
        base_dir = os.path.dirname(orig_path) or APP_DIR
        stem = os.path.splitext(os.path.basename(orig_path or "EVT"))[0]
        default = os.path.join(base_dir, stem + "_edited.BIN")
        p = filedialog.asksaveasfilename(
            title="保存 EVT.BIN", initialdir=base_dir,
            initialfile=os.path.basename(default),
            defaultextension=".BIN",
            filetypes=[("EVT.BIN", "*.BIN;*.bin"), ("所有文件", "*.*")])
        if not p:
            return
        try:
            with open(p, "wb") as f:
                f.write(blob)
        except Exception as e:
            messagebox.showerror("保存失败", str(e))
            return
        try:
            old_sz = os.path.getsize(orig_path) if orig_path and os.path.exists(orig_path) else 0
        except Exception:
            old_sz = 0
        entry_txt = "、".join("EVT %d×%d" % (info.index, n) for info, n in dirty_entries) \
            if dirty_entries else "无"
        messagebox.showinfo(
            "已保存",
            "已保存：%s\n大小：%d 字节（原始 %d 字节）\n修改 key 数：%d\n"
            "涉及条目：%s\n"
            "0x800 处索引外额外程序已原样保留。" % (
                p, len(blob), old_sz, dirty, entry_txt))
        self._msg("已保存 EVT.BIN → %s（修改 %d 个 key，%d 个条目：%s）" % (
            p, dirty, len(dirty_entries), entry_txt))

    # ============================================================ 关闭
    def _on_close(self):
        self.playing = False
        try:
            if getattr(self, "_timer_period", False):
                ctypes.windll.winmm.timeEndPeriod(1)
        except Exception:
            pass
        try:
            self.player.close()
        except Exception:
            pass
        self.destroy()

    # ============================================================ 冒烟
    def _smoke_run(self):
        self._smoke = True
        print("[smoke] font=%r entry_row=%r index=%r rows=%d assets=%r" % (
            self.font_family, self.entry_row, self.entry_index,
            len(self.entries), self.assets.probe()))
        target = None
        for k, e in enumerate(self.entries):
            if e.index == 10 and e.prog is not None:
                target = k
                break
        if target is not None and target != self.entry_row:
            self._select_entry(target)
        try:
            self._preload_q.join()
        except Exception:
            pass
        self._tick_stats = []
        self.t = 1.2 * UNITS_PER_SEC
        self._start_play()
        self.after(2600, self._smoke_report)

    def _smoke_report(self):
        print("[smoke] t=%.3f playing=%r active=%d slots=%r audio_label=%r backend=%r" % (
            self.t / UNITS_PER_SEC, self.playing, len(self._active_audio),
            self.player.playing_slots(), self.lbl_audio.cget("text"),
            self.player.backend))
        ts = self._tick_stats
        if len(ts) >= 2:
            dts = [(b - a) * 1000.0 for a, b in zip(ts, ts[1:])]
            print("[smoke] tick n=%d avg=%.1f ms max=%.1f ms (target 16 ms)" % (
                len(dts), sum(dts) / len(dts), max(dts)))
        self._pause_play()
        self._seek(2.0 * UNITS_PER_SEC)
        self.after(250, self._smoke_report2)

    def _smoke_report2(self):
        print("[smoke] after seek t=%.3f events_sig=%r zoom=%.2f" % (
            self.t / UNITS_PER_SEC, self._ev_sig, self._zoom))
        # 音频轨布局检查：类型分组 + 同类智能分轨（各子轨内无时间重叠）
        self._ensure_audio_layout()
        tracks = [(g["type"], g["count"], len(g["lanes"])) for g in self._audio_layout]
        viol = 0
        seen = 0
        for g in self._audio_layout:
            for lane in g["lanes"]:
                seen += len(lane)
                for a, b in zip(lane, lane[1:]):
                    if b.t0 <= a.t1:
                        viol += 1
        naud = sum(1 for e in self.events if e.audio)
        print("[smoke] audio tracks (type,count,lanes)=%r node_top=%d overlap_viol=%d seen=%d/%d" % (
            tracks, self._node_top, viol, seen, naud))
        # 静音测试（类型轨）
        self._toggle_mute(("lane", "voice"))
        print("[smoke] mute voice lane: muted=%r muted_lanes=%r active=%d label=%r" % (
            "voice" in self._muted_lanes, sorted(self._muted_lanes),
            len(self._active_audio), self.lbl_audio.cget("text")))
        self._toggle_mute(("lane", "voice"))
        print("[smoke] unmute voice lane: muted=%r active=%d label=%r" % (
            "voice" in self._muted_lanes, len(self._active_audio),
            self.lbl_audio.cget("text")))
        # 缩放测试
        self._zoom_by(2.0)
        self.after(80, self._smoke_report3)

    def _smoke_report3(self):
        print("[smoke] zoomed: zoom=%.2f" % self._zoom)
        self._fit_view()
        self.after(80, self._smoke_report4)

    def _smoke_report4(self):
        print("[smoke] fit: zoom=%.2f" % self._zoom)
        # 编辑测试：把 EVT10 的 FIN_0 key t1 改成 4.0s，应用后还原；并检查同内容变体同步
        if self.prog is not None and self.entry_index == 10:
            self._select_key(41, 0)
            self.var_t0.set("1.000")
            self.var_t1.set("4.000")
            self._on_apply_key()
            ok1 = any(e.tt == 41 and e.key_index == 0 and e.t1 == 4 * 1920 - 1
                      for e in self.events)
            twins = self.twin_of.get(self.entry_index, [])
            ok3 = True
            for t in twins:
                if t == self.entry_index or t >= len(self.entries):
                    continue
                p = self.entries[t].prog
                if p is None or p.nodes[41].keys[0].t1 != 4 * 1920 - 1:
                    ok3 = False
            de = self._dirty_entries()
            print("[smoke] edit applied:", ok1, "dirty:", self._dirty_keys(),
                  "twin_synced:", ok3, "twin_of:", twins,
                  "dirty_entries:", [(i.index, n) for i, n in de])
            self._on_revert_all()
            ok2 = self._dirty_keys() == 0 and not self._dirty_entries()
            ok4 = True
            for t in twins:
                if t == self.entry_index or t >= len(self.entries):
                    continue
                p = self.entries[t].prog
                _o = self.entry_orig.get(t, {}).get((41, 0))
                _exp = _o[1] if _o else 5 * 1920 - 1
                if p is None or p.nodes[41].keys[0].t1 != _exp:
                    ok4 = False
            print("[smoke] revert all:", ok2, "twin_reverted:", ok4)
        print("[smoke] SMOKE OK")
        self.after(150, self._on_close)


def _wav_bytes(pcm: list[int], rate: int) -> bytes:
    import io
    import struct
    import wave
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(struct.pack("<%dh" % len(pcm), *pcm))
    return buf.getvalue()


# ====================================================================== 自检
def run_selftest(args) -> int:
    settings = EvtStudioApp._load_settings()
    evt_path = args.evt or settings.get("evt", "")
    if not evt_path or not os.path.exists(evt_path):
        print("SELFTEST: 缺少 EVT.BIN（用 --evt 指定）")
        return 2
    print("SELFTEST evt:", evt_path)
    raw = open(evt_path, "rb").read()
    c = EvtContainer(evt_path)
    failed = 0

    def chk(name, cond, info=""):
        nonlocal failed
        print("  [%s] %s %s" % ("PASS" if cond else "FAIL", name, info))
        if not cond:
            failed += 1

    chk("entries==63", c.count == 63, str(c.count))
    chk("extra present", bool(c.extra), "%d B" % len(c.extra))
    chk("rebuild identical", c.rebuild() == raw,
        "%d vs %d" % (len(c.rebuild()), len(raw)))
    ep = c.extra_program()
    chk("extra program parsed", ep is not None and len(ep.nodes) > 0)

    # 条目 10 = TOMA FIN
    prog10 = c.program(10)
    ev10 = extract_events(prog10)
    chk("entry10 nodes==46", len(prog10.nodes) == 46, str(len(prog10.nodes)))
    chk("auto_end==26688", auto_end_units(prog10) == 26688,
        str(auto_end_units(prog10)))
    fin0 = [e for e in ev10 if e.op == 0x14 and e.t0 == 1920 and e.t1 == 8639]
    chk("FIN_0 window 1920-8639", bool(fin0))
    fin1 = [e for e in ev10 if e.op == 0x14 and e.t0 == 13056 and e.t1 == 15935]
    chk("FIN_1 window 13056-15935", bool(fin1))
    fin2 = [e for e in ev10 if e.op == 0x14 and e.t0 == 17792 and e.t1 == 23039]
    chk("FIN_2 window 17792-23039", bool(fin2))

    # 资产
    hints = autodetect(evt_path)
    a = Assets(dat_path=settings.get("dat") or hints.get("dat"),
               psnd_path=settings.get("psnd") or hints.get("psnd"),
               bgm_path=settings.get("bgm") or hints.get("bgm"),
               grp_path=settings.get("grp") or hints.get("grp"),
               at3tool=settings.get("at3tool") or hints.get("at3tool")).load()
    pr = a.probe()
    print("  assets:", pr)
    chk("dat loaded", pr["dat"] and pr["cues"] == 3013, str(pr["cues"]))
    chk("evt cue tbl == 250", pr["evt_cue_tbl"] == 250, str(pr["evt_cue_tbl"]))
    chk("evt bgm tbl == [11,13,12,0]", pr["evt_bgm_tbl"] == [11, 13, 12, 0],
        str(pr["evt_bgm_tbl"]))
    ev10b = extract_events(prog10, a)
    fin0b = [e for e in ev10b if e.op == 0x14 and e.t0 == 1920 and e.t1 == 8639]
    chk("FIN_0 cue==1129 name",
        bool(fin0b) and fin0b[0].audio and fin0b[0].audio.get("cue") == 1129
        and fin0b[0].audio.get("name") == "VCE_TOMA_FIN_0",
        str(fin0b[0].audio) if fin0b else "")
    if pr["dat"] and pr["psnd"]:
        smp = a.cue_audio(1129)
        chk("cue1129 decoded", bool(smp) and 3.5 < smp[0]["duration"] < 4.0,
            "%.3fs" % (smp[0]["duration"] if smp else 0))
    # 2D 贴图（op0x0c 状态 + op0x0d 绘制 → EVS kind6 → GRP 条目号）与粒子（EVS kind8 → PTC id）
    tex_evs = [e for e in ev10b
               if e.op in (0x0C, 0x0D) and e.fx and e.fx.get("kind") == "texture"]
    ptc_evs = [e for e in ev10b if e.fx and e.fx.get("kind") == "ptc"]
    grps = sorted({e.fx.get("grp") for e in tex_evs if e.fx.get("grp") is not None})
    chk("EVT10 texture fx GRP#792", 792 in grps, "grp=%s n=%d" % (grps, len(tex_evs)))
    chk("EVT10 ptc fx id=916",
        any(e.fx.get("id") == 916 for e in ptc_evs), "n=%d" % len(ptc_evs))
    draws = [e for e in tex_evs if e.op == 0x0D]
    states = [e for e in tex_evs if e.op == 0x0C]
    chk("EVT10 2D draw events==2", len(draws) == 2, str(len(draws)))
    chk("EVT10 2D state events==2", len(states) == 2, str(len(states)))
    chk("EVT10 2D draw has rect/pos/scale",
        bool(draws) and all(e.fx.get("rect") is not None and
                            e.fx.get("pos") is not None and
                            e.fx.get("scale") is not None for e in draws),
        repr(draws[0].fx.get("pos")) if draws else "")
    if pr.get("grp"):
        import tempfile as _tf
        _tdir = os.path.join(_tf.gettempdir(), "evtstudio_selftest")
        _ti = a.grp_texture(792, _tdir)
        chk("GRP#792 texture decoded",
            bool(_ti) and _ti.get("w") == 128 and _ti.get("h") == 128
            and os.path.exists(_ti.get("path", "")), str(_ti))
        r0 = a.grp_textures.texinfo(792).to_rgba() if a.grp_textures is not None else None
        chk("GRP#792 rgba==128x128", bool(r0) and r0[0] == 128 and r0[1] == 128,
            repr((r0[0], r0[1])) if r0 else "")
    # 2D 合成语义（headless，不经 Tk）
    if _PILImage is not None:
        try:
            d = EvtStudioApp.__new__(EvtStudioApp)
            d.assets = a
            d._2d_cache = {}
            d._tex_rgba = {}
            d._grp_pil_cache = {}
            d._rect_alpha_cache = {}
            base = _PILImage.new("RGBA", (8, 8), (26, 28, 34, 255))
            p_add = d._apply_fade(base.copy(), {"type": 2, "a": 95, "r": 32, "g": 32, "b": 32}).convert("RGB").getpixel((4, 4))
            chk("fade type2 additive", abs(p_add[0] - 38) <= 1 and abs(p_add[1] - 40) <= 1, str(p_add))
            p_al = d._apply_fade(base.copy(), {"type": 1, "a": 128, "r": 32, "g": 32, "b": 32}).convert("RGB").getpixel((4, 4))
            chk("fade type1 alpha", abs(p_al[0] - 29) <= 1 and abs(p_al[1] - 30) <= 1, str(p_al))
            ev10c = extract_events(prog10, a)
            f10 = [e for e in ev10c if e.op == 0x0E]
            chk("EVT10 fade has type 0/1", bool(f10) and all(e.fade and e.fade.get("type") in (0, 1) for e in f10)
                and any(e.fade.get("type") == 1 for e in f10), str(sorted({e.fade.get("type") for e in f10 if e.fade})))
            ev18 = extract_events(c.program(18), a)
            chk("EVT18 fade has type2", any(e.fade and e.fade.get("type") == 2 for e in ev18))
            d.events = ev10c
            items, layers, fades, _ = d._preview_items(round(2.4 * UNITS_PER_SEC))
            p1 = d._compose_layers(items).convert("RGB").getpixel((240, 136))
            chk("eid10@2.4 bg only (792 invisible)", p1 == (26, 28, 34), str(p1))
            items, layers, fades, _ = d._preview_items(round(5.2 * UNITS_PER_SEC))
            p2 = d._compose_layers(items).convert("RGB").getpixel((240, 136))
            chk("eid10@5.2 fade overlay", abs(p2[0] - 84) <= 3 and abs(p2[1] - 86) <= 3 and abs(p2[2] - 90) <= 3, str(p2))
            d.events = extract_events(c.program(14), a)
            items, layers, fades, _ = d._preview_items(round(1.8 * UNITS_PER_SEC))
            im3 = d._compose_layers(items).convert("RGB")
            px = im3.load()
            red = sum(1 for yy in range(0, 272, 4) for xx in range(0, 480, 4)
                      if px[xx, yy][0] > px[xx, yy][1] + 25)
            chk("eid14@1.8 texture drawn", red > 400, "redish=%d layers=%d" % (red, len(layers)))
            # ---- 音频类型分轨 + 同类智能分轨
            _lay10, _r10, _nt10 = build_audio_layout(ev10c)
            chk("audio tracks EVT10 types",
                [g["type"] for g in _lay10] == ["bgm", "voice", "hit", "char", "common"],
                str([g["type"] for g in _lay10]))
            chk("audio tracks EVT10 lanes", [len(g["lanes"]) for g in _lay10] == [0, 1, 2, 3, 2],
                str([len(g["lanes"]) for g in _lay10]))
            chk("audio tracks EVT10 node_top==230", _nt10 == 230, str(_nt10))
            _lay14, _r14, _nt14 = build_audio_layout(extract_events(c.program(14), a))
            chk("audio tracks EVT14 lanes & label",
                [len(g["lanes"]) for g in _lay14] == [0, 1, 2, 5, 1]
                and any(g["type"] == "char" and g["label"] == "♪ 角色 SE·ステイル" for g in _lay14),
                str([(g["type"], len(g["lanes"]), g["label"]) for g in _lay14]))
            _lay18, _r18, _nt18 = build_audio_layout(ev18)
            chk("audio tracks EVT18 char lanes==11",
                [len(g["lanes"]) for g in _lay18] == [0, 1, 11]
                and any(g["type"] == "char" and "一方通行" in g["label"] for g in _lay18),
                str([len(g["lanes"]) for g in _lay18]))
            _lay16, _r16, _nt16 = build_audio_layout(extract_events(c.program(16), a))
            chk("audio tracks EVT16 types/lanes",
                [g["type"] for g in _lay16] == ["bgm", "voice", "char", "common"]
                and [len(g["lanes"]) for g in _lay16] == [0, 1, 3, 1]
                and any(g["type"] == "char" and g["label"] == "♪ 角色 SE·神裂" for g in _lay16),
                str([(g["type"], len(g["lanes"])) for g in _lay16]))
            # 全 EVT 条目：每个音频事件恰好入一条子轨，且各子轨内无时间重叠
            _viol = 0
            _seen = 0
            _na = 0
            _bad = []
            for _i in range(c.count):
                if not c.entries[_i].dec:
                    continue
                _evs = extract_events(c.program(_i), a)
                _n = sum(1 for e in _evs if e.audio)
                _na += _n
                _ly, _, _ = build_audio_layout(_evs)
                _s = 0
                for g in _ly:
                    for lane in g["lanes"]:
                        _s += len(lane)
                        for x_, y_ in zip(lane, lane[1:]):
                            if y_.t0 <= x_.t1:
                                _viol += 1
                _seen += _s
                if _s != _n:
                    _bad.append(_i)
            chk("audio lanes non-overlap & complete (all EVTs)",
                _viol == 0 and _seen == _na and _na == 763 and not _bad,
                "viol=%d seen=%d/%d bad=%s" % (_viol, _seen, _na, _bad[:5]))
            # 类型判定与静音过滤
            chk("audio type_of samples",
                audio_type_of(type("X", (), {"audio": {"kind": "bgm"}})()) == "bgm"
                and audio_type_of(type("X", (), {"audio": {"name": "VCE_TOMA_FIN_0"}})()) == "voice"
                and audio_type_of(type("X", (), {"audio": {"name": "SE_HIT_BLOW_A"}})()) == "hit"
                and audio_type_of(type("X", (), {"audio": {"name": "SE_TOMA_ATK_DASH"}})()) == "char"
                and audio_type_of(type("X", (), {"audio": {"name": "SE_SWING_BLOW_A"}})()) == "common")
            _vev = [e for e in ev10c if e.audio and audio_type_of(e) == "voice"][0]
            d._muted_lanes = {"voice"}
            d._mute_all = False
            d._muted_tts = set()
            _m1 = d._is_muted(_vev)
            d._muted_lanes = {"hit"}
            _m2 = d._is_muted(_vev)
            d._muted_lanes = set()
            chk("audio track mute filter", _m1 and (not _m2) and (not d._is_muted(_vev)),
                "%r %r" % (_m1, _m2))
            # ---- 引擎声像/衰减模型（EBOOT SND_Sub_E500）+ 混音左右平衡
            from evt_timeline import engine_vol_pan
            from evt_audio import _balance
            _e = [engine_vol_pan(100, 100, 127), engine_vol_pan(80, 100, 127),
                  engine_vol_pan(70, 20, 127), engine_vol_pan(70, 40, 127),
                  engine_vol_pan(100, 100, 110)]
            chk("engine vol/pan model",
                _e == [(127, 64), (114, 77), (57, 32), (70, 45), (110, 64)],
                str(_e))
            _ev14 = extract_events(c.program(14), a)
            _se14 = [e for e in _ev14 if e.audio and e.audio.get("kind") == "cue"
                     and e.audio.get("cue_is_se")]
            _vo14 = [e for e in _ev14 if e.audio and e.audio.get("kind") == "cue"
                     and not e.audio.get("cue_is_se")]
            _g14 = sorted(round(e.audio.get("gain", 0.0), 3) for e in _se14)
            chk("engine gains on EVT14 SE/voice",
                len(_se14) == 15 and len(_vo14) == 4
                and any(abs(g - 0.504) < 0.002 for g in _g14)
                and all(e.audio.get("eng_pan") == 64 for e in _vo14)
                and all(e.audio.get("cue_vol") == 127 for e in _se14 + _vo14),
                "se=%d vo=%d gains=%s" % (len(_se14), len(_vo14), _g14))
            _bl = [_balance(1.0, 64), _balance(1.0, 0), _balance(1.0, 127),
                   _balance(0.5, 60)]
            chk("audio balance/pan",
                _bl == [(256, 256), (256, 0), (0, 256), (128, 120)], str(_bl))
        except Exception as _e:
            chk("2D preview selftest", False, repr(_e))
    # 编辑往返：改 FIN_0 的 t1 再还原
    key = prog10.nodes[41].keys[0]
    o0, o1 = key.t0, key.t1
    key.t0, key.t1 = 1920, 4 * 1920 - 1
    packed = prog10.pack()
    from evt_format import EvtProgram
    p2 = EvtProgram.parse(packed)
    k2 = p2.nodes[41].keys[0]
    chk("edit pack/parse roundtrip", (k2.t0, k2.t1) == (1920, 4 * 1920 - 1),
        "(%d,%d)" % (k2.t0, k2.t1))
    key.t0, key.t1 = o0, o1
    # 重建（带修改）后重新加载验证
    c2 = EvtContainer(evt_path)
    p3 = c2.program(10)
    p3.nodes[41].keys[0].t0 = 1920
    p3.nodes[41].keys[0].t1 = 5 * 1920 - 1
    c2.set_dec(10, p3.pack())
    blob2 = c2.rebuild()
    c3 = EvtContainer(blob=blob2)
    k3 = c3.program(10).nodes[41].keys[0]
    chk("rebuild preserves edit",
        (k3.t0, k3.t1) == (1920, 5 * 1920 - 1), "(%d,%d)" % (k3.t0, k3.t1))
    chk("rebuild keeps extra", c3.extra == c.extra)
    chk("rebuild non-empty", len(blob2) > 200000, "%d B" % len(blob2))
    # 同内容变体条目（FIN 左右机位：EVS 11/12 = EVT 10/11）
    tw = find_twin_groups(c)
    chk("twin groups (FIN variants)",
        tw.get(10) == [10, 11] and tw.get(12) == [12, 13]
        and tw.get(36) == [36, 37] and len(tw) == 14
        and all(61 not in g and 62 not in g for g in tw.values()),
        "groups=%d sample=%s" % (len(tw), sorted(tw.items())[:3]))
    c4 = EvtContainer(evt_path)
    _pA = c4.program(10)
    _pB = c4.program(11)
    _eA = capture_entry_orig(_pA)
    _eB = capture_entry_orig(_pB)
    chk("twin orig capture", _eA == _eB and len(_eA) == 164,
        "len=%d/%d" % (len(_eA), len(_eB)))
    _pA.nodes[41].keys[1].t0 = 8832          # FIN_1 起点 6.8s → 4.6s
    _n = sync_program_keys(_pA, _pB)
    chk("sync twin keys", _n >= 1
        and _pB.nodes[41].keys[1].t0 == 8832
        and _pB.nodes[41].keys[1].t1 == _pA.nodes[41].keys[1].t1,
        "changed=%d t0=%d" % (_n, _pB.nodes[41].keys[1].t0))
    c4.set_dec(10, _pA.pack())
    c4.set_dec(11, _pB.pack())
    _blob4 = c4.rebuild()
    c5 = EvtContainer(blob=_blob4)
    chk("rebuild saves both twins",
        c5.program(10).nodes[41].keys[1].t0 == 8832
        and c5.program(11).nodes[41].keys[1].t0 == 8832
        and c5.extra == c.extra and len(_blob4) > 200000,
        "len=%d" % len(_blob4))
    print("SELFTEST:", "OK" if failed == 0 else "FAILED %d" % failed)
    return 0 if failed == 0 else 1


def main():
    ap = argparse.ArgumentParser(description="EVTStudio — EVT 时间轴预览/编辑器")
    ap.add_argument("--evt", help="EVT.BIN 路径（可选）")
    ap.add_argument("--selftest", action="store_true", help="无窗口自检")
    ap.add_argument("--smoke", action="store_true", help="GUI 冒烟测试（自动播放/编辑/退出）")
    args = ap.parse_args()
    if args.selftest:
        sys.exit(run_selftest(args))
    app = EvtStudioApp()
    if args.evt:
        app.settings["evt"] = args.evt
    if args.smoke:
        app.after(200, lambda: app._load_container(args.evt or app.settings.get("evt", "")))
        app.after(3600, app._smoke_run)
    app.mainloop()


if __name__ == "__main__":
    main()
