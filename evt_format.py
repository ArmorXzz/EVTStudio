# -*- coding: utf-8 -*-
"""
evt_format.py —— EVT.BIN 容器 + Shade-RLE + EVT（EvtMapProg）结构解析 / 打包 / 编辑

本模块为 EVTStudio（EVT 预览器/编辑器）的核心格式层，自包含（仅标准库），
不依赖 eboot-re 下的工具代码；结论来自 eboot-re 的逆向文档：
  docs/18_evt_deep_dive.md、docs/13_evt_bytecode.md、
  _scratch/evtops.md、tools/fsys.py、tools/bytecode.py、tools/shtxps.py。

EVT.BIN 外形（FSYS 归档）：
  header 7×u32: count, off_unit, size_unit, shift, mask, magic, unk18
      实测：63, 0x800, 8, 17, 0x1ffff, 0x0002002a, 0x4002a
  index[count] u32 @0x1C:  offset=(e>>shift)*off_unit, size=(e&mask)*size_unit
  每个条目 = Shade-RLE 压缩流 → 解压后为 EVT 三段式数据（见 EvtProgram）。
"""
from __future__ import annotations

import struct

# FSYS 头默认值（EVT.BIN 实测）
FSYS_DEFAULT = {
    "off_unit": 0x800,
    "size_unit": 8,
    "shift": 17,
    "mask": 0x1FFFF,
    "magic": 0x0002002A,
    "unk18": 0x4002A,
}
FSYS_FIRST_OFF = 0x1800     # 原 EVT.BIN 第一个条目的偏移（0x800 对齐）
FSYS_ALIGN = 0x800


# ---------------------------------------------------------------------------
# Shade-RLE（复刻 EBOOT Shade_DecodeRLE@0x08904000）
# ---------------------------------------------------------------------------
def rle_decode(src: bytes, expect: int | None = None) -> bytes:
    """Shade RLE 解码。

    token 规则:
      b==0            -> 结束
      b&0x80          -> LZ77 回引: len=((b&0x7f)>>5)+4, off=next|((b&0x1f)<<8);
                         之后 (b&0xE0)==0x60 的字节继续续拷 cnt=b&0x1f 次
      b&0x40          -> RLE 填充: cnt=b&0x0f（b&0x10 时再读 1 字节拼 12 位）,
                         再读 1 字节值, 填 cnt+4 次
      b&0x20          -> 长字面量: cnt=next|((b&0x1f)<<8)
      其它            -> 短字面量: cnt=b&0x1f
    """
    out = bytearray()
    i, n = 0, len(src)
    while i < n:
        b = src[i]
        i += 1
        if b == 0:
            break
        if b & 0x80:  # LZ77 回引
            if i >= n:
                raise ValueError("ShadeRLE: truncated backref")
            ln = ((b & 0x7F) >> 5) + 4
            off = src[i] | ((b & 0x1F) << 8)
            i += 1
            sp = len(out) - off
            if sp < 0:
                raise ValueError("ShadeRLE: bad backref off=%d at %d" % (off, i))
            for _ in range(ln):
                out.append(out[sp])
                sp += 1
            while i < n and (src[i] & 0xE0) == 0x60:  # 同源续拷
                cnt = src[i] & 0x1F
                i += 1
                for _ in range(cnt):
                    out.append(out[sp])
                    sp += 1
        elif b & 0x40:  # RLE 填充
            cnt = b & 0x0F
            if b & 0x10:
                if i >= n:
                    raise ValueError("ShadeRLE: truncated fill")
                cnt = src[i] | ((b & 0x0F) << 8)
                i += 1
            if i >= n:
                raise ValueError("ShadeRLE: truncated fill value")
            v = src[i]
            i += 1
            out += bytes([v]) * (cnt + 4)
        elif b & 0x20:  # 长字面量
            if i >= n:
                raise ValueError("ShadeRLE: truncated literal")
            cnt = src[i] | ((b & 0x1F) << 8)
            i += 1
            out += src[i:i + cnt]
            i += cnt
        else:  # 短字面量
            cnt = b & 0x1F
            out += src[i:i + cnt]
            i += cnt
        if expect is not None and len(out) > expect:
            del out[expect:]
    if expect is not None and len(out) != expect:
        raise ValueError("ShadeRLE: decoded %d != expected %d" % (len(out), expect))
    return bytes(out)


