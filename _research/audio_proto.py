#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""EVT 预览器/编辑器 —— 音频资产解析原型（纯 Python 3.13 标准库，自包含）。

覆盖「魔法禁书目录」PSP（UJS00329）全部音频相关资产：

  1. DAT.BIN 容器 + 自定义 Shade LZ/RLE 编解码（成员解压/回写）
  2. EVT 声音表        (DAT 成员 45 = 2File44，540 B：BGM 4 项 + SE/语音 250 项)
  3. DAT10 cue 表      (DAT 成员 11 = 2File10，48,896 B：3013 条 16 B cue + 41 条 BGM 属性)
  4. PSPSND.BIN 容器   (2125 条目：PPHD/PPPG/PPTN/PPVA + 样本记录表)
  5. cue → 音频 解析   (kind=0 按音符区间匹配 tone；kind=1 直接取 PPVA 记录号)
  6. PS-ADPCM(VAG) 解码 + WAV 写出
  7. PSPBGM.BIN 容器   (40 轨 AT3/ATRAC3；提取 .at3 并调用外部 at3tool 解码)

本文件是「原型 / 参考实现」：正式模块 evt_assets.py 可直接整理本文件中的解析类与函数，
自测逻辑（run_selftest / main）可留在 _research 或裁剪后保留。所有结论与实测数值见
同目录 audio_spec.md。

用法::

    python audio_proto.py [--out DIR] [--csv PATH | --no-csv] [--skip-bgm]
                          [--dat PATH] [--psnd PATH] [--bgm PATH] [--at3tool PATH]

自测会：
  * 校验 Shade codec 往返、DAT 60 个成员与解包目录 2File(m-1) 逐字节一致；
  * 打印 EVT 声音表 table0/table1 并核对关键项；
  * 解析 cue 表、PSPSND（section/样本/循环点/标记统计/desc2 头/PPVA base=1）；
  * 对 cue 1129、60、201、546、76(EVT idx15)、402(EVT idx165)、0、2、377、202
    做 cue→section→record→VAG→PCM→WAV 全链路测试，输出时长/RMS/peak；
  * 对 3013 条 cue 做全量映射，并与 IndexPSPSNDEditor 生成的
    DAT12_to_PSPSND.csv 逐条对照（CSV 对应原版 PSPSND.BIN；修复版重编码了
    section 0/19/21/25 的 23 个样本，故 CSV 对照自动改用原版）；
  * 提取 BGM track 0/11 为 .at3，调用 at3tool 解码为 WAV 并校验（at3tool 缺失则跳过）。

