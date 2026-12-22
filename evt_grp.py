#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""texture_proto.py — EVTStudio 贴图资产加载原型（纯 Python 3 标准库，自包含）。

数据链（依据 docs/19_shtxps_to_png.md、docs/assets_shtxps.md 与
tools/shtxps.py / tools/fsys.py 的实测逻辑）：

    GRP.BIN 条目（Shade-RLE 压缩流）
      → rle_decode()              Shade_DecodeRLE 复刻
      → parse_shtxps()            20B SHTXPS 头 + 调色板 + 索引
      → TexInfo.to_rgba()         调色板索引 → RGBA
      → save_png()                手写 PNG（zlib IDAT，无第三方依赖）

GRP.BIN 容器（7×u32 头 + u32 索引表）没有名字表，条目只能按序号/ID 访问；
EVT 的贴图引用最终落到 GRP 条目号（见 texture_spec.md 的 EVT 2D 贴图映射）。

用法：
    python texture_proto.py stats [GRP.BIN]
    python texture_proto.py list [GRP.BIN] [--limit N]
    python texture_proto.py info <id> [GRP.BIN]
    python texture_proto.py png <id> <out.png> [GRP.BIN]
    python texture_proto.py selftest [GRP.BIN] [--out DIR] [--ids 754,792]