def rle_encode(data: bytes) -> bytes:
    """Shade RLE 编码（贪心：RLE 填充 + LZ 回引 + 字面量；decode_encode 往返自证）。

    合法 token 集合与 rle_decode 对应；输出以 0 结束。
    """
    out = bytearray()
    n = len(data)
    i = 0
    # 4 字节哈希 -> 最近位置（单链足够快；压缩率对 EVT 数据足够）
    seen: dict[bytes, int] = {}

    def emit_literal(start: int, end: int) -> None:
        # 拆成长短字面量（长 ≤ 0x1FFF，短 ≤ 0x1F）
        p = start
        while p < end:
            k = min(end - p, 0x1FFF)
            if k <= 0x1F:
                out.append(k)
            else:
                out.append(0x20 | (k >> 8))
                out.append(k & 0xFF)
            out.extend(data[p:p + k])
            p += k

    lit_start = 0

    def flush_literal(upto: int) -> None:
        nonlocal lit_start
        if upto > lit_start:
            emit_literal(lit_start, upto)
        lit_start = upto

    while i < n:
        # 1) RLE 填充候选：连续相同字节 >= 4
        run = 1
        while i + run < n and data[i + run] == data[i] and run < 0x1003:
            run += 1
        best_len = 0
        best_dist = 0
        best_rle = False
        if run >= 4:
            best_rle = True

        # 2) LZ 候选：查 4 字节哈希
        if i + 4 <= n:
            key = data[i:i + 4]
            j = seen.get(key)
            if j is not None and j < i:
                dist = i - j
                if dist <= 0x1FFF:
                    ln = 4
                    # 先试 7 字节内（初始 token 上限 7），再续
                    lim = min(n - i, 0x101F)
                    while ln < lim and data[j + ln] == data[i + ln]:
                        ln += 1
                    if ln >= 4 and (not best_rle or ln > run):
                        best_len = ln
                        best_dist = dist
                        best_rle = False
        # 更新哈希（在编码当前位置时登记）
        if i + 4 <= n:
            seen[data[i:i + 4]] = i

        if best_rle:
            flush_literal(i)
            cnt = min(run, 0x1003)
            rem = run
            # 按 ≤0x1003 拆
            p = i
            while rem >= 4:
                chunk = min(rem, 0x1003)
                c = chunk - 4
                if c <= 15:
                    out.append(0x40 | c)
                else:
                    out.append(0x40 | 0x10 | ((c >> 8) & 0x0F))
                    out.append(c & 0xFF)
                out.append(data[p])
                p += chunk
                rem -= chunk
            i += run
            lit_start = i
            if i < n:
                seen[data[i:i + 4]] = i
        elif best_len >= 4:
            flush_literal(i)
            ln = best_len
            dist = best_dist
            first = min(ln, 7)
            out.append(0x80 | ((first - 4) << 5) | (dist >> 8))
            out.append(dist & 0xFF)
            rem = ln - first
            while rem > 0:
                c = min(rem, 31)
                out.append(0x60 | c)
                rem -= c
            # 更新哈希（匹配区间内每字节登记，方便后续匹配）
            end = i + ln
            p = i + 1
            while p + 4 <= end and p < n:
                seen[data[p:p + 4]] = p
                p += 1
            i = end
            lit_start = i
        else:
            i += 1
    flush_literal(n)
    out.append(0)
    return bytes(out)


# ---------------------------------------------------------------------------
# EVT 程序结构（解压后三段式布局）
# ---------------------------------------------------------------------------
def a4(v: int) -> int:
    return (v + 3) & ~3


def _u16(b, o):
    return struct.unpack_from("<H", b, o)[0]


def _s16(b, o):
    return struct.unpack_from("<h", b, o)[0]


def _u32(b, o):
    return struct.unpack_from("<I", b, o)[0]


class Key:
    """一条 key：data = (t0 u32, t1 u32) + 参数体（整段可原地修改）。"""

    __slots__ = ("data",)

    def __init__(self, data: bytes | bytearray):
        self.data = bytearray(data)

    @property
    def t0(self) -> int:
        return _u32(self.data, 0) if len(self.data) >= 4 else 0

    @t0.setter
    def t0(self, v: int):
        if len(self.data) < 4:
            self.data += b"\x00" * (4 - len(self.data))
        struct.pack_into("<I", self.data, 0, int(v) & 0xFFFFFFFF)

    @property
    def t1(self) -> int:
        return _u32(self.data, 4) if len(self.data) >= 8 else 0

    @t1.setter
    def t1(self, v: int):
        if len(self.data) < 8:
            self.data += b"\x00" * (8 - len(self.data))
        struct.pack_into("<I", self.data, 4, int(v) & 0xFFFFFFFF)

    def copy(self) -> "Key":
        return Key(bytes(self.data))