写入范围：本文件只读外部资产；除 --out 指定目录（默认 _research/out/）外不写任何文件。
"""

from __future__ import annotations

import argparse
import array
import math
import os
import shutil
import struct
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from typing import Iterator, Sequence

__all__ = [
    # 常量 / 路径
    "CN_DAT_PATH", "JP_DAT_PATH", "UNPACK_DAT_DIR", "PSPSND_MOD_PATH", "PSPSND_ORIG_PATH",
    "PSPBGM_PATH", "AT3TOOL_PATH", "DAT12_PSPSND_CSV", "DAT12_PSPBGM_CSV",
    "EVT_SOUND_MEMBER", "CUE_TABLE_MEMBER", "CUE_KIND_SE", "CUE_KIND_VOICE",
    # codec
    "shade_decode", "shade_encode",
    # 通用容器 / 表
    "ContainerEntry", "ShadeContainer", "parse_container", "load_container",
    "ShadeTable", "parse_shade_table",
    # DAT
    "DatArchive", "load_dat",
    # EVT 声音表
    "EvtSoundTable", "parse_evt_sound_table", "load_evt_sound_table",
    # cue 表
    "Cue", "BgmAttr", "CueTable", "parse_cue_table", "load_cue_table",
    # PSPSND
    "SampleRecord", "Tone", "Program", "PsndSection", "CueResolution",
    "CueResolver", "PspsndArchive", "load_pspsnd", "resolve_cue",
    # VAG / WAV
    "VAG_COEF", "VagFlagScan", "scan_vag_flags", "decode_vag", "to_wav",
    "write_wav", "pcm_rms_peak",
    # BGM
    "At3Info", "parse_at3_info", "BgmArchive", "load_bgm",
    "extract_bgm_track", "decode_bgm_with_at3tool",
    # 自测
    "run_selftest", "main",
]

# ===========================================================================
# 0. 默认路径与常量（均可用命令行参数覆盖）
# ===========================================================================

_SERIES_DIR = r"E:\PPSSPP\魔法禁书目录系列"
#: 汉化版（CN）DAT.BIN：595,968 B，成员 m ↔ 解包 2File(m-1)
CN_DAT_PATH = _SERIES_DIR + r"\魔法禁书目录[苏帕尔莎汉化组]\UJS00329\UJS00329\PSP_GAME\USRDIR\DAT.BIN"
#: 日文版（JP）DAT.BIN：591,872 B（容器头 block/unit 不同，成员内容与 CN 相同/几乎相同）
JP_DAT_PATH = _SERIES_DIR + r"\toaruPSP\PSP_GAME\USRDIR\DAT.BIN"
#: 解包目录：2File0(UNKNOWN).bin .. 2File59(UNKNOWN).bin（= DAT 成员 1..60）
UNPACK_DAT_DIR = _SERIES_DIR + r"\魔禁PSP解包\DAT"
#: 修复版 PSPSND（149,809,152 B）：section 0/19/21/25 共 23 个样本被重编码修复
#: （清除非法 0x04 flag、修正 0x01/0x07 位置、section 19 rec12 由 32,512B 扩为 48,800B），
#: 其余 2120 个 section 音频与原版逐字节一致；section 19 起后续条目偏移 +0x4000
PSPSND_MOD_PATH = _SERIES_DIR + r"\魔禁PSP解包\PSPSND\PSPSND_mod_fixed.BIN"
#: 原版 PSPSND（149,792,768 B）
PSPSND_ORIG_PATH = _SERIES_DIR + r"\魔禁PSP解包\PSPSND\PSPSND.BIN"
#: PSPBGM.BIN（22,953,984 B；40 轨 AT3）
PSPBGM_PATH = _SERIES_DIR + r"\魔禁PSP解包\PSPBGM\PSPBGM.BIN"
#: at3tool（ATRAC3 编解码；-d 解码，-repeat N 重复循环体 N 次，默认 2）
AT3TOOL_PATH = r"D:\DSHWorkplace\bgm_work\at3tool.exe"
#: 辅助对照表（IndexPSPSNDEditor 反推产物；仅自测用，运行时不需要）
DAT12_PSPSND_CSV = r"D:\DSHWorkplace\IndexPSPSNDEditor\docs\dat12\DAT12_to_PSPSND.csv"
DAT12_PSPBGM_CSV = r"D:\DSHWorkplace\IndexPSPSNDEditor\docs\dat12\DAT12_to_PSPBGM.csv"

#: EVT 声音表所在 DAT 成员（1 基）；对应解包文件 2File44
EVT_SOUND_MEMBER = 45
#: DAT10 cue 表所在 DAT 成员（1 基）；对应解包文件 2File10
CUE_TABLE_MEMBER = 11

CUE_KIND_SE = 0       #: cue.kind == 0：SE/环境音，按 note 匹配 PPTN tone 的音符区间
CUE_KIND_VOICE = 1    #: cue.kind == 1：语音，cue.note 直接是 PPVA 记录号（绝对）
_NO_SECTION = 0xFFFF  #: cue.section_id 哨兵：该 cue 没有可解析的 section
_NO_RECORD = 0xFFFFFFFF


# ===========================================================================
# 1. 小工具与 Shade LZ/RLE 编解码
# ===========================================================================

def read_file(path: str) -> bytes:
    """读入整个文件并返回 bytes。"""
    with open(path, "rb") as fh:
        return fh.read()


def _u16(data: bytes, off: int) -> int:
    return struct.unpack_from("<H", data, off)[0]


def _i16(data: bytes, off: int) -> int:
    return struct.unpack_from("<h", data, off)[0]


def _u32(data: bytes, off: int) -> int:
    return struct.unpack_from("<I", data, off)[0]


def shade_decode(src: bytes, *, limit: int = 1 << 24) -> bytes:
    """Shade 自定义 LZ/RLE 解码（DAT 成员与 EVT.BIN 条目均用此编码）。

    字节流由 token 组成，逐 token 处理（与逆向参考实现 codec.py 的 decode 等价）：

      * ``c == 0``            结束。
      * ``c & 0x80``          LZ 回引：``len = ((c >> 5) & 3) + 4``（4..7）；
                              ``dist = ((c & 0x1F) << 8) | next_byte``（1..4095）。
                              紧随其后可有若干扩展字节 ``b``，满足 ``(b & 0xE0) == 0x60``：
                              ``cnt = b & 0x1F``，若 cnt>0 则用**同一个 dist** 再追加 cnt 字节
                              （cnt==0 的扩展字节忽略）。等价于总长度 = 基础长度 + Σcnt。
                              拷贝按字节 / 字节序进行（支持 dist 与输出重叠），dist 越界补 0。
      * ``c & 0x40``          RLE：``len = (c & 0x0F) + 4``；若 ``c & 0x10`` 则 12 位长度
                              ``((c & 0x0F) << 8) | next_byte`` 再加 4；随后 1 字节填充值。
      * ``c & 0x20``          长字面量：``len = ((c & 0x1F) << 8) | next_byte``，后跟 len 字节。
      * 其它                  短字面量：``len = c & 0x1F``，后跟 len 字节。

    参数 ``limit`` 仅作防御（错误数据下防止无限扩张），超过抛 ValueError。
    """
    out = bytearray()
    n = len(src)
    t = 0
    while t < n:
        c = src[t]
        t += 1
        if c == 0:
            break
        if c & 0x80:                                   # LZ 回引
            if t >= n:
                break
            dist = ((c & 0x1F) << 8) | src[t]
            t += 1
            ln = ((c >> 5) & 3) + 4
            while t < n and (src[t] & 0xE0) == 0x60:   # 同 dist 的扩展长度块
                cnt = src[t] & 0x1F
                t += 1
                if cnt:
                    ln += cnt
            for _ in range(ln):
                k = len(out) - dist
                out.append(out[k] if 0 <= k < len(out) else 0)
        elif c & 0x40:                                 # RLE
            if c & 0x10:
                if t >= n:
                    break
                ln = ((c & 0x0F) << 8 | src[t]) + 4
                t += 1
            else:
                ln = (c & 0x0F) + 4
            if t >= n:
                break
            out.extend(bytes((src[t],)) * ln)
            t += 1
        elif c & 0x20:                                 # 长字面量
            if t >= n:
                break
            ln = ((c & 0x1F) << 8) | src[t]
            t += 1
            out.extend(src[t:t + ln])
            t += ln
        else:                                          # 短字面量
            ln = c & 0x1F
            out.extend(src[t:t + ln])
            t += ln
        if len(out) > limit:
            raise ValueError(f"shade_decode: 输出超过限制 {limit} 字节（数据损坏？）")
    return bytes(out)


def _lz_len_at(data: bytes, i: int, k: int, max_len: int) -> int:
    """返回 data[i:] 与 data[k:]（k < i）的最长匹配长度，上限 max_len。"""
    n = len(data)
    ln = 0
    while ln < max_len and i + ln < n and data[k + ln] == data[i + ln]:
        ln += 1
    return ln


def shade_encode(data: bytes, *, max_window: int = 256, min_match: int = 4,
                 max_match: int = 131) -> bytes:
    """Shade LZ/RLE 编码（贪心：只发 LZ 回引 + 短字面量，不产生 RLE/长字面量）。

    不保证与官方编码器逐字节一致、也不追求最优压缩率；保证 ``shade_decode(shade_encode(x)) == x``。
    格式约束：LZ 基础长度 4..7（token 的高 2 位），扩展块每次 +1..31 字节，故单次匹配上限取
    7 + 31*4 = 131；距离 1..4095，窗口取 256 足够（实测 48,896 B 的 cue 表压到 ~15 KB）。

    实现要点：
      * 回引搜索：在 ``[max(0, i-max_window), i)`` 内用 4 字节前缀 ``bytes.rfind`` 找最近的若干
        候选（最多 16 个），取最长匹配；匹配长度 >= 4 才发回引。
      * 字面量：每次最多 31 字节；若在字面量中途发现可回引位置则提前断开，让下一 token 走 LZ。
      * 结尾固定补 0 token。
    """
    out = bytearray()
    n = len(data)
    i = 0
    while i < n:
        best_len = 0
        best_dist = 0
        if i + min_match <= n:
            lo = max(0, i - max_window)
            prefix = data[i:i + min_match]
            hi = i + min_match - 1            # rfind 搜索 data[lo:hi]，匹配起点 <= i-1
            tries = 0
            while tries < 16:
                k = data.rfind(prefix, lo, hi)
                if k < 0:
                    break
                ln = min_match + _lz_len_at(data, i + min_match, k + min_match,
                                            max_match - min_match)
                if ln > best_len:
                    best_len, best_dist = ln, i - k
                    if ln == max_match:
                        break
                hi = k + min_match - 1
                tries += 1
        if best_len >= min_match:
            first = min(best_len, 7)
            out.append(0x80 | ((first - 4) << 5) | ((best_dist >> 8) & 0x1F))
            out.append(best_dist & 0xFF)
            rem = best_len - first
            while rem > 0:
                c = min(rem, 31)
                out.append(0x60 | c)
                rem -= c
            i += best_len
            continue
        # 短字面量（1..31 字节）
        lit = bytearray()
        while i < n and len(lit) < 31:
            if lit and i + min_match <= n:
                lo = max(0, i - max_window)
                if data.rfind(data[i:i + min_match], lo, i + min_match - 1) >= 0:
                    break
            lit.append(data[i])
            i += 1
        out.append(len(lit))
        out.extend(lit)
    out.append(0)
    return bytes(out)


# ===========================================================================
# 2. 通用「5×u32 容器 + 0x14 条目表」 (DAT / PSPSND / PSPBGM / GRP / FARC / ADV / EVT)
# ===========================================================================

@dataclass(frozen=True)
class ContainerEntry:
    """容器条目（0 基索引）。"""
    index: int
    offset: int       #: 成员在文件中的字节偏移 = (e >> shift) * block
    raw_size: int     #: 成员原始（压缩/对齐后）字节数 = (e & mask) * unit

    @property
    def end(self) -> int:
        return self.offset + self.raw_size


@dataclass(frozen=True)
class ShadeContainer:
    """「5×u32 头 + 条目表 @0x14」的 Shade 容器。

    头部 5 个小端 u32：``count, block, unit, shift, mask``；条目 1 基/0 基按调用方约定：
    第 i 个条目（0 基）位于 ``0x14 + 4*i``：``e = u32``；
    ``offset = (e >> shift) * block``，``raw_size = (e & mask) * unit``。
    （下游工具的旧文档常把条目表写成 @0x1C，那是因为头部多算了 2 个 u32；实际一律 @0x14。）
    """
    name: str
    count: int
    block: int
    unit: int
    shift: int
    mask: int
    entries: tuple[ContainerEntry, ...]
    file_size: int

    def entry(self, index: int) -> ContainerEntry:
        """取 0 基条目；越界抛 IndexError。"""
        if not 0 <= index < self.count:
            raise IndexError(f"{self.name}: 条目 {index} 越界（count={self.count}）")
        return self.entries[index]


def parse_container(data: bytes, name: str = "") -> ShadeContainer:
    """解析 5×u32 容器头与 @0x14 条目表。"""
    if len(data) < 0x14:
        raise ValueError(f"{name}: 文件过短（{len(data)} B），不是 Shade 容器")
    count, block, unit, shift, mask = struct.unpack_from("<5I", data, 0)
    if count > 1_000_000 or block == 0 or unit == 0:
        raise ValueError(f"{name}: 容器头异常 count={count} block={block} unit={unit}")
    entries = []
    for i in range(count):
        e = _u32(data, 0x14 + 4 * i)
        off = (e >> shift) * block
        size = (e & mask) * unit
        entries.append(ContainerEntry(index=i, offset=off, raw_size=size))
    return ShadeContainer(name=name, count=count, block=block, unit=unit, shift=shift,
                          mask=mask, entries=tuple(entries), file_size=len(data))


def load_container(path: str) -> ShadeContainer:
    """读文件并解析为 ShadeContainer。"""
    return parse_container(read_file(path), name=os.path.basename(path))


# ===========================================================================
# 3. DAT.BIN（成员 = Shade LZ/RLE 压缩的 2FileN 数据）
# ===========================================================================

class DatArchive:
    """DAT.BIN 归档：成员 m（1 基）解压后即解包目录的 ``2File(m-1)(UNKNOWN).bin``。

    CN 版：60 个成员（成员 45 = EVT 声音表 540 B；成员 11 = DAT10 cue 表 48,896 B）。
    成员数据惰性解压并缓存；``raw`` 给压缩态字节（可做重打包/回写）。
    """

    def __init__(self, data: bytes, *, name: str = ""):
        self.data = data
        self.name = name
        self.container = parse_container(data, name)
        self.count = self.container.count
        self._cache: dict[int, bytes] = {}

    @classmethod
    def from_file(cls, path: str) -> "DatArchive":
        return cls(read_file(path), name=os.path.basename(path))

    def entry(self, member: int) -> ContainerEntry:
        """取 1 基成员的容器条目。"""
        if not 1 <= member <= self.count:
            raise IndexError(f"{self.name}: 成员 {member} 越界（共 {self.count} 个）")
        return self.container.entry(member - 1)

    def member_raw(self, member: int) -> bytes:
        """取成员压缩态原始字节（未解压）。"""
        e = self.entry(member)
        if e.offset + e.raw_size > len(self.data):
            raise ValueError(f"{self.name}: 成员 {member} 数据越界")
        return self.data[e.offset:e.offset + e.raw_size]

    def member(self, member: int) -> bytes:
        """解压并返回成员数据（结果缓存）。"""
        cached = self._cache.get(member)
        if cached is None:
            cached = shade_decode(self.member_raw(member))
            self._cache[member] = cached
        return cached

    def iter_members(self) -> Iterator[tuple[int, bytes]]:
        """依次产出 ``(member, 解压数据)``，member 从 1 开始。"""
        for m in range(1, self.count + 1):
            yield m, self.member(m)


def load_dat(path: str) -> DatArchive:
    """读入并解析 DAT.BIN。"""
    return DatArchive.from_file(path)


# ===========================================================================
# 4. 通用 Shade 数据表（2File 系列 / EVT 声音表 / DAT10 / DAT12 等）
# ===========================================================================

@dataclass(frozen=True)
class ShadeTable:
    """Shade 数据表的通用头。

    布局（小端）::

        +0x00 u32 n_sections
        +0x04 u32 reloc_offset        重定位表偏移（u32 count + slots；0xFFFFFFFF/0 表示无）
        +0x08 u32 header_size         = 0x0C + 8*n_sections
        +0x0C     n_sections × (u32 offset, u32 count)   各数据段在文件中的位置/元素数
        @reloc_offset: u32 reloc_count + reloc_count × u32 slots
    """
    n_sections: int
    reloc_offset: int
    header_size: int
    sections: tuple[tuple[int, int], ...]   # (file_offset, count)
    reloc: tuple[int, ...] = ()

    def section(self, index: int) -> tuple[int, int]:
        """取第 index 段的 ``(file_offset, count)``。"""
        if not 0 <= index < len(self.sections):
            raise IndexError(f"ShadeTable: 段 {index} 越界（共 {len(self.sections)} 段）")
        return self.sections[index]


def parse_shade_table(data: bytes) -> ShadeTable:
    """解析 Shade 数据表头。"""
    if len(data) < 0x0C:
        raise ValueError("ShadeTable: 数据过短")
    n = _u32(data, 0)
    reloc_off = _u32(data, 4)
    hdr_size = _u32(data, 8)
    if n > 4096:
        raise ValueError(f"ShadeTable: n_sections 异常 ({n})")
    sections = []
    for i in range(n):
        off = _u32(data, 0x0C + 8 * i)
        cnt = _u32(data, 0x10 + 8 * i)
        sections.append((off, cnt))
    reloc: tuple[int, ...] = ()
    if reloc_off not in (0, 0xFFFFFFFF) and reloc_off + 4 <= len(data):
        rc = _u32(data, reloc_off)
        if rc <= 65536 and reloc_off + 4 + 4 * rc <= len(data):
            reloc = struct.unpack_from(f"<{rc}I", data, reloc_off + 4)
    return ShadeTable(n_sections=n, reloc_offset=reloc_off, header_size=hdr_size,
                      sections=tuple(sections), reloc=reloc)


# ===========================================================================
# 5. EVT 声音表（DAT 成员 45 = 2File44，540 B）
# ===========================================================================

@dataclass(frozen=True)
class EvtSoundTable:
    """EVT 声音表（EVT 脚本通过「BGM 槽位」与「SE/语音索引」引用 cue）。

    实测布局（CN 版成员 45，540 B）::

        头部 7×u32: n_sections=2, reloc@0x218, hdr_size=0x1C,
                    desc0=(0x1C, 4), desc1=(0x24, 250)
        +0x1C  4 × i16    = table0，BGM 槽位 → cue id：[11, 13, 12, 0]
                           （= BGM_INDEX_FINISH, BTLLOST, BTLWON, TITLE）
        +0x24  250 × i16  = table1，SE/语音索引 idx → cue id
                           （idx30=1129 VCE_TOMA_FIN_0、idx31=1130、idx32=1131、
                             idx40..42=1139..1141、idx15=76、idx165=402；末尾 idx249=0 哨兵）
        @0x218 重定位表：u32 count=0；文件末尾 4 字节 0 填充（0x21C..0x220? 实为 540B 尾部）
    """
    table: ShadeTable
    table0: tuple[int, ...]   #: BGM 槽位表（4×i16）
    table1: tuple[int, ...]   #: SE/语音索引表（250×i16，idx→cue id）
    raw_size: int

    @property
    def bgm(self) -> tuple[int, ...]:
        """别名：BGM 槽位表（= table0）。"""
        return self.table0

    @property
    def se(self) -> tuple[int, ...]:
        """别名：SE/语音索引表（= table1）。"""
        return self.table1

    def cue_for_index(self, index: int) -> int:
        """SE/语音索引 idx（0..249）→ cue id。越界抛 IndexError。"""
        if not 0 <= index < len(self.table1):
            raise IndexError(f"EVT SE 索引 {index} 越界（共 {len(self.table1)} 项）")
        return self.table1[index]

    def index_for_cue(self, cue_id: int) -> list[int]:
        """反向查找：cue id 出现在哪些 SE/语音索引上（可能有多个）。"""
        return [i for i, v in enumerate(self.table1) if v == cue_id]

    def bgm_cue(self, slot: int) -> int:
        """BGM 槽位（0..3）→ cue id。"""
        if not 0 <= slot < len(self.table0):
            raise IndexError(f"EVT BGM 槽位 {slot} 越界（共 {len(self.table0)} 项）")
        return self.table0[slot]


def parse_evt_sound_table(data: bytes) -> EvtSoundTable:
    """解析 EVT 声音表（成员 45 / 2File44 解压后的 540 B）。"""
    table = parse_shade_table(data)

    def _read_i16s(section: int) -> tuple[int, ...]:
        off, cnt = table.section(section)
        if off + 2 * cnt > len(data):
            raise ValueError(f"EVT 声音表: 段 {section} 越界 (off=0x{off:X}, count={cnt})")
        return struct.unpack_from(f"<{cnt}h", data, off)

    table0 = _read_i16s(0) if len(table.sections) >= 1 else ()
    table1 = _read_i16s(1) if len(table.sections) >= 2 else ()
    return EvtSoundTable(table=table, table0=table0, table1=table1, raw_size=len(data))


def load_evt_sound_table(dat: DatArchive, member: int = EVT_SOUND_MEMBER) -> EvtSoundTable:
    """从 DAT 读取并解析 EVT 声音表（默认成员 45）。"""
    return parse_evt_sound_table(dat.member(member))


# ===========================================================================
# 6. DAT10 cue 表（DAT 成员 11 = 2File10，48,896 B）
# ===========================================================================

@dataclass(frozen=True)
class Cue:
    """DAT10 中的一条 16 B cue（8×u16）。"""
    index: int        #: cue id（DAT10 记录号；EVT 表里存的就是这个值）
    section_id: int   #: PSPSND section 号（1 基）；0xFFFF = 没有 section（哨兵/结束）
    kind: int         #: 0 = SE/环境音；1 = 语音
    prgno: int        #: 程序号（实测恒 0）
    note: int         #: kind=0：要匹配的 note 值；kind=1：PPVA 记录号（绝对）
    unk8: int         #: 实测恒 0
    volume: int       #: 音量（100 / 200）
    pitch: int        #: 音高（127 = 原速）
    unk14: int        #: 实测恒 0

    @property
    def section_idx(self) -> int:
        """PSPSND 0 基条目号（= section_id - 1）；无 section 时返回 -1。"""
        return -1 if self.section_id == _NO_SECTION else self.section_id - 1


@dataclass(frozen=True)
class BgmAttr:
    """DAT10 第二段：BGM 属性表（41 条 16 B；供 SND_Init 播放 BGM 前设置音量等）。

    实测：rec i (0..39) = (bgm_id=i+1, kind=0, unk4=0, note=455, 其余 0)；rec40 = (0xFFFF, ...)。
    """
    index: int
    bgm_id: int
    kind: int
    unk4: int
    note: int
    unk10: int
    volume: int
    pitch: int
    unk14: int

    @property
    def is_end(self) -> bool:
        return self.bgm_id == 0xFFFF


@dataclass(frozen=True)
class CueTable:
    """DAT10 cue 表 + BGM 属性表。

    实测头（7×u32）::

        [2, 0xBEFC, 0x1C, 0xBC6C, 41, 0x1C, 3013]
         n   reloc  hdr   bgm_off bgm_n cue_off cue_n

    * cue 表：@0x1C，3013 × 16 B（到 0xBC6C）；记录结构 = 8×u16（见 Cue）。
    * BGM 属性表：@0xBC6C，41 × 16 B（40 条 + 0xFFFF 结束）。
    * 重定位表：@0xBEFC（count=0，文件到此结束，共 48,896 B）。
    """
    header: tuple[int, ...]
    table: ShadeTable
    cues: tuple[Cue, ...]
    bgm_attrs: tuple[BgmAttr, ...]
    raw_size: int

    def __len__(self) -> int:
        return len(self.cues)

    def cue(self, cue_id: int) -> Cue:
        """取 cue id 对应的 Cue；越界抛 IndexError。"""
        if not 0 <= cue_id < len(self.cues):
            raise IndexError(f"cue {cue_id} 越界（共 {len(self.cues)} 条）")
        return self.cues[cue_id]


def parse_cue_table(data: bytes) -> CueTable:
    """解析 DAT10（成员 11 / 2File10 解压后的 48,896 B）。"""
    if len(data) < 0x20:
        raise ValueError("cue 表: 数据过短")
    header = struct.unpack_from("<7I", data, 0)
    table = parse_shade_table(data)
    bgm_off, bgm_cnt, cue_off, cue_cnt = header[3], header[4], header[5], header[6]
    # 头字段正常时直接按头解析；异常时退回 Shade 表头（段 0 = BGM 属性，段 1 = cue）
    if not (cue_cnt and 0 <= cue_off and cue_off + 16 * cue_cnt <= len(data)):
        if len(table.sections) >= 2:
            cue_off, cue_cnt = table.sections[1]
            bgm_off, bgm_cnt = table.sections[0]
        else:
            raise ValueError("cue 表: 无法定位 cue 段")
    if not (bgm_cnt and 0 <= bgm_off and bgm_off + 16 * bgm_cnt <= len(data)):
        if len(table.sections) >= 1:
            bgm_off, bgm_cnt = table.sections[0]
        else:
            bgm_off, bgm_cnt = 0, 0
    cues = []
    for i in range(cue_cnt):
        f = struct.unpack_from("<8H", data, cue_off + 16 * i)
        cues.append(Cue(index=i, section_id=f[0], kind=f[1], prgno=f[2], note=f[3],
                        unk8=f[4], volume=f[5], pitch=f[6], unk14=f[7]))
    bgm_attrs = []
    for i in range(bgm_cnt):
        f = struct.unpack_from("<8H", data, bgm_off + 16 * i)
        bgm_attrs.append(BgmAttr(index=i, bgm_id=f[0], kind=f[1], unk4=f[2], note=f[3],
                                 unk10=f[4], volume=f[5], pitch=f[6], unk14=f[7]))
    return CueTable(header=header, table=table, cues=tuple(cues),
                    bgm_attrs=tuple(bgm_attrs), raw_size=len(data))


def load_cue_table(dat: DatArchive, member: int = CUE_TABLE_MEMBER) -> CueTable:
    """从 DAT 读取并解析 DAT10 cue 表（默认成员 11）。"""
    return parse_cue_table(dat.member(member))


# ===========================================================================
# 7. PSPSND.BIN（PPHD / PPPG / PPTN / PPVA + 记录表 + VAG 样本）
# ===========================================================================

@dataclass(frozen=True)
class SampleRecord:
    """PPVA 记录表中的一条有效样本记录（已通过有效性过滤）。"""
    section_idx: int      #: PSPSND 0 基条目号
    record: int           #: PPVA 记录号（绝对；= CLI `--idx` / `list` 的 `#N`；CSV 的 record）
    real_index: int       #: 该 section 内第几个有效样本（0 基；= CSV 的 real_index）
    offset: int           #: 相对音频基址的字节偏移（PPVA 记录 +0x00）
    rate: int             #: 采样率（PPVA 记录 +0x04）
    size: int             #: VAG 字节数（PPVA 记录 +0x08；16 的倍数）
    abs_offset: int       #: 文件绝对偏移 = audio_base + offset
    has_loop: bool = False
    loop_start_frame: int = 0   #: 0x06 标记所在 16B 块号（相对样本起点）
    loop_end_frame: int = 0     #: 0x03 标记所在 16B 块号（相对样本起点）

    @property
    def blocks(self) -> int:
        """16 B 块数 = size // 16。"""
        return self.size // 16

    @property
    def nominal_frames(self) -> int:
        """名义采样数 = blocks * 28（每块 28 个 4bit 采样）。"""
        return self.blocks * 28

    @property
    def nominal_duration_s(self) -> float:
        """名义时长 = size / 16 * 28 / rate（CLI/dur 列/EVT 时长公式一致）。"""
        return self.nominal_frames / self.rate if self.rate else 0.0