"""
from __future__ import annotations

import os
import random
import struct
import sys
import zlib

# 仅用标准库；--- 路径与常量 -------------------------------------------------

def _grp_candidates() -> tuple[str, ...]:
    """GRP.BIN 的默认查找位置：脚本目录 / 当前目录 下的 GRP.BIN、assets\\、game\\。"""
    here = os.path.dirname(os.path.abspath(__file__))
    cwd = os.getcwd()
    out = []
    for base in (here, cwd):
        for sub in ("", "assets", "game"):
            out.append(os.path.join(base, sub, "GRP.BIN"))
    return tuple(out)


GRP_CANDIDATES = _grp_candidates()
GRP_MAGIC = 0x000302FB
GRP_HDR_SIZE = 0x1C          # 7 × u32
GRP_INDEX_OFF = 0x1C         # u32[count]

SHTXPS_MAGIC = b"SHTX"       # +4 再跟 2cc 子类型（本归档全部为 b"PS"）
SHTXPS_SUB_PS = b"PS"
SHTXPS_HDR_SIZE = 0x14       # 20 字节
SHTXPS_FMT_T4 = "T4"         # 16 色调色板
SHTXPS_FMT_T8 = "T8"         # 256 色调色板

RLE_LITERAL_MAX = 0x1FFF

# 非贴图条目的 4CC 嗅探（仅用于 list/stats 的 kind 标注）。
EXTRA_MAGICS = (
    (b"PSC6", "model(PSC6)"),
    (b"PTC", "particle(PTC)"),
    (b"SSAD", "SSAD"),
    (b"PSM0", "PSM0"),
    (b"CRAF", "CRAF"),
)


class TextureError(Exception):
    """贴图/容器解析失败（带 entry 上下文，绝不静默产出垃圾图）。"""

    partial: bytes = b""


# --- Shade RLE --------------------------------------------------------------

def rle_decode(src: bytes, expect: int | None = None) -> bytes:
    """Shade RLE 解码（精确复刻 Shade_DecodeRLE@0x08904000 / tools/shtxps.py）。

    token:
        b == 0      → END
        b & 0x80    → LZ77 回引：ln=((b&0x7f)>>5)+4, off=next|((b&0x1f)<<8)；
                      之后连续 (byte & 0xE0)==0x60 的字节为同源续拷 cnt=byte&0x1f
        b & 0x40    → RLE 填充：cnt=b&0x0f；b&0x10 时 cnt=next|((b&0x0f)<<8)；
                      再读 1 字节 v，输出 cnt+4 份 v
        b & 0x20    → 长字面量：cnt=next|((b&0x1f)<<8)，拷贝 cnt 字节
        否则        → 短字面量：cnt=b&0x1f，拷贝 cnt 字节

    expect: 期望输出长度（FSYS 条目 size）。给定时截断到 expect 并校验等长。
    """
    # 失败时把已解码的前缀挂到异常上（rle_sniff 用它嗅探被截断的流）。
    partial = bytearray()
    try:
        return _rle_decode(src, expect, partial)
    except TextureError as exc:
        exc.partial = bytes(partial)
        raise


def _rle_decode(src: bytes, expect: int | None, out: bytearray) -> bytes:
    i, n = 0, len(src)
    while i < n:
        b = src[i]
        i += 1
        if b == 0:
            break
        if b & 0x80:                                  # LZ77 back-reference
            ln = ((b & 0x7F) >> 5) + 4
            if i >= n:
                raise TextureError("rle: truncated backref at %d" % i)
            off = src[i] | ((b & 0x1F) << 8)
            i += 1
            sp = len(out) - off
            if sp < 0:
                raise TextureError("rle: bad backref off=%d at %d" % (off, i))
            for _ in range(ln):
                if sp >= len(out):
                    raise TextureError("rle: backref overrun at %d" % i)
                out.append(out[sp])
                sp += 1
            while i < n and (src[i] & 0xE0) == 0x60:  # 同源续拷
                cnt = src[i] & 0x1F
                i += 1
                for _ in range(cnt):
                    if sp >= len(out):
                        raise TextureError("rle: backref overrun at %d" % i)
                    out.append(out[sp])
                    sp += 1
        elif b & 0x40:                                # RLE fill
            cnt = b & 0x0F
            if b & 0x10:
                if i >= n:
                    raise TextureError("rle: truncated fill count at %d" % i)
                cnt = src[i] | ((b & 0x0F) << 8)
                i += 1
            if i >= n:
                raise TextureError("rle: truncated fill value at %d" % i)
            v = src[i]
            i += 1
            out += bytes([v]) * (cnt + 4)
        elif b & 0x20:                                # long literal
            if i >= n:
                raise TextureError("rle: truncated long literal at %d" % i)
            cnt = src[i] | ((b & 0x1F) << 8)
            i += 1
            out += src[i:i + cnt]
            i += cnt
        else:                                         # short literal
            cnt = b & 0x1F
            out += src[i:i + cnt]
            i += cnt
        if expect is not None and len(out) > expect:
            del out[expect:]
    if expect is not None and len(out) != expect:
        raise TextureError("rle: decoded %d != expected %d" % (len(out), expect))
    return bytes(out)


def rle_encode(data: bytes, literal_max: int = RLE_LITERAL_MAX) -> bytes:
    """Shade RLE 编码（最小合法实现：全部字面量 token；用于回写/重打包）。"""
    out = bytearray()
    i, n = 0, len(data)
    while i < n:
        chunk = data[i:i + literal_max]
        ln = len(chunk)
        if ln <= 0x1F:
            out.append(ln)
        else:
            out.append(0x20 | (ln >> 8))
            out.append(ln & 0xFF)
        out += chunk
        i += ln
    out.append(0)
    return bytes(out)


def rle_sniff(src: bytes, limit: int = 128) -> bytes:
    """只解压前 limit 字节，用于快速嗅探条目类型（不抛异常）。

    流在 limit 处被截断 / 解码出错时，返回已经解出的前缀（首 token 可能直接是
    SHTXPS 头，如 raw 以 0x20 长字面量开头）；不能再整段丢弃为 b""。
    """
    try:
        return rle_decode(src[:limit])
    except TextureError as exc:
        return exc.partial


# --- SHTXPS 解析 ------------------------------------------------------------

class TexInfo:
    """SHTXPS 解析结果（已解压的 SHTXPS 字节流）。"""

    __slots__ = ("entry", "sub", "pal_count", "pal_bytes_per_entry", "w", "h",
                 "log2w", "log2h", "pix_bytes", "fmt", "palette", "indices",
                 "used", "header")

    def __repr__(self) -> str:
        return ("TexInfo(entry=%d, sub=%r, %dx%d, fmt=%s, pal=%d, bytes=%d)"
                % (self.entry, self.sub, self.w, self.h, self.fmt,
                   self.pal_count, self.pix_bytes))

    def to_rgba(self) -> tuple[int, int, bytes]:
        """索引 → 调色板展开：返回 (w, h, RGBA bytes)。文件内调色板字节序即 R,G,B,A。"""
        w, h, pal, idx = self.w, self.h, self.palette, self.indices
        npx = w * h
        if self.fmt not in (SHTXPS_FMT_T4, SHTXPS_FMT_T8):
            raise TextureError("entry %d: unsupported fmt %r" % (self.entry, self.fmt))
        if npx:
            mv = max(idx)
            if mv >= self.pal_count:
                raise TextureError("entry %d: pixel index %d >= pal_count %d (%s)"
                                   % (self.entry, mv, self.pal_count, self.fmt))
        out = bytearray(npx * 4)
        step = self.pal_count * 4
        for k in range(npx):
            o = idx[k] * 4
            if o >= step:
                raise TextureError("entry %d: index out of palette" % self.entry)
            out[k * 4:k * 4 + 4] = pal[o:o + 4]
        return w, h, bytes(out)

    def colors_used(self) -> int:
        """实际被像素索引到的调色板颜色数（含 alpha=0 的透明项）。"""
        return len(set(self.indices)) if self.indices else 0


def parse_shtxps(data: bytes, entry: int = -1) -> TexInfo:
    """解析【已解压】的 SHTXPS 字节流 → TexInfo；未知变体抛 TextureError。"""
    if len(data) < SHTXPS_HDR_SIZE:
        raise TextureError("entry %d: short SHTXPS data (%d B)" % (entry, len(data)))
    if data[:4] != SHTXPS_MAGIC:
        raise TextureError("entry %d: bad magic %r (want SHTX)" % (entry, data[:4]))
    sub = data[4:6]
    if sub != SHTXPS_SUB_PS:
        raise TextureError("entry %d: unsupported subtype %r (only PS expected; "
                           "PD/mip/ST variants have no sample in GRP.BIN)"
                           % (entry, sub))
    # 偏移：+0x06 u16 pal_count, +0x08 u16 pal_bpe, +0x0A u16 w, +0x0C u16 h,
    #       +0x0E u8 log2w, +0x0F u8 log2h, +0x10 u32 pix_bytes
    pal_count, pal_bpe, w, h = struct.unpack_from("<4H", data, 6)
    log2w, log2h = data[0x0E], data[0x0F]
    pix_bytes = struct.unpack_from("<I", data, 0x10)[0]

    if pal_count == 0:
        raise TextureError("entry %d: pal_count == 0" % entry)
    if pal_bpe != 1:
        raise TextureError("entry %d: pal_bpe=%d (non-1 palette BPE unsupported)"
                           % (entry, pal_bpe))
    if pal_count == 16:
        fmt = SHTXPS_FMT_T4
    elif pal_count == 256:
        fmt = SHTXPS_FMT_T8
    else:
        raise TextureError("entry %d: pal_count=%d unsupported" % (entry, pal_count))
    if pal_count & (pal_count - 1):
        raise TextureError("entry %d: pal_count %d not power of 2" % (entry, pal_count))
    if log2w and w != (1 << log2w):
        raise TextureError("entry %d: w=%d != 1<<%d" % (entry, w, log2w))
    if log2h and h != (1 << log2h):
        raise TextureError("entry %d: h=%d != 1<<%d" % (entry, h, log2h))
    if w == 0 or h == 0:
        raise TextureError("entry %d: zero dimension %dx%d" % (entry, w, h))

    pal_off = SHTXPS_HDR_SIZE
    pix_off = pal_off + pal_count * pal_bpe * 4
    total = pix_off + pix_bytes
    if len(data) < total:
        raise TextureError("entry %d: truncated (have %d, need %d)"
                           % (entry, len(data), total))
    if len(data) > total and any(data[total:]):
        raise TextureError("entry %d: %d trailing non-zero bytes"
                           % (entry, len(data) - total))
    if pix_bytes != w * h:
        raise TextureError("entry %d: pix_bytes=%d != w*h=%d"
                           % (entry, pix_bytes, w * h))

    t = TexInfo()
    t.entry = entry
    t.sub = sub
    t.pal_count = pal_count
    t.pal_bytes_per_entry = pal_bpe
    t.w, t.h, t.log2w, t.log2h = w, h, log2w, log2h
    t.pix_bytes = pix_bytes
    t.fmt = fmt
    t.palette = bytes(data[pal_off:pix_off])
    t.indices = bytes(data[pix_off:total])
    t.used = total
    t.header = bytes(data[:SHTXPS_HDR_SIZE])
    return t


def decode_shtxps(data: bytes, entry: int = -1) -> tuple[int, int, bytes]:
    """GRP 条目字节 → (w, h, RGBA bytes)。

    data 可以是 GRP 条目原样（Shade-RLE 压缩流），也可以是已解压的 SHTXPS 流；
    自动识别（看到 "SHTX" 就不再做 RLE）。
    """
    if data[:4] == SHTXPS_MAGIC:
        raw = data
    else:
        raw = rle_decode(data, expect=None)
        if raw[:4] != SHTXPS_MAGIC:
            raise TextureError("entry %d: not SHTXPS after RLE (got %r)"
                               % (entry, raw[:8]))
    return parse_shtxps(raw, entry).to_rgba()


# --- 手写 PNG ---------------------------------------------------------------

PNG_SIG = b"\x89PNG\r\n\x1a\n"


def _png_chunk(ctype: bytes, payload: bytes) -> bytes:
    return (struct.pack(">I", len(payload)) + ctype + payload
            + struct.pack(">I", zlib.crc32(ctype + payload) & 0xFFFFFFFF))


def save_png(path: str, w: int, h: int, rgba: bytes, compress_level: int = 6) -> str:
    """把 RGBA 字节写成 8-bit RGBA PNG（IHDR/IDAT(zlib)/IEND，纯标准库）。"""
    if w <= 0 or h <= 0:
        raise ValueError("invalid PNG size %dx%d" % (w, h))
    if len(rgba) != w * h * 4:
        raise ValueError("rgba length %d != w*h*4 (%d)" % (len(rgba), w * h * 4))
    stride = w * 4
    raw = bytearray()
    for y in range(h):
        raw.append(0)                                # filter type 0 (None)
        raw += rgba[y * stride:(y + 1) * stride]
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)  # 8-bit RGBA (color type 6)
    png = (PNG_SIG
           + _png_chunk(b"IHDR", ihdr)
           + _png_chunk(b"IDAT", zlib.compress(bytes(raw), compress_level))
           + _png_chunk(b"IEND", b""))
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "wb") as f:
        f.write(png)
    return path


# --- GRP.BIN 容器 -----------------------------------------------------------

def default_grp_path() -> str | None:
    """默认 GRP.BIN 路径：环境变量 EVTSTUDIO_GRP/GRP_BIN → 脚本目录/当前目录的
    GRP.BIN（含 assets\\、game\\ 子目录）；也可直接作为命令行参数传入。"""
    for name in ("EVTSTUDIO_GRP", "GRP_BIN"):
        v = os.environ.get(name)
        if v and os.path.isfile(v):
            return v
    for p in GRP_CANDIDATES:
        if os.path.isfile(p):
            return p
    return None


class GrpArchive:
    """GRP.BIN 容器只读解析器。

    容器结构（实测，与 tools/fsys.py Archive 一致）：
        +0x00 u32 count      条目数
        +0x04 u32 off_unit   偏移单位（0x800）
        +0x08 u32 size_unit  大小单位（0x10）
        +0x0C u32 shift      索引字高位移位（16）
        +0x10 u32 mask       索引字大小掩码（0xffff）
        +0x14 u32 magic      0x000302fb
        +0x18 u32 unk18      0x902d0
        +0x1C u32 index[count]
            offset = (word >> shift) * off_unit
            size   = (word & mask) * size_unit
        data area 从 align(0x1C + count*4, 0x800) 开始。
    没有名字表：条目按序号（= EVT 资源表里的 id）访问。条目数据是 Shade-RLE
    压缩流；贴图条目解压后是 SHTXPS 流。
    """

    def __init__(self, path: str):
        self.path = path
        with open(path, "rb") as f:
            self.blob = f.read()
        if len(self.blob) < GRP_HDR_SIZE:
            raise TextureError("GRP header too short: %d B" % len(self.blob))
        (self.count, self.off_unit, self.size_unit, self.shift, self.mask,
         self.magic, self.unk18) = struct.unpack_from("<7I", self.blob, 0)
        if self.magic != GRP_MAGIC:
            raise TextureError("bad GRP magic 0x%08x (want 0x%08x)"
                               % (self.magic, GRP_MAGIC))
        if self.off_unit == 0 or self.size_unit == 0:
            raise TextureError("bad units off_unit=%d size_unit=%d"
                               % (self.off_unit, self.size_unit))
        if self.count > 1_000_000:
            raise TextureError("bad entry count %d" % self.count)
        idx_end = GRP_INDEX_OFF + self.count * 4
        if idx_end > len(self.blob):
            raise TextureError("index table out of range (%d > %d)"
                               % (idx_end, len(self.blob)))
        self.data_area = (idx_end + 0x7FF) & ~0x7FF
        self._entries: list[tuple[int, int, int]] = []  # (offset, size, word)
        for i in range(self.count):
            word = struct.unpack_from("<I", self.blob, GRP_INDEX_OFF + i * 4)[0]
            off = (word >> self.shift) * self.off_unit
            size = (word & self.mask) * self.size_unit
            self._entries.append((off, size, word))
        # 高频访问缓存（_describe_layer/texinfo 每 tick 多次调用；避开重复 RLE 解压）
        self._info_cache: dict = {}
        self._tex_cache: dict = {}

    # -- 基本访问 ----------------------------------------------------------
    def __len__(self) -> int:
        return self.count

    def _check(self, i: int) -> int:
        i = int(i)
        if not (0 <= i < self.count):
            raise IndexError("GRP entry %d out of range 0..%d" % (i, self.count - 1))
        return i

    def entry_info(self, i: int) -> dict:
        """条目元信息（不加载像素）；带缓存：index/offset/size/raw/raw_word/kind/magic/shtxps。"""
        i = self._check(i)
        cached = self._info_cache.get(i)
        if cached is not None:
            return cached
        off, size, word = self._entries[i]
        raw = self.blob[off:off + size]
        kind, _head = self._sniff_bytes(raw)
        hdr = None
        if kind == "SHTXPS":
            try:
                t = parse_shtxps(rle_decode(raw), entry=i)
                hdr = {"w": t.w, "h": t.h, "fmt": t.fmt,
                       "pal_count": t.pal_count, "pix_bytes": t.pix_bytes,
                       "log2w": t.log2w, "log2h": t.log2h,
                       "colors_used": t.colors_used()}
            except TextureError as e:
                hdr = {"error": str(e)}
        info = {"index": i, "offset": off, "size": size, "raw": raw,
                "raw_word": word, "word": word,
                "offset_units": off // self.off_unit,
                "size_units": (word & self.mask),
                "kind": kind, "magic": raw[:8], "shtxps": hdr}
        self._info_cache[i] = info
        return info

    def read(self, i: int) -> bytes:
        """取条目原始字节（容器内原样，通常是 Shade-RLE 压缩流）。"""
        i = self._check(i)
        off, size, _ = self._entries[i]
        if off + size > len(self.blob):
            raise TextureError("entry %d out of file bounds (off=%d size=%d file=%d)"
                               % (i, off, size, len(self.blob)))
        return self.blob[off:off + size]

    def bitstream(self, i: int) -> bytes:
        """取条目并做 Shade-RLE 解压（别名：decompress）。"""
        return rle_decode(self.read(i))

    decompress = bitstream

    # -- 类型嗅探 ----------------------------------------------------------
    def _sniff_bytes(self, raw: bytes) -> tuple[str, bytes]:
        if not raw:
            return "empty", b""
        probe = rle_sniff(raw)
        for blob in (probe, raw):
            if blob[:4] == SHTXPS_MAGIC:
                # 进一步区分 SHTXPS 子类型
                if blob[:6] == b"SHTXPS":
                    return "SHTXPS", blob
                return "SHTX", blob
        for blob in (raw, probe):
            for mg, label in EXTRA_MAGICS:
                if blob.startswith(mg):
                    return label, blob
        return "other", (probe or raw)

    def kind(self, i: int) -> str:
        """条目类型标签：SHTXPS / model(PSC6) / particle(PTC) / ... / empty / other。"""
        return self.entry_info(i)["kind"]

    # -- 贴图解码 ----------------------------------------------------------
    def texinfo(self, i: int) -> TexInfo:
        """GRP 条目 → TexInfo（RLE 解压 + SHTXPS 解析）；带缓存；非贴图条目抛 TextureError。"""
        i = self._check(i)
        cached = self._tex_cache.get(i)
        if cached is not None:
            return cached
        raw = self.read(i)
        if raw[:4] == SHTXPS_MAGIC:
            t = parse_shtxps(raw, entry=i)
        else:
            dec = rle_decode(raw)
            if dec[:4] != SHTXPS_MAGIC:
                raise TextureError("entry %d is not a SHTXPS texture (kind=%s, head=%r)"
                                   % (i, self.kind(i), dec[:8]))
            t = parse_shtxps(dec, entry=i)
        self._tex_cache[i] = t
        return t

    def decode(self, i: int) -> tuple[int, int, bytes]:
        """GRP 条目 → (w, h, RGBA bytes)。"""
        t = self.texinfo(i)
        return t.to_rgba()

    def extract_png(self, i: int, out_path: str) -> dict:
        """GRP 条目 → RGBA → PNG 文件；返回 {index, path, w, h, fmt, ...}。"""
        t = self.texinfo(i)
        w, h, rgba = t.to_rgba()
        save_png(out_path, w, h, rgba)
        colors = len({rgba[k:k + 4] for k in range(0, len(rgba), 4)})
        return {"index": i, "path": out_path, "w": w, "h": h, "fmt": t.fmt,
                "pal_count": t.pal_count, "colors_used": t.colors_used(),
                "colors": colors,
                "pix_bytes": t.pix_bytes, "size": self._entries[i][1],
                "offset": self._entries[i][0]}

    # -- 名字（GRP 无名字表） ----------------------------------------------
    def list_names(self) -> list[str]:
        """GRP.BIN 没有名字表（index-only 容器），返回空列表。"""
        return []

    def find_entry_by_name(self, name) -> int | None:
        """按名字查条目：GRP 无名字表，仅接受条目号（int 或纯数字字符串）。

        其他字符串一律返回 None（不会猜测）。需要名字 → 由上层（EVT/资源表）映射。
        """
        if isinstance(name, bool):
            return None
        if isinstance(name, int):
            return name if 0 <= name < self.count else None
        s = str(name).strip()
        if s.isdigit():
            n = int(s)
            return n if 0 <= n < self.count else None
        return None

    # -- 统计 --------------------------------------------------------------
    def stats(self, verify: bool = False) -> dict:
        """全量条目分类统计；verify=True 时顺便全量 RLE/解析校验 SHTXPS。"""
        kinds: dict[str, int] = {}
        fmt_count: dict[str, int] = {}
        tex_ok = tex_bad = 0
        tex_ids: list[int] = []
        for i in range(self.count):
            off, size, _ = self._entries[i]
            raw = self.blob[off:off + size]
            kind, _ = self._sniff_bytes(raw)
            kinds[kind] = kinds.get(kind, 0) + 1
            if not kind.startswith("SHTX"):
                continue
            if verify:
                try:
                    t = parse_shtxps(rle_decode(raw), entry=i)
                    fmt_count[t.fmt] = fmt_count.get(t.fmt, 0) + 1
                    tex_ok += 1
                    tex_ids.append(i)
                except TextureError:
                    tex_bad += 1
            else:
                # 只解头部（前 96 字节足够覆盖 20B 头）
                head = rle_sniff(raw, 96)
                try:
                    pc = struct.unpack_from("<H", head, 6)[0]
                    fmt = "T4" if pc == 16 else ("T8" if pc == 256 else "T?%d" % pc)
                    fmt_count[fmt] = fmt_count.get(fmt, 0) + 1
                except struct.error:
                    fmt_count["bad"] = fmt_count.get("bad", 0) + 1
                if kind == "SHTXPS":
                    tex_ok += 1
                else:
                    tex_bad += 1
        return {"count": self.count, "data_area": self.data_area,
                "kinds": dict(sorted(kinds.items(), key=lambda kv: -kv[1])),
                "shtxps_fmt": fmt_count, "tex_ok": tex_ok, "tex_bad": tex_bad,
                "file_size": len(self.blob),
                "header": {"count": self.count, "off_unit": self.off_unit,
                           "size_unit": self.size_unit, "shift": self.shift,
                           "mask": self.mask, "magic": self.magic,
                           "unk18": self.unk18}}


# --- 自测 -------------------------------------------------------------------

def selftest(grp_path: str | None = None, out_dir: str | None = None,
             ids: list[int] | None = None, seed: int = 20261216,
             random_n: int = 5) -> list[dict]:
    """自测：前 5 个 SHTXPS 条目 + 若干随机贴图（+ 指定 ids）→ PNG。"""
    grp_path = grp_path or default_grp_path()
    if not grp_path:
        raise SystemExit("找不到 GRP.BIN；请显式传入路径或设置 EVTSTUDIO_GRP")
    if out_dir is None:
        out_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")
    arc = GrpArchive(grp_path)
    st = arc.stats()
    print("GRP: %s" % grp_path)
    print("  file=%d B count=%d data_area=0x%x" % (st["file_size"], st["count"],
                                                    st["data_area"]))
    print("  header: count=%d off_unit=0x%x size_unit=0x%x shift=%d mask=0x%x "
          "magic=0x%08x unk18=0x%x" % (st["header"]["count"],
                                        st["header"]["off_unit"],
                                        st["header"]["size_unit"],
                                        st["header"]["shift"],
                                        st["header"]["mask"],
                                        st["header"]["magic"],
                                        st["header"]["unk18"]))
    print("  kinds: %s" % st["kinds"])
    print("  SHTXPS fmt: %s" % st["shtxps_fmt"])

    # 收集 SHTXPS 条目号
    tex_ids = [i for i in range(arc.count)
               if arc._sniff_bytes(arc.blob[arc._entries[i][0]:
                                            arc._entries[i][0] + arc._entries[i][1]])[0]
               == "SHTXPS"]
    chosen: list[int] = []
    for i in tex_ids[:5]:
        if i not in chosen:
            chosen.append(i)
    if ids:
        for i in ids:
            if 0 <= i < arc.count and i not in chosen:
                chosen.append(i)
    rng = random.Random(seed)
    pool = [i for i in tex_ids if i not in chosen]
    for i in rng.sample(pool, min(random_n, len(pool))):
        chosen.append(i)

    results = []
    print("\n%-6s %-8s %-11s %-4s %-5s %-6s %-6s %s"
          % ("id", "size", "dims", "fmt", "pal", "used", "colors", "png"))
    for i in chosen:
        out_path = os.path.join(out_dir, "grp_%04d.png" % i)
        r = arc.extract_png(i, out_path)
        rgba = None
        # 颜色数（去重 RGBA，统计实际颜色，用于确认调色板展开正确）
        t = arc.texinfo(i)
        w, h, rgba = t.to_rgba()
        colors = len({rgba[k:k + 4] for k in range(0, len(rgba), 4)})
        r["colors"] = colors
        r["sha256_len"] = len(rgba)
        results.append(r)
        print("%-6d %-8d %-11s %-4s %-5d %-6d %-6d %s"
              % (i, r["size"], "%dx%d" % (w, h), r["fmt"], r["pal_count"],
                 r["colors_used"], colors, out_path))
    print("\nselftest ok: %d PNG -> %s" % (len(results), out_dir))
    return results


# --- CLI --------------------------------------------------------------------

def _usage() -> str:
    return __doc__.split("用法：", 1)[-1] if "用法：" in (__doc__ or "") else ""


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(_usage())
        return 0
    cmd, rest = argv[0], argv[1:]
    grp = default_grp_path()

    def take_opt(name: str, default=None):
        nonlocal rest
        if name in rest:
            k = rest.index(name)
            v = rest[k + 1] if k + 1 < len(rest) else None
            del rest[k:k + 2]
            return v
        return default

    def take_grp() -> str | None:
        nonlocal rest
        if rest and rest[-1].lower().endswith("grp.bin"):
            p = rest.pop()
            return p
        return grp

    if cmd == "stats":
        p = take_grp()
        if not p:
            print("找不到 GRP.BIN"); return 2
        arc = GrpArchive(p)
        st = arc.stats(verify="--verify" in rest)
        print("GRP: %s" % p)
        for k in ("file_size", "count", "data_area", "kinds", "shtxps_fmt",
                  "tex_ok", "tex_bad", "header"):
            print("  %s: %s" % (k, st[k]))
        return 0

    if cmd == "list":
        p = take_grp()
        lim = int(take_opt("--limit", "0") or 0)
        if not p:
            print("找不到 GRP.BIN"); return 2
        arc = GrpArchive(p)
        n = arc.count if lim <= 0 else min(lim, arc.count)
        for i in range(n):
            info = arc.entry_info(i)
            extra = ""
            if info["shtxps"] and "error" not in info["shtxps"]:
                h = info["shtxps"]
                extra = "%dx%d %s pal=%d used=%d" % (h["w"], h["h"], h["fmt"],
                                                     h["pal_count"],
                                                     h["colors_used"])
            print("%4d  0x%08x  %7d B  %-16s %s"
                  % (i, info["offset"], info["size"], info["kind"], extra))
        return 0

    if cmd == "info":
        if not rest:
            print("用法: info <id> [GRP.BIN]"); return 2
        i = int(rest.pop(0), 0)
        p = take_grp()
        if not p:
            print("找不到 GRP.BIN"); return 2
        arc = GrpArchive(p)
        info = arc.entry_info(i)
        info = dict(info)
        info["raw"] = "<%d B: %s>" % (len(info["raw"]), info["raw"][:8].hex())
        for k, v in info.items():
            print("  %-12s %s" % (k, v))
        return 0

    if cmd == "png":
        if len(rest) < 2:
            print("用法: png <id> <out.png> [GRP.BIN]"); return 2
        i = int(rest.pop(0), 0)
        out = rest.pop(0)
        p = take_grp()
        if not p:
            print("找不到 GRP.BIN"); return 2
        arc = GrpArchive(p)
        r = arc.extract_png(i, out)
        print("entry %d -> %s  %dx%d %s pal=%d used=%d colors=%d"
              % (i, r["path"], r["w"], r["h"], r["fmt"], r["pal_count"],
                 r["colors_used"], r["colors"]))
        return 0

    if cmd == "selftest":
        out = take_opt("--out")
        ids_s = take_opt("--ids")
        p = take_grp()
        ids = [int(x, 0) for x in ids_s.split(",")] if ids_s else None
        selftest(p, out, ids=ids)
        return 0

    print("未知命令 %r\n%s" % (cmd, _usage()))
    return 2


if __name__ == "__main__":
    sys.exit(main())