class Node:
    """TT 节点：op 单独保存；b1/b6 为加载器不读的保留位；blob 为内联参数；keys 为时间窗。"""

    __slots__ = ("op", "b1", "script", "b6", "blob", "keys")

    def __init__(self, op=1, b1=0, script=-1, b6=0, blob=b"", keys=None):
        self.op = op
        self.b1 = b1
        self.script = script
        self.b6 = b6
        self.blob = bytearray(blob)
        self.keys: list[Key] = list(keys or [])

    def copy(self) -> "Node":
        return Node(self.op, self.b1, self.script, self.b6, bytes(self.blob),
                    [k.copy() for k in self.keys])


class ParseError(Exception):
    pass


class EvtProgram:
    """一个 EVT 程序（解压后的完整三段式数据，可解析→编辑→pack 回字节）。"""

    def __init__(self):
        self.pad = 0
        self.evs: list[bytes] = []
        self.scripts: list[tuple[int, bytes]] = []   # (aux, data)
        self.nodes: list[Node] = []

    # -- 解析 --------------------------------------------------------------
    @classmethod
    def parse(cls, blob: bytes) -> "EvtProgram":
        p = cls()
        if len(blob) < 8:
            raise ParseError("EVT: data too short (%d B)" % len(blob))
        p.n_scripts = _u16(blob, 0)
        p.n_tt = _u16(blob, 2)
        p.n_evs = _u16(blob, 4)
        p.pad = _u16(blob, 6)
        pos = 8
        try:
            for _ in range(p.n_evs):
                pos = a4(pos)
                size = _u32(blob, pos)
                pos += 4
                p.evs.append(bytes(blob[pos:pos + size]))
                pos += size
            for _ in range(p.n_scripts):
                pos = a4(pos)
                size = _s16(blob, pos)
                aux = _u16(blob, pos + 2)
                if size < 0:
                    raise ParseError("negative script size at 0x%x" % pos)
                p.scripts.append((aux, bytes(blob[pos + 4:pos + 4 + size])))
                pos = pos + 4 + size
            for ti in range(p.n_tt):
                pos = a4(pos)
                rec_off = pos
                op = blob[pos]
                b1 = blob[pos + 1]
                script = _s16(blob, pos + 2)
                blob_len = _s16(blob, pos + 4)
                b6 = _s16(blob, pos + 6)
                if blob_len < 0:
                    raise ParseError("TT[%d] negative blob_len at 0x%x" % (ti, rec_off))
                q = pos + 8
                if blob_len > 0:
                    if q + blob_len > len(blob):
                        raise ParseError("TT[%d] blob out of range" % ti)
                    bdata = bytes(blob[q:q + blob_len])
                    q = a4(q + blob_len)
                else:
                    bdata = b""
                kc = _u16(blob, q)
                q = a4(q + 2)
                keys: list[Key] = []
                for _k in range(kc):
                    q = a4(q)
                    if q + 4 > len(blob):
                        raise ParseError("TT[%d] key out of range at 0x%x" % (ti, q))
                    ln = _u32(blob, q)
                    if ln > 0x10000 or q + 4 + ln > len(blob):
                        raise ParseError("TT[%d] bad key len %d at 0x%x" % (ti, ln, q))
                    keys.append(Key(blob[q + 4:q + 4 + ln]))
                    q += 4 + ln
                p.nodes.append(Node(op, b1, script, b6, bdata, keys))
                pos = q
        except (IndexError, struct.error) as ex:
            raise ParseError("EVT parse failed at 0x%x: %s" % (pos, ex))
        p.end = pos
        return p

    # -- 打包 --------------------------------------------------------------
    def pack(self) -> bytes:
        """按加载器契约重排为解压后的三段式字节串（4 字节对齐）。"""
        out = bytearray()
        out += struct.pack("<4H", len(self.scripts), len(self.nodes),
                           len(self.evs), self.pad)
        pos = 8
        for ev in self.evs:
            pos = a4(pos)
            out += b"\x00" * (pos - len(out))
            out += struct.pack("<I", len(ev))
            out += ev
            pos += 4 + len(ev)
        for aux, data in self.scripts:
            pos = a4(pos)
            out += b"\x00" * (pos - len(out))
            out += struct.pack("<hH", len(data), aux)
            out += data
            pos += 4 + len(data)
        for nd in self.nodes:
            pos = a4(pos)
            out += b"\x00" * (pos - len(out))
            out += struct.pack("<BBhhh", nd.op & 0xFF, nd.b1 & 0xFF,
                               nd.script, len(nd.blob), nd.b6)
            pos += 8
            if nd.blob:
                out += nd.blob
                pos += len(nd.blob)
                pos = a4(pos)
                out += b"\x00" * (pos - len(out))
            out += struct.pack("<H", len(nd.keys))
            pos += 2
            pos = a4(pos)
            out += b"\x00" * (pos - len(out))
            for k in nd.keys:
                pos = a4(pos)
                out += b"\x00" * (pos - len(out))
                out += struct.pack("<I", len(k.data))
                out += k.data
                pos += 4 + len(k.data)
        pos = a4(pos)
        out += b"\x00" * (pos - len(out))
        return bytes(out)

    # -- 摘要 --------------------------------------------------------------
    def summary(self) -> dict:
        ops: dict[int, int] = {}
        tmax = -1
        nk = 0
        for nd in self.nodes:
            ops[nd.op] = ops.get(nd.op, 0) + 1
            for k in nd.keys:
                nk += 1
                if k.t1 > tmax:
                    tmax = k.t1
        return {
            "scripts": len(self.scripts), "nodes": len(self.nodes),
            "evs": len(self.evs), "keys": nk,
            "tmax": tmax, "ops": dict(sorted(ops.items())),
        }