@dataclass(frozen=True)
class Tone:
    """PPTN 中的一条 tone 记录（0x60 字节；只取解析所需字段）。

    实测字段偏移（相对 tone 记录起点）::

        +0x00 u32  sample / PPVA record（绝对记录号；0xFFFFFFFF = 占位）
        +0x04 u32  volume（100 / 64 / 0 ...）
        +0x10 u32  note_lo（音符下界；占位时 0xFFFFFFFF）
        +0x14 u32  note_hi（音符上界；占位时 0xFFFFFFFF）
    """
    index: int        #: tone 绝对编号 = tbase + p
    record: int       #: 指向的 PPVA 记录号（绝对）；0xFFFFFFFF = 占位
    volume: int
    note_lo: int
    note_hi: int
    file_offset: int = 0

    @property
    def is_placeholder(self) -> bool:
        return self.record == _NO_RECORD


@dataclass(frozen=True)
class Program:
    """PPPG 程序表里的一项（实测每个 section 恰好 1 个程序；只取解析所需字段）。

    PPPG 布局：``PPPG+0x20`` 起 128 个 u32 槽位（0xFFFFFFFF = 空），槽位值为程序记录相对
    PPHD 的偏移（通常 0x260）；程序记录 = ``+0 u32 n_tones``、``+4..+0xC = -1``、
    ``+0x10 n_tones × u32``：tone 的绝对编号（= tbase + p，即 PPTN 记录绝对号）。
    """
    slot: int            #: PPPG 槽位号（0..127）
    pphd_offset: int     #: 程序记录相对 PPHD 的偏移
    tone_ids: tuple[int, ...]  #: 程序引用的 tone 绝对编号


@dataclass
class PsndSection:
    """PSPSND 的一个 section（= 一个 0 基条目；cue.section_id - 1）。

    解析要点（与 indexpspaudio / psnd.cpp 一致）::

        entry head  (start + 0x00):  +0 nblk=2, +4 desc1(u32), +8 desc2(u32)
          desc1: off=(d1>>16)*0x20, len=(d1&0xFFFF)*0x20   → 指向 PPHD 区（通常 0x20）
          desc2: off=(d2>>16)*0x20, len=(d2&0xFFFF)*0x20   → 音频区（相对 section 起点）
        PPHD @ start+0x20（"PPHD"）: +0x10 PPPG 偏移, +0x14 PPTN 偏移, +0x18 PPVA 偏移
        PPTN: {magic, size, recsz=0x60, -1, tbase@+0x10, tlast@+0x14}；tone @ +0x20+0x60*p，
              tone 绝对编号 = tbase + p
        PPVA: {magic, size, recsz=0x10, -1, base@+0x10, last@+0x14}；记录 @ +0x20+16*(k-base)，
              k = 记录号（绝对），记录 = {u32 offset, u32 rate, u32 size, u32 -1}
        音频基址 audio_base = start + desc2_off（desc2 头可用时）；desc2 不可用时回退
              到 start + (content_len - maxend)（本作全部 2124 个 section 的 desc2 都可用）。
        样本有效性（同 CLI）：跳过 offset==0xFFFFFFFF 或 size∈{0,0xFFFFFFFF} 的记录；
              要求 offset+size <= end - audio_base（end = 下一 section 起点，末段用文件末尾）。
              **不校验 rate**（本作有 22045/16006/15997/15991/15996 等怪率）。
        注意：PPVA 记录号是**绝对**记录号；当 base != 0（本作 0 基 section 20/24/41/42，
              base=1）时，slot k 的物理位置 = PPVA+0x20+16*(k-base)，解析时按 k 遍历、按
              记录号存储，所以 cue 解析/real_index 计算不受 base 影响。
    """
    index: int
    start: int
    end: int
    content_len: int
    pphd: int
    pppg: int
    pptn: int
    ppva: int
    audio_base: int
    audio_len: int
    desc2_off: int
    desc2_len: int
    desc2_ok: bool
    record_base: int
    record_last: int
    tbase: int
    tlast: int
    tones: tuple[Tone, ...]
    programs: tuple[Program, ...]
    samples: dict[int, SampleRecord] = field(default_factory=dict)

    @property
    def sample_list(self) -> list[SampleRecord]:
        """按记录号升序的有效样本列表。"""
        return [self.samples[k] for k in sorted(self.samples)]

    @property
    def tone_map(self) -> dict[int, Tone]:
        """tone 绝对编号 → Tone。"""
        return {t.index: t for t in self.tones}

    def matching_tones(self, note: int) -> list[Tone]:
        """返回 note_lo <= note <= note_hi 的全部 tone（按 PPTN 顺序；不排除占位，解析层再过滤）。"""
        return [t for t in self.tones if t.note_lo <= note <= t.note_hi]

    def sample(self, record: int) -> SampleRecord | None:
        """按 PPVA 记录号（绝对）取有效样本；无效返回 None。"""
        return self.samples.get(record)


@dataclass(frozen=True)
class CueResolution:
    """一条 cue 命中一条样本的完整解析结果（cue→section→record→VAG 字节）。

    对应需求里的元组：``(section_1based=section_id, note, kind, section_idx, record_idx=record,
    rate, size, sample_bytes)``；另带 ``real_index``（section 内有效样本序号）与循环点。
    """
    cue_id: int
    cue: Cue
    section_id: int        #: 1 基 section_id（= section_idx + 1）
    section_idx: int       #: PSPSND 0 基条目号
    kind: int
    note: int
    record: int            #: PPVA 记录号（绝对；CLI --idx）
    real_index: int        #: section 内有效样本序号（0 基；CSV real_index）
    rate: int
    size: int
    offset: int            #: 相对 audio_base 的偏移
    abs_offset: int        #: 文件绝对偏移
    sample_bytes: bytes = b""
    has_loop: bool = False
    loop_start_frame: int = 0
    loop_end_frame: int = 0

    @property
    def blocks(self) -> int:
        return self.size // 16

    @property
    def nominal_frames(self) -> int:
        return self.blocks * 28

    @property
    def nominal_duration_s(self) -> float:
        return self.nominal_frames / self.rate if self.rate else 0.0


def _scan_loop(data: bytes, abs_off: int, size: int) -> tuple[bool, int, int]:
    """扫描一段 VAG 的块标记，返回 ``(has_loop, loop_start_frame, loop_end_frame)``。

    语义同 indexpspsnd 的 scan_loop：第一个 0x06 块为循环起点，其后第一个 0x03 块为循环终点
    （帧号 = 16 B 块序号，0 基，相对样本起点）。利用 bytes 切片在 C 层查找，避免逐帧 Python 循环。
    """
    frames = size // 16
    if frames <= 0:
        return False, 0, 0
    flags = data[abs_off + 1:abs_off + 16 * frames:16]
    s = flags.find(b"\x06")
    if s < 0:
        return False, 0, 0
    e = flags.find(b"\x03", s)
    if e < 0:
        return False, 0, 0
    return True, s, e


def _parse_psnd_section(data: bytes, index: int, start: int, end: int,
                        content_len: int) -> PsndSection | None:
    """解析单个 PSPSND section；非 PPHD/PPVA 或 maxend==0 时返回 None（同 CLI 跳过逻辑）。"""
    if start < 0 or start + 0x58 > len(data):
        return None
    if data[start + 0x20:start + 0x24] != b"PPHD":
        return None
    pphd = start + 0x20
    pppg = pphd + _u32(data, pphd + 0x10)
    pptn = pphd + _u32(data, pphd + 0x14)
    ppva = pphd + _u32(data, pphd + 0x18)
    if ppva + 0x20 > len(data) or data[ppva:ppva + 4] != b"PPVA":
        return None
    clen = content_len if content_len > 0 else (end - start)
    if start + clen > len(data) or clen <= 0:
        clen = end - start
    # --- PPVA 记录范围
    record_base = _u32(data, ppva + 0x10)
    record_last = _u32(data, ppva + 0x14)
    if record_base > record_last:
        record_base = 0
    last = min(record_last, record_base + 64)
    recs: list[tuple[int, int, int, int]] = []   # (k, offset, rate, size)
    for k in range(record_base, last + 1):
        ro = ppva + 0x20 + 16 * (k - record_base)
        if ro + 16 > len(data):
            break
        recs.append((k, _u32(data, ro), _u32(data, ro + 4), _u32(data, ro + 8)))
    # --- maxend（同 CLI：仅在 u32 offset/size 合法且 <= clen 时计入）
    maxend = 0
    for _k, o, _r, sz in recs:
        if o == _NO_RECORD or sz in (0, _NO_RECORD):
            continue
        if o + sz > clen:
            continue
        if o + sz > maxend:
            maxend = o + sz
    if maxend == 0:
        return None
    # --- desc2 音频区基址
    d2 = _u32(data, start + 8)
    d2off = (d2 >> 16) * 0x20
    d2len = (d2 & 0xFFFF) * 0x20
    d2_present = d2off >= 0x20 and d2off < clen and d2len >= 0x20
    desc2_ok = d2_present and d2off + d2len <= clen and maxend <= d2len
    audio_base = start + (d2off if desc2_ok else (clen - maxend))
    audio_len = max(0, end - audio_base)
    # --- PPTN tone 表
    tones: list[Tone] = []
    tbase = tlast = 0
    if pptn + 0x20 <= len(data) and data[pptn:pptn + 4] == b"PPTN":
        tsize = _u32(data, pptn + 4)
        tbase = _u32(data, pptn + 0x10)
        tlast = _u32(data, pptn + 0x14)
        n = (tsize - 0x18) // 0x60 if tsize >= 0x18 else 0
        n = min(n, 256)
        if tbase > tlast or tbase == _NO_RECORD:
            tbase, tlast = 0, n - 1
        # tone 记录必须落在 PPTN 与 PPVA 之间
        bound = ppva if ppva > pptn + 0x20 else len(data)
        while n > 0 and pptn + 0x20 + 0x60 * n > bound:
            n -= 1
        for p in range(n):
            off = pptn + 0x20 + 0x60 * p
            if off + 0x18 > len(data):
                break
            tones.append(Tone(index=tbase + p, record=_u32(data, off),
                              volume=_u32(data, off + 4),
                              note_lo=_u32(data, off + 0x10),
                              note_hi=_u32(data, off + 0x14),
                              file_offset=off))
    # --- PPPG 程序表
    programs: list[Program] = []
    if pppg + 0x20 <= len(data) and data[pppg:pppg + 4] == b"PPPG":
        for slot in range(128):
            so = pppg + 0x20 + 4 * slot
            if so + 4 > len(data):
                break
            po = _u32(data, so)
            if po == _NO_RECORD:
                continue
            pa = pphd + po
            if pa + 0x10 > len(data):
                continue
            nt = _u32(data, pa)
            if nt > 64 or pa + 0x10 + 4 * nt > len(data):
                continue
            ids = struct.unpack_from(f"<{nt}I", data, pa + 0x10)
            programs.append(Program(slot=slot, pphd_offset=po, tone_ids=ids))
    # --- 有效样本（同 CLI：offset+size <= end - audio_base）
    samples: dict[int, SampleRecord] = {}
    for k, o, r, sz in recs:
        if o == _NO_RECORD or sz == 0 or sz == _NO_RECORD:
            continue
        if end < audio_base:
            continue
        if o + sz > end - audio_base:
            continue
        abs_off = audio_base + o
        if abs_off + sz > len(data):
            continue
        has_loop, ls, le = _scan_loop(data, abs_off, sz)
        samples[k] = SampleRecord(section_idx=index, record=k, real_index=len(samples),
                                  offset=o, rate=r, size=sz, abs_offset=abs_off,
                                  has_loop=has_loop, loop_start_frame=ls, loop_end_frame=le)
    return PsndSection(index=index, start=start, end=end, content_len=clen, pphd=pphd,
                       pppg=pppg, pptn=pptn, ppva=ppva, audio_base=audio_base,
                       audio_len=audio_len, desc2_off=d2off, desc2_len=d2len,
                       desc2_ok=desc2_ok, record_base=record_base,
                       record_last=record_last, tbase=tbase, tlast=tlast,
                       tones=tuple(tones), programs=tuple(programs), samples=samples)


class PspsndArchive:
    """PSPSND.BIN 解析结果。

    容器（``5×u32 头 + 条目表 @0x14``，与 DAT 相同布局，参数不同）::

        CN: (count=2125, chunk=0x800, unit=64, shift=15, mask=0x7FFF)
        条目 index i（0 基）：off = (e>>15)*0x800，raw_size = (e&0x7FFF)*64
        有效 section = 条目 0..2123（共 2124 个）；条目 2124 = "PPEF " 尾标记（0x40 B）。
        注意：条目号 ≠ section_id（section_id = 条目号 + 1）。

    样本数据不复制到内存（直接切片 ``self.data``）；全量解析 ~0.2 s。
    """

    def __init__(self, data: bytes, *, name: str = ""):
        self.data = data
        self.name = name
        self.count = 0
        self.block = 0
        self.unit = 0
        self.shift = 0
        self.mask = 0
        self.entries: tuple[ContainerEntry, ...] = ()
        self.sections: dict[int, PsndSection] = {}
        self._parse()

    @classmethod
    def from_file(cls, path: str) -> "PspsndArchive":
        return cls(read_file(path), name=os.path.basename(path))

    def _parse(self) -> None:
        data = self.data
        if len(data) < 0x20:
            raise ValueError(f"{self.name}: PSPSND 过短")
        c = parse_container(data, self.name)
        self.count, self.block, self.unit, self.shift, self.mask = c.count, c.block, c.unit, c.shift, c.mask
        self.entries = c.entries
        offs = [e.offset for e in c.entries]
        raws = [e.raw_size for e in c.entries]
        for i in range(c.count):
            start = offs[i]
            if start < 0 or start >= len(data):
                continue
            end = offs[i + 1] if i + 1 < c.count else len(data)
            if end < start:
                end = start
            clen = raws[i]
            if clen == 0 or start + clen > len(data):
                clen = end - start
            sec = _parse_psnd_section(data, i, start, end, clen)
            if sec is not None:
                self.sections[i] = sec

    @property
    def section_list(self) -> list[PsndSection]:
        """按 0 基条目号升序的 section 列表。"""
        return [self.sections[k] for k in sorted(self.sections)]

    @property
    def sample_list(self) -> list[SampleRecord]:
        """全部有效样本记录（按 section、记录号升序）。"""
        out: list[SampleRecord] = []
        for sec in self.section_list:
            out.extend(sec.sample_list)
        return out

    def section(self, index: int) -> PsndSection:
        """取 0 基条目号对应的 section；不存在抛 KeyError。"""
        try:
            return self.sections[index]
        except KeyError:
            raise KeyError(f"{self.name}: 无 section {index}（0 基；有效 {len(self.sections)} 个）") from None

    def sample_bytes(self, sample: SampleRecord) -> bytes:
        """按样本记录切出 VAG 字节。"""
        return self.data[sample.abs_offset:sample.abs_offset + sample.size]

    def resolve_cue(self, cue_id: int, cue_table: CueTable, *,
                    include_data: bool = True) -> list[CueResolution]:
        """便捷方法，等价于 ``resolve_cue(cue_id, cue_table, self, include_data=...)``。"""
        return resolve_cue(cue_id, cue_table, self, include_data=include_data)


def load_pspsnd(path: str) -> PspsndArchive:
    """读入并解析 PSPSND.BIN（~0.2 s）。"""
    return PspsndArchive.from_file(path)


def resolve_cue(cue_id: int, cue_table: CueTable, psnd: PspsndArchive, *,
                include_data: bool = True) -> list[CueResolution]:
    """把 cue id 解析为音频样本（返回**列表**：一个 cue 可能命中多条记录）。

    解析语义（与 indexpspaudio 的 snd_cues / psnd.cpp 及 DAT12 笔记一致）：

      1. ``cue = cue_table.cue(cue_id)``。
      2. ``cue.section_id == 0xFFFF`` → 返回 ``[]``（哨兵/无 section）。
      3. ``section = psnd.sections.get(cue.section_id - 1)``；不存在 → ``[]``。
      4. 取候选 PPVA 记录号（均为**绝对**记录号）：
           * ``kind == 1``（语音）：``records = [cue.note]``（note 就是记录号）；
           * ``kind == 0``（SE）：``records = [t.record for t in section.tones
             if t.note_lo <= cue.note <= t.note_hi]`` —— **全匹配、不 break**，
             返回时按 tone/记录号升序。
      5. 对每个候选记录号：在 section 的有效样本表中查找（无效/占位/越界则跳过）。
      6. 命中的样本按记录号升序生成 CueResolution；``real_index`` 取自样本表
         （= section 内第几个有效样本，0 基）。

    参数 ``include_data=False`` 时不切片 VAG 字节（``sample_bytes=b""``），用于全量映射/索引。
    """
    cue = cue_table.cue(cue_id)
    if cue.section_id == _NO_SECTION:
        return []
    sec = psnd.sections.get(cue.section_id - 1)
    if sec is None:
        return []
    if cue.kind == CUE_KIND_VOICE:
        records = [cue.note]
    else:
        records = [t.record for t in sec.tones if t.note_lo <= cue.note <= t.note_hi]
    hits: list[CueResolution] = []
    for rec in records:
        s = sec.samples.get(rec)
        if s is None:
            continue
        raw = psnd.sample_bytes(s) if include_data else b""
        hits.append(CueResolution(
            cue_id=cue.index, cue=cue, section_id=cue.section_id, section_idx=sec.index,
            kind=cue.kind, note=cue.note, record=s.record, real_index=s.real_index,
            rate=s.rate, size=s.size, offset=s.offset, abs_offset=s.abs_offset,
            sample_bytes=raw, has_loop=s.has_loop,
            loop_start_frame=s.loop_start_frame, loop_end_frame=s.loop_end_frame))
    return hits


class CueResolver:
    """把 ``cue_table + psnd`` 绑定成 ``resolver(cue_id) -> list[CueResolution]`` 的小包装。"""

    def __init__(self, cue_table: CueTable, psnd: PspsndArchive):
        self.cue_table = cue_table
        self.psnd = psnd

    def __call__(self, cue_id: int, *, include_data: bool = True) -> list[CueResolution]:
        return resolve_cue(cue_id, self.cue_table, self.psnd, include_data=include_data)

    def name(self, cue_id: int) -> str:
        """无名称表时返回 ``cue#<id>``；名称请由调用方用 sndnames/CSV 叠加。"""
        return f"cue#{cue_id}"


# ===========================================================================
# 8. PS-ADPCM (VAG) 解码 + WAV 写出 + 统计
# ===========================================================================

#: 标准 PSX ADPCM 的 5 组预测系数（c1, c2），实际计算时除以 64。
VAG_COEF: tuple[tuple[int, int], ...] = (
    (0, 0), (60, 0), (115, -52), (98, -55), (122, -60),
)


@dataclass(frozen=True)
class VagFlagScan:
    """一段 VAG 的块标记扫描结果（每 16 B 块的第 2 字节 = flags）。"""
    frames: int
    counts: dict[int, int]
    loop_start_frame: int
    loop_end_frame: int
    has_loop: bool
    terminator_frame: int
    has_terminator: bool

    @property
    def last_flag(self) -> int:
        return 0


def scan_vag_flags(vag: bytes) -> VagFlagScan:
    """统计 VAG 块标记：各 flag 计数、循环区间（0x06→0x03）、终止块（0x07）。

    标记含义（PSX VAG 约定）：
      * ``0x00`` 普通块；``0x02`` 循环体；``0x01`` 倒数第二块；``0x03`` 循环终点块；
      * ``0x06`` 循环起点块；``0x07`` 一次性样本终止块（其后为 0x77 填充，不参与发声）。
    实现上先用切片取出 flags 流（C 层），再 ``find``/``count``，可安全用于全库统计。
    """
    frames = len(vag) // 16
    flags = vag[1:16 * frames:16] if frames else b""
    counts: dict[int, int] = {}
    for fl in set(flags):
        counts[fl] = flags.count(fl)
    s = flags.find(b"\x06")
    e = flags.find(b"\x03", s) if s >= 0 else -1
    has_loop = s >= 0 and e >= s
    t = flags.find(b"\x07")
    return VagFlagScan(frames=frames, counts=counts,
                       loop_start_frame=s if has_loop else 0,
                       loop_end_frame=e if has_loop else 0,
                       has_loop=has_loop,
                       terminator_frame=t, has_terminator=t >= 0)


def decode_vag(data: bytes) -> bytes:
    """把一段 PS-ADPCM (VAG) 字节解码为 PCM s16le（单声道、16 bit）字节串。

    帧格式（16 B/块，共 28 个 4bit 采样）::

        +0  1B  head = (predictor << 4) | shift（predictor 0..4，>4 时按 0 处理）
        +1  1B  flags
        +2  14B 28 个 nibble（低 nibble 在前，每字节 2 个采样）

    每采样::

        s = sign_extend(nibble << 12) >> shift
        s += (hist1 * c1 + hist2 * c2) >> 6          # c1,c2 见 VAG_COEF
        clamp(s, -32768, 32767); hist2 = hist1; hist1 = s

    结束语义（与 indexpspaudio 的 psnd.cpp 一致，可直接与 CLI dump 逐字节对上）：
      * ``flags == 0x07``：**跳过该块不发声**（其 14 B 是 0x77 填充，若解码会产生满幅噪爆），
        随后停止；因此一次性样本的实际采样数 = (blocks - 1) * 28。
      * ``flags == 0x03``：解码该块后停止（循环终点块；循环展开由调用方按
        ``loop_start_frame``/``loop_end_frame`` 处理）。
      * 其它 flags（0x00/0x02/0x01/0x04/0x06）：正常解码该块。
    样本数据尾部不足 16 B 的字节忽略。
    """
    coef = VAG_COEF
    n = len(data)
    out = array.array("h")
    hist1 = 0
    hist2 = 0
    p = 0
    while p + 16 <= n:
        flags = data[p + 1]
        if flags == 0x07:
            break
        head = data[p]
        shift = head & 0x0F
        filt = (head >> 4) & 0x0F
        if filt > 4:
            filt = 0
        c1, c2 = coef[filt]
        for i in range(p + 2, p + 16):
            b = data[i]
            for nib in (b & 0x0F, b >> 4):
                s = nib << 12
                if s & 0x8000:
                    s -= 0x10000
                s >>= shift
                s += (hist1 * c1 + hist2 * c2) >> 6
                if s > 32767:
                    s = 32767
                elif s < -32768:
                    s = -32768
                hist2 = hist1
                hist1 = s
                out.append(s)
        if flags == 0x03:
            break
        p += 16
    if sys.byteorder != "little":
        out.byteswap()
    return out.tobytes()


def pcm_rms_peak(pcm: bytes) -> tuple[float, int]:
    """计算 PCM s16le 的 RMS 与峰值绝对值（用于非静音/响度校验）。"""
    n = len(pcm) // 2
    if n == 0:
        return 0.0, 0
    a = array.array("h")
    a.frombytes(pcm[:2 * n])
    if sys.byteorder != "little":
        a.byteswap()
    ss = 0
    peak = 0
    for v in a:
        ss += v * v
        av = -v if v < 0 else v
        if av > peak:
            peak = av
    return math.sqrt(ss / n), peak


def to_wav(pcm: bytes, rate: int, *, channels: int = 1) -> bytes:
    """把 PCM s16le 字节封装成标准 44 字节头的 RIFF/WAVE（PCM 16-bit）。"""
    if rate <= 0:
        raise ValueError(f"无效采样率 {rate}")
    block_align = channels * 2
    if len(pcm) % block_align:
        raise ValueError(f"PCM 长度 {len(pcm)} 不是帧大小 {block_align} 的整数倍")
    data_size = len(pcm)
    header = struct.pack(
        "<4sI4s4sIHHIIHH4sI",
        b"RIFF", 36 + data_size, b"WAVE",
        b"fmt ", 16, 1, channels, rate, rate * block_align, block_align, 16,
        b"data", data_size,
    )
    return header + pcm