# ---------------------------------------------------------------------------
# EVT.BIN FSYS 容器
# ---------------------------------------------------------------------------
class EvtEntry:
    """一个 EVT 条目：raw（压缩流）/ dec（解压数据）/ prog（解析结果）。"""

    __slots__ = ("index", "off", "raw_size", "e", "raw", "dec", "prog", "dirty")

    def __init__(self, index, off, raw_size, e, raw, dec):
        self.index = index
        self.off = off
        self.raw_size = raw_size
        self.e = e
        self.raw = raw          # 原始压缩字节（未改动时重建可复用）
        self.dec = dec          # 解压后字节
        self.prog: EvtProgram | None = None
        self.dirty = False


class EvtContainer:
    """EVT.BIN 读写器：解析 FSYS 头/索引 → 每条目 Shade-RLE 解压 → EvtProgram。"""

    def __init__(self, path: str | None = None, blob: bytes | None = None):
        if blob is None:
            if path is None:
                raise ValueError("需要 path 或 blob")
            with open(path, "rb") as f:
                blob = f.read()
            self.path = path
        else:
            self.path = None
        self.blob = blob
        if len(blob) < 0x1C:
            raise ParseError("EVT.BIN 太小")
        (self.count, self.off_unit, self.size_unit, self.shift, self.mask,
         self.magic, self.unk18) = struct.unpack_from("<7I", blob, 0)
        self.header = {
            "count": self.count, "off_unit": self.off_unit, "size_unit": self.size_unit,
            "shift": self.shift, "mask": self.mask, "magic": self.magic, "unk18": self.unk18,
        }
        self.entries: list[EvtEntry] = []
        for i in range(self.count):
            e = struct.unpack_from("<I", blob, 0x1C + i * 4)[0]
            off = (e >> self.shift) * self.off_unit
            size = (e & self.mask) * self.size_unit
            raw = blob[off:off + size] if size else b""
            dec = rle_decode(raw) if raw else b""
            self.entries.append(EvtEntry(i, off, size, e, raw, dec))
        # 0x800..0x1800：索引区之后、首条目之前有一份不在 FSYS 索引里的额外 EVT 程序
        # （0x800 处 331B 压缩 → 824B；不在 63 条索引内）。重建时原样保留，避免丢数据。
        self.extra = blob[FSYS_ALIGN:FSYS_FIRST_OFF] if len(blob) >= FSYS_FIRST_OFF else b""

    def extra_program(self) -> "EvtProgram | None":
        """解析 0x800 处的额外 EVT 程序（索引外）；不存在/解析失败返回 None。"""
        if not self.extra:
            return None
        try:
            dec = rle_decode(self.extra)
            if not dec:
                return None
            return EvtProgram.parse(dec)
        except Exception:
            return None

    def program(self, i: int, cache: bool = True) -> EvtProgram:
        ent = self.entries[i]
        if ent.prog is None:
            ent.prog = EvtProgram.parse(ent.dec)
        return ent.prog

    def set_dec(self, i: int, dec: bytes) -> None:
        ent = self.entries[i]
        ent.dec = bytes(dec)
        ent.prog = None
        ent.dirty = True

    def rebuild(self) -> bytes:
        """重建 EVT.BIN（未改动条目复用原始压缩字节；改动条目重新 Shade-RLE 编码）。"""
        count = self.count
        raws: list[bytes] = []
        for ent in self.entries:
            if not ent.dirty and ent.raw_size:
                raws.append(ent.raw)
            elif ent.dec:
                raws.append(rle_encode(ent.dec))
            else:
                raws.append(b"")
        # 计算偏移（0x800 对齐，从 0x1800 起）
        offs: list[int] = []
        cur = FSYS_FIRST_OFF
        for raw in raws:
            if len(raw) == 0:
                offs.append(0)
                continue
            offs.append(cur)
            cur += ((len(raw) + FSYS_ALIGN - 1) // FSYS_ALIGN) * FSYS_ALIGN
        total = ((cur + FSYS_ALIGN - 1) // FSYS_ALIGN) * FSYS_ALIGN
        buf = bytearray(total)
        struct.pack_into("<7I", buf, 0, count, self.off_unit, self.size_unit,
                         self.shift, self.mask, self.magic, self.unk18)
        if self.extra:
            buf[FSYS_ALIGN:FSYS_ALIGN + len(self.extra)] = self.extra
        for i, raw in enumerate(raws):
            if not raw:
                continue
            e = ((offs[i] // self.off_unit) << self.shift) | \
                ((len(raw) + self.size_unit - 1) // self.size_unit)
            struct.pack_into("<I", buf, 0x1C + i * 4, e & 0xFFFFFFFF)
            pad = ((len(raw) + self.size_unit - 1) // self.size_unit) * self.size_unit
            buf[offs[i]:offs[i] + len(raw)] = raw
            if pad > len(raw):
                buf[offs[i] + len(raw):offs[i] + pad] = b"\x00" * (pad - len(raw))
        return bytes(buf)


# ---------------------------------------------------------------------------
# 快捷函数
# ---------------------------------------------------------------------------
def load_evt(path: str) -> EvtContainer:
    return EvtContainer(path)


def parse_evt_file(path: str) -> list[EvtProgram]:
    """只解压/解析所有非空条目，返回 EvtProgram 列表（空条目给 None）。"""
    c = EvtContainer(path)
    out = []
    for i in range(c.count):
        if c.entries[i].dec:
            out.append(c.program(i))
        else:
            out.append(None)
    return out


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("用法: python evt_format.py EVT.BIN [--selftest]")
        raise SystemExit(2)
    path = sys.argv[1]
    c = EvtContainer(path)
    print("EVT:", path)
    print("header:", {k: hex(v) if isinstance(v, int) else v for k, v in c.header.items()})
    ok = bad = 0
    for i, ent in enumerate(c.entries):
        if not ent.dec:
            print("entry %2d: empty" % i)
            continue
        try:
            prog = c.program(i)
            packed = prog.pack()
            same = packed == ent.dec
            if same:
                ok += 1
            else:
                bad += 1
            print("entry %2d: dec=%6d nodes=%3d keys=%4d pack_roundtrip=%s"
                  % (i, len(ent.dec), len(prog.nodes),
                     sum(len(n.keys) for n in prog.nodes), "OK" if same else "DIFF"))
        except Exception as ex:
            bad += 1
            print("entry %2d: ERROR %s" % (i, ex))
    print("roundtrip: ok=%d bad=%d" % (ok, bad))
    # 全文件重建（未改动）应逐字节一致
    rb = c.rebuild()
    print("rebuild identical:", rb == c.blob, "len", len(rb), "vs", len(c.blob))