def write_wav(path: str, pcm: bytes, rate: int) -> int:
    """写出 WAV 文件（自动建目录），返回文件字节数。"""
    blob = to_wav(pcm, rate)
    d = os.path.dirname(os.path.abspath(path))
    if d:
        os.makedirs(d, exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(blob)
    return len(blob)


# ===========================================================================
# 9. PSPBGM.BIN（40 轨 AT3/ATRAC3；外部 at3tool 解码）
# ===========================================================================

@dataclass(frozen=True)
class At3Info:
    """一轨 AT3（RIFF/WAVE 封装的 ATRAC3）的元信息。"""
    riff_size: int            #: RIFF 头里的 size 字段（= 负载 - 8）
    payload_size: int         #: 完整 RIFF 文件大小 = riff_size + 8
    format_tag: int           #: 0xFFFE = WAVE_FORMAT_EXTENSIBLE；1 = PCM
    channels: int
    rate: int
    avg_bytes_per_sec: int
    block_align: int          #: ATRAC3 帧大小（本作 744 = 1 帧 2048 采样 @44100 立体声）
    valid_bits: int           #: fmt 扩展里的 wValidBitsPerSample（本作 2048，即 ATRAC3 一帧采样数）
    channel_mask: int
    guid: bytes               #: 扩展子格式 GUID（本作 ATRAC3 GUID）
    sample_count: int         #: fact 块里的总采样帧数
    loop_start: int | None    #: smpl 循环起点（采样帧，含）；无 smpl 为 None
    loop_end: int | None      #: smpl 循环终点（采样帧，含）
    data_offset: int          #: data 块负载在 RIFF 文件内的偏移
    data_size: int            #: data 块负载字节数

    @property
    def duration_s(self) -> float:
        """时长（秒）：优先 fact 样本数 / rate；否则按块数估算。"""
        if self.rate and self.sample_count:
            return self.sample_count / self.rate
        if self.rate and self.block_align:
            return (self.data_size // self.block_align) * 2048.0 / self.rate
        return 0.0

    @property
    def loop_len(self) -> int | None:
        """循环体长度（采样帧数，= loop_end - loop_start + 1）。"""
        if self.loop_start is None or self.loop_end is None:
            return None
        return self.loop_end - self.loop_start + 1


def parse_at3_info(at3: bytes) -> At3Info:
    """解析一轨 AT3 的 RIFF/WAVE 结构（fmt/fact/smpl/data 块）。

    本作 fmt 为 ``WAVE_FORMAT_EXTENSIBLE``（tag 0xFFFE，52 B）：2ch / 44100 Hz / block_align=744 /
    valid_bits=2048 / ATRAC3 GUID；fact 给总采样数；smpl 给循环区间；data 为 ATRAC3 帧流。
    """
    if len(at3) < 12 or at3[:4] != b"RIFF" or at3[8:12] != b"WAVE":
        raise ValueError("不是 RIFF/WAVE 文件（非 AT3 轨？）")
    riff_size = _u32(at3, 4)
    payload = riff_size + 8
    end = min(len(at3), payload) if payload > 0 else len(at3)
    tag = channels = rate = avg = align = bits = 0
    valid_bits = channel_mask = 0
    guid = b""
    sample_count = 0
    loop_start: int | None = None
    loop_end: int | None = None
    data_offset = 0
    data_size = 0
    pos = 12
    while pos + 8 <= end:
        cid = at3[pos:pos + 4]
        csz = _u32(at3, pos + 4)
        p = pos + 8
        if p + csz > len(at3):
            csz = len(at3) - p
        if csz < 0:
            break
        if cid == b"fmt ":
            if csz >= 16:
                tag, channels, rate, avg, align, bits = struct.unpack_from("<HHIIHH", at3, p)
            if tag == 0xFFFE and csz >= 40:
                valid_bits = _u16(at3, p + 18)
                channel_mask = _u32(at3, p + 20)
                guid = at3[p + 24:p + 40]
            else:
                valid_bits = bits
        elif cid == b"fact" and csz >= 4:
            sample_count = _u32(at3, p)
        elif cid == b"smpl" and csz >= 36:
            nloops = _u32(at3, p + 28)
            if nloops >= 1 and csz >= 60:
                loop_start = _u32(at3, p + 36 + 8)
                loop_end = _u32(at3, p + 36 + 12)
        elif cid == b"data":
            data_offset = p
            data_size = csz
        pos = p + csz + (csz & 1)
    if tag == 0:
        raise ValueError("AT3: 缺少 fmt 块")
    return At3Info(riff_size=riff_size, payload_size=payload, format_tag=tag,
                   channels=channels, rate=rate, avg_bytes_per_sec=avg,
                   block_align=align, valid_bits=valid_bits, channel_mask=channel_mask,
                   guid=guid, sample_count=sample_count, loop_start=loop_start,
                   loop_end=loop_end, data_offset=data_offset, data_size=data_size)


@dataclass(frozen=True)
class BgmTrack:
    """PSPBGM 一轨的提取结果摘要（供 UI/CLI 显示）。"""
    index: int
    raw_size: int
    at3_size: int
    info: At3Info | None


class BgmArchive:
    """PSPBGM.BIN（40 轨 AT3）。

    容器（``5×u32 头 + 条目表 @0x14``）::

        header = (count=40, chunk=0x800, unit=16, shift=18, mask=0x3FFFF)
        轨 index i（0 基）：off = (e>>18)*0x800，raw_size = (e&0x3FFFF)*16
        每轨 raw 数据 = 一个完整 RIFF/WAVE 文件（ATRAC3，2ch/44100）；raw_size 是向上对齐的
        容器长度，实际 RIFF 负载 = riff_size + 8（通常略小于 raw_size），提取时应截到
        payload_size。空轨 raw_size == 0。
    """

    def __init__(self, data: bytes, *, name: str = ""):
        self.data = data
        self.name = name
        self.container = parse_container(data, name)
        self.count = self.container.count
        self._info_cache: dict[int, At3Info] = {}

    @classmethod
    def from_file(cls, path: str) -> "BgmArchive":
        return cls(read_file(path), name=os.path.basename(path))

    def track_raw(self, index: int) -> bytes:
        """取 0 基轨的容器原始字节（含对齐填充；空轨返回 b""）。"""
        e = self.container.entry(index)
        if e.raw_size == 0:
            return b""
        if e.offset + e.raw_size > len(self.data):
            raise ValueError(f"{self.name}: 轨 {index} 数据越界")
        return self.data[e.offset:e.offset + e.raw_size]

    def track_at3(self, index: int) -> bytes:
        """取 0 基轨的 RIFF/WAVE 字节（按 riff_size 裁剪，可直接存为 .at3）。"""
        raw = self.track_raw(index)
        if not raw:
            raise ValueError(f"{self.name}: 轨 {index} 为空")
        info = parse_at3_info(raw)
        if info.payload_size > len(raw):
            raise ValueError(f"{self.name}: 轨 {index} RIFF 负载 {info.payload_size} > 容器 {len(raw)}")
        return raw[:info.payload_size]

    def track_info(self, index: int) -> At3Info:
        """取 0 基轨的 AT3 元信息（缓存）。"""
        info = self._info_cache.get(index)
        if info is None:
            info = parse_at3_info(self.track_at3(index))
            self._info_cache[index] = info
        return info

    def is_empty(self, index: int) -> bool:
        """该轨是否为空（raw_size == 0）。"""
        return self.container.entry(index).raw_size == 0

    def extract(self, index: int, out_path: str) -> int:
        """提取 0 基轨的 .at3 字节到 out_path，返回写入字节数。"""
        blob = self.track_at3(index)
        d = os.path.dirname(os.path.abspath(out_path))
        if d:
            os.makedirs(d, exist_ok=True)
        with open(out_path, "wb") as fh:
            fh.write(blob)
        return len(blob)

    def tracks(self) -> list[BgmTrack]:
        """全部轨的摘要（空轨也列出，info=None）。"""
        out: list[BgmTrack] = []
        for i in range(self.count):
            raw_size = self.container.entry(i).raw_size
            if raw_size == 0:
                out.append(BgmTrack(index=i, raw_size=0, at3_size=0, info=None))
                continue
            info = self.track_info(i)
            out.append(BgmTrack(index=i, raw_size=raw_size,
                                at3_size=info.payload_size, info=info))
        return out


def load_bgm(path: str) -> BgmArchive:
    """读入并解析 PSPBGM.BIN。"""
    return BgmArchive.from_file(path)


def extract_bgm_track(bgm: BgmArchive, index: int, out_path: str) -> int:
    """把 BGM 第 index 轨（0 基）提取为 .at3 文件（<out_path>），返回字节数。"""
    return bgm.extract(index, out_path)


def _is_ascii(text: str) -> bool:
    try:
        text.encode("ascii")
        return True
    except UnicodeEncodeError:
        return False


def decode_bgm_with_at3tool(at3_path: str, wav_path: str, *,
                            at3tool: str = AT3TOOL_PATH, repeat: int = 1,
                            timeout: float = 300.0) -> subprocess.CompletedProcess:
    """调用外部 at3tool 把 .at3 解码成 PCM WAV。

    验证过的命令（at3tool 位于 D:\\DSHWorkplace\\bgm_work\\at3tool.exe）::

        at3tool -d -repeat 1 <in.at3> <out.wav>

    * ``-d`` 解码；``-repeat N`` 把循环体重复 N 次（**默认 2**，要单遍/按曲长必须显式 ``-repeat 1``）。
      实测 track 0：``-repeat 1`` → 1,360,799 帧（30.857 s，与 indexpspaudio bgmlist 的时长一致）；
      不加 ``-repeat``（默认 2）→ 2,646,010 帧（与 bgm_work/sec00_dec.wav 的 10,584,084 B 一致）。
    * 输出为 44 字节标准头的 PCM WAV（2ch / 44100 / 16bit；无 smpl 循环块）。
    * at3tool 对非 ASCII 路径支持不稳：若 in/out 路径含非 ASCII 字符，本函数会先拷到
      ``%TEMP%`` 下的 ASCII 临时目录再调用，成功后把结果移回 ``wav_path``。
    * 失败（返回码非 0 / 未生成 wav）抛 RuntimeError，附命令与 stderr。

    返回 subprocess.CompletedProcess。
    """
    if not os.path.isfile(at3tool):
        raise FileNotFoundError(f"at3tool 不存在: {at3tool}")
    at3_abs = os.path.abspath(at3_path)
    wav_abs = os.path.abspath(wav_path)
    if not os.path.isfile(at3_abs):
        raise FileNotFoundError(f"输入 .at3 不存在: {at3_abs}")
    wav_dir = os.path.dirname(wav_abs)
    if wav_dir:
        os.makedirs(wav_dir, exist_ok=True)
    stage_dir: str | None = None
    src, dst = at3_abs, wav_abs
    if not (_is_ascii(at3_abs) and _is_ascii(wav_abs)):
        stage_dir = tempfile.mkdtemp(prefix="evt_at3_")
        src = os.path.join(stage_dir, "in.at3")
        dst = os.path.join(stage_dir, "out.wav")
        shutil.copyfile(at3_abs, src)
    cmd = [at3tool, "-d", "-repeat", str(int(repeat)), src, dst]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        ok = proc.returncode == 0 and os.path.isfile(dst) and os.path.getsize(dst) > 44
        if not ok:
            raise RuntimeError(
                f"at3tool 解码失败 (rc={proc.returncode}): {' '.join(cmd)}\n"
                f"stdout: {proc.stdout.strip()}\nstderr: {proc.stderr.strip()}")
        if stage_dir is not None:
            shutil.move(dst, wav_abs)
        return proc
    finally:
        if stage_dir is not None:
            shutil.rmtree(stage_dir, ignore_errors=True)


# ===========================================================================
# 10. 自测
# ===========================================================================

class _Report:
    """自测结果收集与打印。"""

    def __init__(self) -> None:
        self.passed = 0
        self.failed: list[str] = []

    def section(self, title: str) -> None:
        print(f"\n=== {title} ===")

    def info(self, text: str = "") -> None:
        print(f"  {text}")

    def check(self, ok: bool, name: str, detail: str = "") -> bool:
        if ok:
            self.passed += 1
            print(f"  [PASS] {name}" + (f"  ({detail})" if detail else ""))
        else:
            self.failed.append(name)
            print(f"  [FAIL] {name}" + (f"  ({detail})" if detail else ""))
        return ok

    def finish(self) -> int:
        print(f"\n=== 自测汇总：{self.passed} 项通过，{len(self.failed)} 项失败 ===")
        if self.failed:
            print("失败项：")
            for name in self.failed:
                print(f"  - {name}")
            return 1
        print("全部自测通过。")
        return 0


def _fmt_i16_rows(seq: Sequence[int], per_line: int = 20) -> str:
    """把整数序列按行排版（用于打印 EVT 250 项表）。"""
    lines = []
    for i in range(0, len(seq), per_line):
        chunk = seq[i:i + per_line]
        lines.append("    " + " ".join(f"{v:4d}" for v in chunk))
    return "\n".join(lines)


def _fmt_cue(c: Cue) -> str:
    return (f"sec={c.section_id} kind={c.kind} prgno={c.prgno} note={c.note} "
            f"unk8={c.unk8} vol={c.volume} pitch={c.pitch} unk14={c.unk14}")


def _fmt_res(h: CueResolution, name: str = "") -> str:
    nm = f" {name}" if name else ""
    return (f"sec_idx={h.section_idx} (section_id={h.section_id}) rec={h.record} "
            f"real={h.real_index} kind={h.kind} note={h.note} rate={h.rate} "
            f"size={h.size} blocks={h.blocks} 名义={h.nominal_duration_s:.3f}s{nm}")


#: 全量校验期望：多命中 cue（来自 DAT12_to_PSPSND.csv；共 13 条）
MULTI_HIT_CUES: tuple[int, ...] = (2, 193, 194, 195, 196, 197, 198, 199, 200,
                                   377, 459, 460, 483)


def run_selftest(args: argparse.Namespace) -> int:
    """端到端自测：校验各层解析、写出测试 WAV、与 CSV/CLI 对照。返回退出码（0=全部通过）。"""
    import collections
    import csv
    import glob
    import random
    import re
    import time
    import wave

    rep = _Report()
    script_dir = os.path.dirname(os.path.abspath(__file__))
    out_dir = os.path.abspath(args.out or os.path.join(script_dir, "out"))
    os.makedirs(out_dir, exist_ok=True)
    rep.info(f"输出目录（测试 WAV/AT3）：{out_dir}")

    # ---- 路径解析 ---------------------------------------------------------
    dat_path = args.dat or CN_DAT_PATH
    if not os.path.isfile(dat_path):
        alt = JP_DAT_PATH
        if os.path.isfile(alt):
            dat_path = alt
    psnd_path = args.psnd or (PSPSND_MOD_PATH if os.path.isfile(PSPSND_MOD_PATH) else PSPSND_ORIG_PATH)
    unpack_dir = args.unpack or UNPACK_DAT_DIR
    bgm_path = args.bgm or PSPBGM_PATH
    at3tool = args.at3tool or AT3TOOL_PATH
    csv_path = "" if args.no_csv else (args.csv or DAT12_PSPSND_CSV)
    csv_rows: list[dict[str, str]] | None = None
    name_by_index: dict[int, str] = {}
    if csv_path and os.path.isfile(csv_path):
        with open(csv_path, "r", encoding="utf-8-sig", newline="") as fh:
            csv_rows = list(csv.DictReader(fh))
        for r in csv_rows:
            name_by_index.setdefault(int(r["index"]), r["name"])
    elif csv_path:
        rep.info(f"对照 CSV 不存在（{csv_path}），跳过 CSV 对照")

    # =====================================================================
    rep.section("1. Shade LZ/RLE 编解码（codec）")
    rng = random.Random(20261216)
    synth: list[tuple[str, bytes]] = [
        ("空数据", b""),
        ("单字节", b"A"),
        ("单字节重复 1000B", b"A" * 1000),
        ("全 0 4096B", b"\x00" * 4096),
        ("重复模式 50×61B", (b"PSM0" + b"\x00" * 60) * 50),
        ("0x11 重复 5000B", bytes((0x11,)) * 5000),
        ("伪随机 2000B", rng.randbytes(2000)),
        ("0..255 周期 1024B", bytes(range(256)) * 4),
    ]
    ok_all = True
    parts = []
    for name, raw in synth:
        enc = shade_encode(raw)
        ok = shade_decode(enc) == raw
        ok_all &= ok
        parts.append(f"{name}:{len(raw)}→{len(enc)}")
    rep.check(ok_all, "decode(encode(x)) == x（8 组合成数据，含空/单字节/随机）", "，".join(parts))
    # 非最优但应有压缩效果 + 尾部 0 哨兵
    big = b"\x00" * 4096
    rep.check(shade_encode(big).endswith(b"\x00") and len(shade_encode(big)) < 200,
              "全 0 4096B 压缩率与结束哨兵", f"{len(big)}B → {len(shade_encode(big))}B")

    # =====================================================================
    rep.section("2. DAT.BIN 容器与成员解压")
    if not os.path.isfile(dat_path):
        rep.check(False, "DAT.BIN 存在", dat_path)
        return rep.finish()
    dat = load_dat(dat_path)
    c = dat.container
    rep.info(f"文件: {dat_path}  ({len(dat.data):,} B)")
    rep.info(f"容器头: count={c.count} block=0x{c.block:x} unit={c.unit} shift={c.shift} mask=0x{c.mask:x}；条目表 @0x14")
    is_cn = c.unit == 8
    if is_cn:
        rep.check((c.count, c.block, c.unit, c.shift, c.mask) == (60, 0x800, 8, 17, 0x1FFFF),
                  "CN 容器头 = (60, 0x800, 8, 17, 0x1ffff)")
    else:
        rep.check((c.count, c.block, c.unit, c.shift, c.mask) == (60, 2048, 32, 17, 0x1FFFF),
                  "JP 容器头 = (60, 2048, 32, 17, 0x1ffff)")
    members = {m: dat.member(m) for m in range(1, dat.count + 1)}
    raw_total = sum(len(v) for v in members.values())
    rep.info(f"解压 {len(members)} 个成员，原始数据合计 {raw_total:,} B（压缩态文件 {len(dat.data):,} B）")
    rep.info(f"成员尺寸抽查：m1={len(members[1])}B m2={len(members[2])}B m3={len(members[3])}B "
             f"m11={len(members[11])}B m45={len(members[45])}B")
    rep.check(len(members) == 60, "成员数 = 60")
    rep.check(len(members[45]) == 540, "成员 45（EVT 声音表）= 540 B")
    rep.check(len(members[11]) == 48896, "成员 11（DAT10 cue 表）= 48,896 B")
    rep.check(len(members[1]) == 28 and len(members[2]) == 28, "成员 1/2 = 28 B（对照 2File0/1）")
    # 与解包目录 2File(m-1) 逐字节对照
    unpack_files: dict[int, str] = {}
    if os.path.isdir(unpack_dir):
        for p in glob.glob(os.path.join(unpack_dir, "2File*.bin")):
            m = re.match(r"2File(\d+)", os.path.basename(p))
            if m:
                unpack_files[int(m.group(1))] = p
    if unpack_files:
        matched = 0
        mismatched: list[int] = []
        available = 0
        for m in range(1, dat.count + 1):
            wp = unpack_files.get(m - 1)
            if wp is None:
                continue
            available += 1
            if members[m] == read_file(wp):
                matched += 1
            else:
                mismatched.append(m)
        rep.check(matched == available and available > 0,
                  f"成员 m ↔ 解包 2File(m-1) 逐字节一致：{matched}/{available}",
                  f"例：成员 45↔2File44、成员 11↔2File10、成员 1↔2File0" if not mismatched
                  else f"不一致成员: {mismatched[:10]}")
    else:
        rep.info(f"解包目录不存在或无 2File*.bin（{unpack_dir}），跳过 2File 对照")
    # 压缩往返（真实成员）
    for m, label in ((45, "成员 45 (540B)"), (11, "成员 11 (48,896B)")):
        t0 = time.time()
        enc = shade_encode(members[m])
        dt = time.time() - t0
        rep.check(shade_decode(enc) == members[m], f"encode/decode 往返：{label}",
                  f"{len(members[m])} → {len(enc)} B（{len(enc) * 100.0 / len(members[m]):.1f}%），编码 {dt:.2f}s")
    # 日文版 DAT 对照
    if os.path.isfile(JP_DAT_PATH) and os.path.abspath(dat_path) != os.path.abspath(JP_DAT_PATH):
        jp = load_dat(JP_DAT_PATH)
        jc = jp.container
        rep.check((jc.count, jc.block, jc.unit, jc.shift, jc.mask) == (60, 2048, 32, 17, 0x1FFFF),
                  "JP DAT 容器头 = (60, 2048, 32, 17, 0x1ffff)", f"文件 {len(jp.data):,} B")
        same = [m for m in range(1, min(dat.count, jp.count) + 1) if jp.member(m) == dat.member(m)]
        diff = [m for m in range(1, min(dat.count, jp.count) + 1) if m not in same]
        rep.info(f"JP vs CN：{len(same)}/60 个成员逐字节一致；不同成员: {diff[:12]}{'...' if len(diff) > 12 else ''}")
        rep.check(len(jp.member(45)) == 540 and len(jp.member(11)) == 48896,
                  "JP 成员 45 = 540 B、成员 11 = 48,896 B")
        rep.check(jp.member(45) == dat.member(45), "JP 成员 45（EVT 声音表）与 CN 一致")
        rep.check(diff == [] or len(diff) <= 8,
                  "JP 与 CN 成员差异极小（仅少量文本/资源成员）", f"不同 {len(diff)} 个: {diff}")

    # =====================================================================
    rep.section("3. EVT 声音表（2File44 / 成员 45，540 B）")
    evt = load_evt_sound_table(dat)
    t = evt.table
    rep.info(f"Shade 表: n_sections={t.n_sections} reloc_off=0x{t.reloc_offset:X} hdr_size=0x{t.header_size:X} "
             f"sections={[(hex(o), n) for o, n in t.sections]} reloc={list(t.reloc)}")
    rep.info(f"table0（BGM 4×i16，@0x1C） = {list(evt.table0)}")
    rep.info("table1（SE/语音 250×i16，@0x24） =")
    rep.info(_fmt_i16_rows(evt.table1))
    rep.check(evt.table0 == (11, 13, 12, 0), "table0 = [11, 13, 12, 0]（BGM 槽位：FINISH/BTLLOST/BTLWON/TITLE）")
    rep.check(len(evt.table1) == 250, "table1 长度 = 250")
    exp_t1 = {0: 59, 1: 60, 2: 61, 3: 63, 4: 64, 15: 76, 30: 1129, 31: 1130, 32: 1131,
              40: 1139, 41: 1140, 42: 1141, 165: 402, 249: 0}
    bad_t1 = [(i, evt.table1[i], v) for i, v in exp_t1.items()
              if i >= len(evt.table1) or evt.table1[i] != v]
    rep.check(not bad_t1,
              "table1 关键项：idx0=59 idx15=76 idx30=1129 idx31=1130 idx32=1131 idx40..42=1139..1141 "
              "idx165=402 idx249=0", f"异常: {bad_t1}" if bad_t1 else "")
    dist = collections.Counter(evt.table1)
    rep.check(dist.get(0, 0) == 1 and dist.get(1, 0) == 30,
              "table1 取值分布：0×1（末尾哨兵）、1×30（占位/静音项）",
              f"0×{dist.get(0, 0)} 1×{dist.get(1, 0)}；不同取值 {len(dist)} 种")
    rep.info(f"EVT idx→cue：idx15→cue {evt.cue_for_index(15)}；idx30→cue {evt.cue_for_index(30)}；"
             f"idx165→cue {evt.cue_for_index(165)}；cue 1129 出现在 idx {evt.index_for_cue(1129)}")

    # =====================================================================
    rep.section("4. cue 表（DAT10 = 2File10 / 成员 11，48,896 B）")
    ct = load_cue_table(dat)
    h = ct.header
    rep.info("头部 7×u32: " + " ".join(f"0x{v:X}" for v in h) +
             f"  → reloc@0x{h[1]:X} bgm_attr@0x{h[3]:X}×{h[4]} cue@0x{h[5]:X}×{h[6]}")
    rep.info(f"Shade 表 sections={[(hex(o), n) for o, n in ct.table.sections]}")
    rep.check(h == (2, 0xBEFC, 0x1C, 0xBC6C, 41, 0x1C, 3013), "头部 = (2, 0xBEFC, 0x1C, 0xBC6C, 41, 0x1C, 3013)")
    rep.check(len(ct.cues) == 3013, "cue 数量 = 3013")
    rep.check(len(ct.bgm_attrs) == 41, "BGM 属性表 = 41 条（40 条 + 0xFFFF 结束）")
    kind_dist = collections.Counter(cc.kind for cc in ct.cues)
    rep.check(kind_dist == {0: 509, 1: 2504}, "cue kind 分布 = {0(SE): 509, 1(语音): 2504}",
              f"实际 {dict(kind_dist)}")
    se_secs = sorted({cc.section_id for cc in ct.cues if cc.kind == 0 and cc.section_id != 0xFFFF})
    vo_secs = sorted({cc.section_id for cc in ct.cues if cc.kind == 1})
    rep.info(f"SE cue section_id：{len(se_secs)} 个不同值，范围 {min(se_secs)}..{max(se_secs)}"
             f"（缺 {sorted(set(range(min(se_secs), max(se_secs) + 1)) - set(se_secs))[:12]}...）")
    rep.info(f"语音 cue section_id：{len(vo_secs)} 个不同值，范围 {min(vo_secs)}..{max(vo_secs)}")
    no_sec = [cc.index for cc in ct.cues if cc.section_id == 0xFFFF]
    rep.check(no_sec == [3012], "section_id=0xFFFF 的 cue = [3012]（无 section 哨兵）")
    vol_dist = collections.Counter(cc.volume for cc in ct.cues)
    pitch_dist = collections.Counter(cc.pitch for cc in ct.cues)
    rep.info(f"volume 分布: {dict(sorted(vol_dist.items()))}；prgno 分布: {dict(collections.Counter(cc.prgno for cc in ct.cues))}")
    rep.info(f"pitch 分布: {dict(pitch_dist.most_common(8))}（127 = 原速）")
    vn = collections.Counter(cc.note for cc in ct.cues if cc.kind == 1)
    rep.info(f"语音 cue 的 note（=PPVA 记录号）分布: {dict(vn.most_common(10))}")
    # 8×u16 字段完整核对
    exp_full = {0: (1, 0, 0, 36, 0, 100, 120, 0),
                1: (1, 0, 0, 37, 0, 100, 102, 0),
                2: (1, 0, 0, 38, 0, 100, 85, 0)}
    bad_cue = []
    for cid, want in exp_full.items():
        cc = ct.cues[cid]
        got = (cc.section_id, cc.kind, cc.prgno, cc.note, cc.unk8, cc.volume, cc.pitch, cc.unk14)
        if got != want:
            bad_cue.append((cid, got, want))
    rep.check(not bad_cue, "cue[0..2] 完整 8×u16 字段", f"异常: {bad_cue}" if bad_cue else
              "cue[0]=(1,0,0,36,0,100,120,0) cue[1]=(1,0,0,37,0,100,102,0) cue[2]=(1,0,0,38,0,100,85,0)")
    exp_cue = {60: (7, 0, 38), 76: (12, 0, 36), 201: (22, 0, 39), 402: (47, 0, 37),
               546: (54, 1, 20), 1129: (242, 1, 0), 377: (43, 0, 43)}
    bad_cue = [(cid, (ct.cues[cid].section_id, ct.cues[cid].kind, ct.cues[cid].note), want)
               for cid, want in exp_cue.items()
               if (ct.cues[cid].section_id, ct.cues[cid].kind, ct.cues[cid].note) != want]
    rep.check(not bad_cue, "测试 cue 的 (section_id, kind, note)", f"异常: {bad_cue}" if bad_cue else "")
    for cid in (0, 2, 60, 76, 201, 402, 546, 1129, 377, 202):
        nm = name_by_index.get(cid, "")
        rep.info(f"cue[{cid:>4}] {nm:<28} {_fmt_cue(ct.cues[cid])}")
    bgm_ok = (all(a.bgm_id == i + 1 and a.kind == 0 and a.note == 455 and
                  a.unk4 == 0 and a.unk10 == 0 and a.volume == 0 and a.pitch == 0 and a.unk14 == 0
                  for i, a in enumerate(ct.bgm_attrs[:40]))
              and ct.bgm_attrs[40].is_end and ct.bgm_attrs[40].note == 0)
    rep.check(bgm_ok, "BGM 属性表：rec i = (bgm_id=i+1, kind=0, note=455, 其余 0)；rec40=(0xFFFF,…)")

    # =====================================================================
    rep.section("5. PSPSND.BIN 容器与 section 解析")
    if not os.path.isfile(psnd_path):
        rep.check(False, "PSPSND 存在", psnd_path)
        return rep.finish()
    t0 = time.time()
    psnd = PspsndArchive.from_file(psnd_path)
    dt_parse = time.time() - t0
    rep.info(f"文件: {psnd_path}  ({len(psnd.data):,} B)；解析耗时 {dt_parse:.2f}s")
    rep.info(f"容器头: count={psnd.count} chunk=0x{psnd.block:x} unit={psnd.unit} shift={psnd.shift} mask=0x{psnd.mask:x}；条目表 @0x14")
    rep.check((psnd.count, psnd.block, psnd.unit, psnd.shift, psnd.mask) == (2125, 0x800, 64, 15, 0x7FFF),
              "容器头 = (2125, 0x800, 64, 15, 0x7fff)")
    secs = psnd.sections
    samples = psnd.sample_list
    total_bytes = sum(s.size for s in samples)
    blocks = sum(s.blocks for s in samples)
    asec = psnd.entries[-1]
    tail8 = psnd.data[asec.offset:asec.offset + 8] if asec.offset < len(psnd.data) else b""
    rep.info(f"解析 section {len(secs)} 个（条目 0..{psnd.count - 2}）；末尾条目 {psnd.count - 1} @0x{asec.offset:X} "
             f"raw={asec.raw_size} magic={tail8!r}（PPEF 尾标记，非音频）")
    rep.info(f"有效样本 {len(samples)} 条；样本字节合计 {total_bytes:,} B；{blocks:,} 个 16B 块 = {blocks * 28:,} 名义采样")
    rep.check(len(secs) == 2124, "有效 section 数 = 2124",
              f"实际 {len(secs)}；缺 {sorted(set(range(psnd.count - 1)) - set(secs))[:8]}")
    rep.check(len(samples) == 2923, "有效样本记录数 = 2923")
    # 期望统计：原版 vs 修复版（mod_fixed 在 section 0/19/21/25 重编码修复了 23 个样本）
    is_mod = (os.path.isfile(PSPSND_ORIG_PATH) and
              os.path.abspath(psnd_path) != os.path.abspath(PSPSND_ORIG_PATH))
    orig: PspsndArchive | None = PspsndArchive.from_file(PSPSND_ORIG_PATH) if is_mod else None
    tag = "mod_fixed" if is_mod else "orig"
    exp_stats = {
        "orig": dict(total_bytes=145597984, blocks=9099874,
                     flags={0: 9078885, 1: 2909, 2: 15141, 3: 10, 4: 6, 6: 10, 7: 2913},
                     last7=2913, early7=0, after7=0, first_nz=0, f04=6),
        "mod_fixed": dict(total_bytes=145614272, blocks=9100892,
                          flags={0: 9079906, 1: 2912, 2: 15141, 3: 10, 6: 10, 7: 2913},
                          last7=2899, early7=14, after7=0, first_nz=0, f04=0),
    }[tag]
    rep.check(total_bytes == exp_stats["total_bytes"],
              f"样本字节合计 = {exp_stats['total_bytes']:,} B（{tag}）", f"实际 {total_bytes:,} B")
    rep.check(blocks == exp_stats["blocks"],
              f"16B 块总数 = {exp_stats['blocks']:,}（{tag}）", f"实际 {blocks:,}")
    bases = {sec.index: (sec.record_base, sec.record_last) for sec in secs.values() if sec.record_base != 0}
    rep.check(bases == {20: (1, 4), 24: (1, 6), 41: (1, 4), 42: (1, 8)},
              "PPVA base=1 的 section = {20:(base1,last4), 24:(1,6), 41:(1,4), 42:(1,8)}", f"实际 {bases}")
    rep.check(all(s.size % 16 == 0 and s.blocks > 0 for s in samples), "所有样本 size 为 16 的倍数且 > 0")
    rep.check(all(sec.desc2_ok for sec in secs.values()),
              "所有 section 的 desc2 音频区头均可用（desc2_ok=True，未走 tail 回退）")
    rep.check(all(s.abs_offset == sec.audio_base + s.offset
                  for sec in secs.values() for s in sec.samples.values()),
              "abs_offset = audio_base + offset", "见下：sec 241 audio_base 0x…")
    sec241 = psnd.section(241)
    rep.info(f"sec 241：start=0x{sec241.start:X} end=0x{sec241.end:X} content_len=0x{sec241.content_len:X} "
             f"desc2_off=0x{sec241.desc2_off:X} desc2_len=0x{sec241.desc2_len:X} audio_base=0x{sec241.audio_base:X} "
             f"PPVA base={sec241.record_base} last={sec241.record_last}")
    rep.info(f"sec 241 样本: " + "; ".join(
        f"rec={s.record} off=0x{s.offset:X} rate={s.rate} size={s.size} abs=0x{s.abs_offset:X} "
        f"dur={s.nominal_duration_s:.3f}s loop={s.has_loop}" for s in sec241.sample_list))
    rep.check(len(sec241.sample_list) == 1 and
              (sec241.sample_list[0].record, sec241.sample_list[0].rate, sec241.sample_list[0].size) == (0, 32000, 67984),
              "sec 241 = 1 个样本：rec 0 / 32000 Hz / 67,984 B")
    # 采样率 / 循环 / 标记统计
    rate_dist = collections.Counter(s.rate for s in samples)
    rep.info("采样率分布: " + ", ".join(f"{r}×{n}" for r, n in sorted(rate_dist.items(), key=lambda kv: -kv[1])))
    loops = [s for s in samples if s.has_loop]
    rep.info(f"带循环点样本 {len(loops)} 个: " + "; ".join(
        f"sec={s.section_idx} rec={s.record} {s.rate}Hz frames[{s.loop_start_frame}..{s.loop_end_frame}]" for s in loops))
    rep.check(len(loops) == 10, "带循环点（0x06→0x03）的样本 = 10 个")
    rep.check(all(s.loop_end_frame == s.blocks - 1 for s in loops), "循环终点 0x03 均位于各自样本最后一块")
    # 块标记全量统计（期望值：原版 vs 修复版）
    agg: dict[int, int] = {}
    last7 = early7 = after7 = first_nz = f04 = 0
    for s in samples:
        flags = psnd.sample_bytes(s)[1::16]
        for fl in set(flags):
            agg[fl] = agg.get(fl, 0) + flags.count(fl)
        if flags and flags[-1] == 7:
            last7 += 1
        p7 = flags.find(b"\x07")
        if p7 >= 0:
            if p7 != len(flags) - 1:
                early7 += 1
            if any(b != 0 for b in flags[p7 + 1:]):
                after7 += 1
        if flags and flags[0] != 0:
            first_nz += 1
        if len(flags) > 1 and flags[1] == 0x04:
            f04 += 1
    rep.info("块 flags 全量统计: " + ", ".join(f"0x{k:02X}×{v}" for k, v in sorted(agg.items()))
             + f"；合计 {sum(agg.values()):,} 块")
    exp_flags = ", ".join(f"{k:02X}×{v}" for k, v in sorted(exp_stats["flags"].items()))
    rep.check(agg == exp_stats["flags"], f"flags 分布（{tag}）= {{{exp_flags}}}", f"实际 {agg}")
    rep.check(last7 == exp_stats["last7"] and early7 == exp_stats["early7"] and after7 == exp_stats["after7"],
              f"0x07 终止块（{tag}）：last7={last7} early7={early7} after7={after7}"
              + ("（2913 个样本均只在最后一块）" if tag == "orig"
                 else "（2899 个在最后一块；14 个重编码样本 0x07 提前，紧随其后均为 0 填充块）"),
              f"last7={last7} early7={early7} after7={after7}")
    rep.check(first_nz == 0 and f04 == exp_stats["f04"],
              f"首块 flag 恒为 0；0x04 样本数 = {exp_stats['f04']}（{tag}，均位于第 2 块："
              + ("非法 0x04 flag 仅出现在原版 6 个样本" if tag == "orig" else "修复版已将其清为 0x00") + "）",
              f"first_nz={first_nz} f04={f04}")
    tiny = [(s.section_idx, s.record) for s in samples if s.size == 64]
    rep.check(tiny == [(0, 12), (20, 1), (25, 4), (27, 0), (32, 7), (184, 0)],
              "最小样本（64 B = 4 块）位置", f"{tiny}")
    rep.info(f"6 个 64B 小样本、10 个循环样本、{f04} 个 0x04 样本（{tag}）与 indexpspaudio/psnd 统计一致")
    # 原版 vs 修复版对照（mod_fixed = section 0/19/21/25 重编码修复 23 个样本；section 19 rec12 扩为 48,800 B）
    if orig is not None:
        same_n = len(orig.sections) == len(psnd.sections) and len(orig.sample_list) == len(psnd.sample_list)

        def _smeta(sec: PsndSection) -> list[tuple[int, int, int, int, bool, int, int]]:
            return [(s.record, s.offset, s.rate, s.size, s.has_loop, s.loop_start_frame, s.loop_end_frame)
                    for s in sec.sample_list]

        same_bytes = 0
        diff_secs: list[int] = []
        diff_samples = 0
        for sec in psnd.section_list:
            osec = orig.sections.get(sec.index)
            if osec is None or [s.record for s in osec.sample_list] != [s.record for s in sec.sample_list]:
                diff_secs.append(sec.index)
                continue
            if all(orig.sample_bytes(os_) == psnd.sample_bytes(ms)
                   for os_, ms in zip(osec.sample_list, sec.sample_list)):
                same_bytes += 1
            else:
                diff_secs.append(sec.index)
                diff_samples += sum(1 for os_, ms in zip(osec.sample_list, sec.sample_list)
                                    if orig.sample_bytes(os_) != psnd.sample_bytes(ms))
        meta_diff_secs = [i for i in sorted(set(orig.sections) & set(psnd.sections))
                          if _smeta(orig.sections[i]) != _smeta(psnd.sections[i])]
        o19, m19 = orig.section(19), psnd.section(19)
        o12, m12 = o19.samples[12], m19.samples[12]
        o13, m13 = o19.samples[13], m19.samples[13]
        rep.info(f"PSPSND 原版 ({len(orig.data):,} B) vs 修复版 ({len(psnd.data):,} B)：差 {len(psnd.data) - len(orig.data):,} B；"
                 f"条目数 {orig.count} vs {psnd.count}；section 241 @0x{orig.section(241).start:X}（原） vs 0x{psnd.section(241).start:X}（修）")
        rep.info(f"修复版相对原版：{len(diff_secs)} 个 section（{diff_secs}）共 {diff_samples} 个样本被重编码/修复；"
                 f"其余 {same_bytes}/{len(psnd.sections)} 个 section 的音频字节逐字节一致")
        rep.info(f"section 19 样本表差异：rec12 size {o12.size:,} → {m12.size:,}（+{m12.size - o12.size:,} B）；"
                 f"rec13/14 offset 各后移 {m13.offset - o13.offset:,} B；section 19 长度 0x{o19.content_len:X} → 0x{m19.content_len:X}；"
                 f"meta 不同的 section = {meta_diff_secs}")
        rep.info("重编码内容：清除非法 0x04 flag（原版 6 个样本）、修正 0x01 位置、0x07 终止块位置；"
                 "section 19 rec12 由 32,512 B 扩为 48,800 B")
        rep.check(same_n and diff_secs == [0, 19, 21, 25] and diff_samples == 23,
                  "原版 vs 修复版：仅 section [0, 19, 21, 25] 的 23 个样本不同，其余 2120 个 section 逐字节一致",
                  f"差异 section: {diff_secs}；差异样本 {diff_samples} 个")
        rep.check(meta_diff_secs == [19] and o12.size == 32512 and m12.size == 48800
                  and m13.offset == o13.offset + 16288 and m12.abs_offset == o12.abs_offset,
                  "修复版仅改 section 19 样本表（rec12 32,512→48,800 B；rec13/14 后移 16,288 B），section 19 起后续条目偏移 +0x4000")
        rep.info("说明：DAT12_to_PSPSND.csv 对应原版 PSPSND.BIN（cue 187 的 rec12=32,512 B），故第 7 节 CSV 对照用原版；"
                 "运行时建议用修复版（section 19 rec12 更完整、无非法 0x04 flag）")

    # =====================================================================
    rep.section("6. cue → 音频解析 + PS-ADPCM(VAG) 解码 + WAV 输出")
    # (cue_id, [(section_idx, record, real_index, rate, size)], 说明)
    test_cases: list[tuple[int, list[tuple[int, int, int, int, int]], str]] = [
        (1129, [(241, 0, 0, 32000, 67984)], "VCE_TOMA_FIN_0（语音，EVT idx30）"),
        (60, [(6, 2, 2, 16000, 5520)], "SE（EVT 未直接引用）"),
        (201, [(21, 6, 6, 16000, 12640)], "SE"),
        (546, [(53, 20, 20, 16000, 24144)], "语音（note=20 为记录号）"),
        (76, [(11, 0, 0, 16000, 5344)], "SE（EVT idx15→cue 76）"),
        (402, [(46, 1, 1, 16000, 15056)], "SE（EVT idx165→cue 402）"),
        (0, [(0, 0, 0, 22050, 528)], "SE_SYS_CMN_CURSOR"),
        (2, [(0, 3, 2, 22050, 28528), (0, 4, 3, 22050, 28528)], "SE_SYS_CMN_OK2（多命中：tone 3/4 同音符）"),
        (377, [(42, 7, 4, 16000, 12528), (42, 8, 5, 16000, 14112)], "SE_KAZA_ATK_POD_APP（多命中 + base=1 section）"),
        (202, [(20, 2, 1, 16000, 42608)], "SE_TOMA_ATK_DRAGON（base=1 section，real_index=1）"),
    ]
    rep.info(f"{'cue':>5} {'kind':>4} {'sec':>4} {'rec':>3} {'real':>4} {'rate':>5} {'size':>7} "
             f"{'block':>5} {'名义s':>7} {'采样':>7} {'解码s':>7} {'RMS':>8} {'peak':>6}  WAV")
    for cid, want_hits, label in test_cases:
        hits = resolve_cue(cid, ct, psnd)
        got = [(hh.section_idx, hh.record, hh.real_index, hh.rate, hh.size) for hh in hits]
        rep.check(got == want_hits, f"cue {cid} 解析 = {want_hits}", f"{label}" if got == want_hits else f"实际 {got}")
        for n, hh in enumerate(hits):
            raw = hh.sample_bytes
            pcm = decode_vag(raw)
            dec_samples = len(pcm) // 2
            rms, peak = pcm_rms_peak(pcm)
            scan = scan_vag_flags(raw)
            want_samples = (hh.blocks - 1) * 28 if scan.terminator_frame == scan.frames - 1 and scan.has_terminator else hh.blocks * 28
            # 写 WAV
            fname = f"cue_{cid}.wav" if len(hits) == 1 else f"cue_{cid}_{n}.wav"
            wav_path = os.path.join(out_dir, fname)
            nbytes = write_wav(wav_path, pcm, hh.rate)
            # 回读 WAV 校验（stdlib wave）
            with wave.open(wav_path, "rb") as wf:
                wav_ok = (wf.getnchannels() == 1 and wf.getsampwidth() == 2 and
                          wf.getframerate() == hh.rate and wf.getnframes() == dec_samples and
                          wf.readframes(dec_samples) == pcm)
            rep.check(wav_ok, f"cue {cid}[{n}] WAV 回读一致：{fname}", f"{nbytes:,} B / {pcm_rms_peak(pcm)[0]:.1f} RMS")
            rep.check(dec_samples == want_samples,
                      f"cue {cid}[{n}] 解码采样数 = {want_samples}（{'末块 0x07 跳过' if want_samples != hh.blocks * 28 else '含末块 0x03/普通块'}）",
                      f"blocks={hh.blocks} flags={ {hex(k): v for k, v in scan.counts.items()} }")
            rep.check(peak > 0 and rms > 0, f"cue {cid}[{n}] 非静音", f"RMS={rms:.1f} peak={peak}")
            rep.info(f"{cid:>5} {hh.kind:>4} {hh.section_idx:>4} {hh.record:>3} {hh.real_index:>4} {hh.rate:>5} "
                     f"{hh.size:>7} {hh.blocks:>5} {hh.nominal_duration_s:>7.3f} {dec_samples:>7} "
                     f"{dec_samples / hh.rate:>7.3f} {rms:>8.1f} {peak:>6}  {fname}")
            if cid == 1129:
                rep.check(dec_samples == 118944 and abs(hh.nominal_duration_s - 3.718) < 0.001,
                          "cue 1129：67,984 B = 4,249 块；名义 3.718 s；解码 118,944 采样 = 4,248×28",
                          f"dec={dec_samples} nominal={hh.nominal_duration_s:.4f}s decoded={dec_samples / hh.rate:.4f}s")
                rep.check(rms > 500 and peak > 2000, "cue 1129 响度校验（RMS>500 且 peak>2000）",
                          f"RMS={rms:.1f} peak={peak}（约 {20 * math.log10(peak / 32768.0):.1f} dBFS）")
    rep.info("EVT 交叉：idx15→cue 76→sec 11 rec 0；idx165→cue 402→sec 46 rec 1；idx30→cue 1129→sec 241 rec 0")

    # =====================================================================
    rep.section("7. 全量 cue 映射校验（3013 条）与 CSV 对照")
    t0 = time.time()
    resolved: dict[int, list[CueResolution]] = {
        cc.index: resolve_cue(cc.index, ct, psnd, include_data=False) for cc in ct.cues}
    dt_map = time.time() - t0
    # CSV 真值（DAT12_to_PSPSND.csv）由原版 PSPSND.BIN 生成；修复版改过 section 19，故 CSV 对照用原版。
    csv_psnd = orig if orig is not None else psnd
    csv_path_used = PSPSND_ORIG_PATH if orig is not None else psnd_path
    resolved_csv = resolved if csv_psnd is psnd else {
        cc.index: resolve_cue(cc.index, ct, csv_psnd, include_data=False) for cc in ct.cues}
    mapped_cues = sum(1 for v in resolved.values() if v)
    mapped_rows = sum(len(v) for v in resolved.values())
    unresolved = [i for i, v in resolved.items() if not v]
    multi = sorted(i for i, v in resolved.items() if len(v) > 1)
    rep.info(f"全量映射用时 {dt_map * 1000:.0f} ms：成功 cue {mapped_cues} 条 / 样本 {mapped_rows} 条；未解析 {len(unresolved)} 条")
    rep.check(mapped_cues == 2984 and mapped_rows == 2997,
              "映射成功 cue = 2984，命中样本 = 2997", f"实际 {mapped_cues}/{mapped_rows}")
    rep.check(multi == list(MULTI_HIT_CUES), f"多命中 cue 共 {len(MULTI_HIT_CUES)} 个 = {list(MULTI_HIT_CUES)}",
              f"实际 {multi}")
    rep.check(len(unresolved) == 29, "未解析 cue = 29 条（28 音符越界 + 1 无 section）")
    no_sec_u = [i for i in unresolved if ct.cues[i].section_id == 0xFFFF]
    tone_but_invalid: list[tuple[int, int, int]] = []
    for i in unresolved:
        cc = ct.cues[i]
        if cc.section_id == 0xFFFF:
            continue
        sec = psnd.sections.get(cc.section_id - 1)
        if sec is None:
            continue
        if cc.kind == CUE_KIND_SE:
            mt = sec.matching_tones(cc.note)
            if mt:
                tone_but_invalid.append((i, cc.note, len(mt)))
    rep.info(f"未解析明细：无 section {no_sec_u}；音符越界 {len(unresolved) - len(no_sec_u)} 条"
             f"（索引 {[i for i in unresolved if i not in no_sec_u]}）")
    rep.info(f"未解析 SE cue 中「tone 范围命中但无有效记录」的: {tone_but_invalid or '无'}")
    rep.check(no_sec_u == [3012] and all(ct.cues[i].kind == 0 for i in unresolved if i not in no_sec_u),
              "未解析 = 1 个无 section + 28 个 SE 音符越界（无语音 cue 未解析）")
    rep.check(not tone_but_invalid,
              "28 个未解析 SE cue 均无 tone 命中（音符确实越界，与 CSV state=note-out-of-range 语义一致）")
    # PPPG/PPTN 一致性
    bad_ids = 0
    prog_total = 0
    secs_without_prog: list[int] = []
    placeholders = 0
    for sec in psnd.section_list:
        if not sec.programs:
            secs_without_prog.append(sec.index)
        tmap = sec.tone_map
        for p in sec.programs:
            prog_total += 1
            for tid in p.tone_ids:
                tt = tmap.get(tid)
                if tt is None or tt.is_placeholder:
                    bad_ids += 1
        placeholders += sum(1 for tt in sec.tones if tt.is_placeholder)
    rep.info(f"PPPG：程序 {prog_total} 个；tone 共 {sum(len(s.tones) for s in psnd.sections.values())} 个（占位 {placeholders} 个）；"
             f"无程序 section: {secs_without_prog or '无'}；无效/占位 tone 引用 {bad_ids} 个")
    rep.check(bad_ids == 0 and not secs_without_prog,
              "每个程序引用的 tone 绝对编号（tbase+p）均指向有效非占位 tone；每个 section 均有 1 个程序")
    rep.check(placeholders == 16, "占位 tone（全 0xFFFFFFFF）= 16 个")
    # CSV 全量对照
    if csv_rows is not None:
        by_idx: dict[int, list[dict[str, str]]] = collections.defaultdict(list)
        for r in csv_rows:
            by_idx[int(r["index"])].append(r)
        rep.check(len(csv_rows) == 3026, "CSV 数据行 = 3026（3013 cue；13 条多命中额外 +13）", f"实际 {len(csv_rows)}")
        mism: list[object] = []
        ok_rows = 0
        for idx in range(len(ct.cues)):
            cc = ct.cues[idx]
            hits = resolved_csv[idx]
            rows = by_idx.get(idx, [])
            if not rows:
                mism.append((idx, "CSV 缺行"))
                continue
            kn_bad = [(r["kind"], r["note"]) for r in rows
                      if int(r["kind"]) != cc.kind or int(r["note"]) != cc.note]
            if kn_bad:
                mism.append((idx, "kind/note", kn_bad[0], (cc.kind, cc.note)))
                continue
            got = [(hh.section_idx, hh.record, hh.real_index, hh.rate, hh.size) for hh in hits]
            if rows[0]["state"] == "mapped":
                want = [(int(r["section"]), int(r["record"]), int(r["real_index"]),
                         int(r["rate"]), int(r["bytes"])) for r in rows]
                if got != want:
                    mism.append((idx, "hits", got, want))
                    continue
                dur_bad = False
                for r, hh in zip(rows, hits):
                    if abs(float(r["dur"]) - hh.nominal_duration_s) > 0.0015:
                        mism.append((idx, "dur", r["dur"], round(hh.nominal_duration_s, 3)))
                        dur_bad = True
                        break
                if dur_bad:
                    continue
                ok_rows += 1
            else:
                if got:
                    mism.append((idx, "unexpected hits", got))
                    continue
                want_st = "no-section" if cc.section_id == 0xFFFF else "note-out-of-range"
                if rows[0]["state"] != want_st:
                    mism.append((idx, "state", rows[0]["state"], want_st))
                    continue
                ok_rows += 1
        rep.check(not mism,
                  f"与 DAT12_to_PSPSND.csv 全量对照（对照 {os.path.basename(csv_path_used)}）：{ok_rows}/{len(ct.cues)} 条 cue 一致"
                  "（section/record/real_index/rate/bytes/dur/state + kind/note）",
                  f"不一致 {mism[:5]}" if mism else "0 处差异")
    else:
        rep.info("未提供/未找到 CSV，跳过 CSV 全量对照")

    # =====================================================================
    if not args.skip_bgm:
        rep.section("8. PSPBGM.BIN 与 AT3/ATRAC3（外部 at3tool）")
        if not os.path.isfile(bgm_path):
            rep.info(f"PSPBGM.BIN 不存在（{bgm_path}），跳过 BGM 测试")
        else:
            bgm = load_bgm(bgm_path)
            bc = bgm.container
            rep.info(f"文件: {bgm_path}  ({len(bgm.data):,} B)")
            rep.info(f"容器头: count={bc.count} chunk=0x{bc.block:x} unit={bc.unit} shift={bc.shift} mask=0x{bc.mask:x}；条目表 @0x14")
            rep.check((bc.count, bc.block, bc.unit, bc.shift, bc.mask) == (40, 0x800, 16, 18, 0x3FFFF),
                      "容器头 = (40, 0x800, 16, 18, 0x3ffff)")
            empty = [i for i in range(bgm.count) if bgm.is_empty(i)]
            nonempty = [i for i in range(bgm.count) if not bgm.is_empty(i)]
            rep.info(f"非空轨 {len(nonempty)} 条；空轨索引 {empty}；条目 0 @0x{bc.entries[0].offset:X}")
            riff_ok = 0
            bad_tracks: list[object] = []
            for i in nonempty:
                try:
                    info = bgm.track_info(i)
                    if info.rate == 44100 and info.channels == 2 and info.format_tag == 0xFFFE and info.block_align == 744:
                        riff_ok += 1
                    else:
                        bad_tracks.append((i, info.format_tag, info.channels, info.rate, info.block_align))
                except Exception as exc:  # noqa: BLE001 - 自测里汇总
                    bad_tracks.append((i, str(exc)))
            rep.check(riff_ok == len(nonempty),
                      f"全部非空轨均为 44100Hz/2ch/ATRAC3 EXTENSIBLE（block_align=744）RIFF/WAVE：{riff_ok}/{len(nonempty)}",
                      f"异常: {bad_tracks[:5]}" if bad_tracks else "")
            info0 = bgm.track_info(0)
            info11 = bgm.track_info(11)
            rep.info(f"track0: raw={bc.entries[0].raw_size:,}B at3={info0.payload_size:,}B data@0x{info0.data_offset:X}+{info0.data_size:,}B "
                     f"fact={info0.sample_count:,} smpl={info0.loop_start}..{info0.loop_end} dur={info0.duration_s:.3f}s")
            rep.info(f"track11: raw={bc.entries[11].raw_size:,}B at3={info11.payload_size:,}B data@0x{info11.data_offset:X}+{info11.data_size:,}B "
                     f"fact={info11.sample_count:,} smpl={info11.loop_start}..{info11.loop_end} dur={info11.duration_s:.3f}s")
            rep.check((info0.payload_size, info0.sample_count, info0.loop_start, info0.loop_end) ==
                      (495668, 1360799, 78389, 1363599),
                      "track0：at3=495,668 B / fact=1,360,799 / smpl loop 78,389..1,363,599（loop 长 1,285,211）")
            rep.check((info11.payload_size, info11.sample_count, info11.loop_start) == (243384, 665558, None),
                      "track11：at3=243,384 B / fact=665,558 / 无 smpl 循环")
            at3_11 = os.path.join(out_dir, "bgm_11.at3")
            n11 = bgm.extract(11, at3_11)
            at3_0 = os.path.join(out_dir, "bgm_00.at3")
            n0 = bgm.extract(0, at3_0)
            rep.check(n11 == 243384, "track11 提取 .at3 = 243,384 B（按 RIFF 负载裁剪）", at3_11)
            rep.check(n0 == 495668, "track0 提取 .at3 = 495,668 B（按 RIFF 负载裁剪）", at3_0)
            cmd_hint = f'"{at3tool}" -d -repeat 1 <in.at3> <out.wav>'
            if not os.path.isfile(at3tool):
                rep.info(f"at3tool 不存在（{at3tool}），跳过 BGM 解码。已验证命令：{cmd_hint}")
            else:
                # ---- track 11（无循环，15.092 s）
                wav11 = os.path.join(out_dir, "bgm_11.wav")
                t0 = time.time()
                decode_bgm_with_at3tool(at3_11, wav11, at3tool=at3tool, repeat=1)
                rep.info(f"at3tool 解码 track11 → {wav11}（{os.path.getsize(wav11):,} B，{time.time() - t0:.2f}s）")
                with wave.open(wav11, "rb") as wf:
                    f11 = wf.getnframes()
                    ch11, sw11, rt11 = wf.getnchannels(), wf.getsampwidth(), wf.getframerate()
                    pcm11 = wf.readframes(f11)
                rms11, peak11 = pcm_rms_peak(pcm11)
                rep.check((f11, ch11, sw11, rt11) == (665558, 2, 2, 44100),
                          "bgm_11.wav：665,558 帧 / 2ch / 16bit / 44100（15.092 s）",
                          f"实际 {f11} 帧 {ch11}ch {sw11 * 8}bit {rt11}Hz")
                rep.check(abs(f11 / rt11 - info11.duration_s) < 0.002,
                          "bgm_11.wav 时长 = fact 样本数 / 44100", f"{f11 / rt11:.3f}s vs {info11.duration_s:.3f}s")
                rep.check(rms11 > 100 and peak11 > 1000, "bgm_11.wav（track 11）非静音",
                          f"RMS={rms11:.1f} peak={peak11}（双声道合并）")
                # ---- track 0（带循环；-repeat 1 → 单遍至循环终点 30.857 s）
                wav0 = os.path.join(out_dir, "bgm_00.wav")
                t0 = time.time()
                decode_bgm_with_at3tool(at3_0, wav0, at3tool=at3tool, repeat=1)
                rep.info(f"at3tool 解码 track0 → {wav0}（{os.path.getsize(wav0):,} B，{time.time() - t0:.2f}s）")
                with wave.open(wav0, "rb") as wf:
                    f0 = wf.getnframes()
                    ch0, sw0, rt0 = wf.getnchannels(), wf.getsampwidth(), wf.getframerate()
                    pcm0 = wf.readframes(f0)
                rms0, peak0 = pcm_rms_peak(pcm0)
                rep.check((f0, ch0, sw0, rt0) == (1360799, 2, 2, 44100),
                          "bgm_00.wav（-repeat 1）：1,360,799 帧 / 2ch / 16bit / 44100（30.857 s）",
                          f"实际 {f0} 帧 {ch0}ch {sw0 * 8}bit {rt0}Hz")
                rep.check(abs(f0 / rt0 - 30.857) < 0.002,
                          "bgm_00.wav 时长 ≈ 30.857 s（= fact/44100 = bgmlist 时长；-repeat 1 输出 fact 帧）",
                          f"{f0 / rt0:.3f}s")
                rep.check(rms0 > 100 and peak0 > 1000, "bgm_00.wav（track 0）非静音",
                          f"RMS={rms0:.1f} peak={peak0}（双声道合并）")
                rep.info(f"已验证 at3tool 命令：{cmd_hint}")
                rep.info("注意：at3tool 不加 -repeat 时默认重复循环体（track0 输出 2,646,010 帧 = fact 1,360,799 + loop 1,285,211）；"
                         "-repeat 1 才是单遍 = fact 帧数。smpl loop 点 78,389..1,363,599 与 CLI bgmlist 75,588..1,360,798 相差 2,801（CLI 已减编码延迟）。")

    return rep.finish()


def main(argv: Sequence[str] | None = None) -> int:
    """命令行入口：`python audio_proto.py [--out DIR] ...`（默认执行完整自测）。"""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except Exception:  # noqa: BLE001 - 非标准流时忽略
            pass
    ap = argparse.ArgumentParser(
        description="EVTStudio 音频资产解析原型 / 自测（DAT、EVT 声音表、DAT10 cue、PSPSND、VAG、PSPBGM）")
    ap.add_argument("--out", default="", help="测试 WAV/AT3 输出目录（默认 _research/out/）")
    ap.add_argument("--dat", default="", help="DAT.BIN 路径（默认 CN 版，回退 JP 版）")
    ap.add_argument("--psnd", default="", help="PSPSND 路径（默认 mod_fixed，回退原版）")
    ap.add_argument("--bgm", default="", help="PSPBGM.BIN 路径")
    ap.add_argument("--at3tool", default="", help="at3tool.exe 路径")
    ap.add_argument("--unpack", default="", help="解包 DAT 目录（2File*.bin；用于成员逐字节对照）")
    ap.add_argument("--csv", default="", help="DAT12_to_PSPSND.csv 路径（默认内置路径；用于全量对照）")
    ap.add_argument("--no-csv", action="store_true", help="不做 CSV 对照")
    ap.add_argument("--skip-bgm", action="store_true", help="跳过 BGM/at3tool 测试")
    args = ap.parse_args(argv)
    return run_selftest(args)


if __name__ == "__main__":
    sys.exit(main())
