"""EVTStudio — 资产读取/解码层。

读取 EVT 引用的外部资产（全部由用户导入，脚本不内置任何资产数据）：
  * DAT.BIN     — FSYS 容器（60 成员，5 字头，索引 @0x14），成员经 Shade-RLE 解压。
                  成员 11 = 2File10：cue 表（3013×16B @0x1C）+ BGM 属性表（41×16B @0xBC6C）
                  成员 13 = 2File12：名称表（cue 名 3012 + BGM 名 41）
                  成员 45 = 2File44：EVT 声音表（表0：4 个 BGM 索引 @0x1C；表1：250 个 cue 索引 @0x24）
  * PSPSND.BIN  — 段落容器（count=2125, chunk 2048, scale 64, shift 15, mask 0x7fff）。
                  每段：+0x20 "PPHD" → PPTN（program 表）+ PPVA（样本记录表）；音频基址 = 段起 + desc2_off。
                  样本 = 无头 PS-ADPCM（16B 一帧，flag 字节在 +1，0x07 终止、0x06/0x03 循环标记）。
  * PSPBGM.BIN  — FSYS 容器（40 轨，索引 @0x14），条目为 ATRAC3+ RIFF；经 at3tool.exe 解码成 WAV。
  * GRP.BIN     — FSYS 容器（1271 条 SHTXPS 贴图）；2D 特效贴图预览可选。
"""
from __future__ import annotations

import os
import struct
import subprocess
import tempfile

from evt_format import rle_decode

# ---------------------------------------------------------------- FSYS 容器
class Fsys:
    """通用 FSYS 容器：{count, off_unit, size_unit, shift, mask, [magic, unk]} + 索引表。"""

    def __init__(self, path: str, idx_off: int = 0x14):
        self.path = path
        with open(path, "rb") as f:
            self.blob = f.read()
        if len(self.blob) < idx_off + 4:
            raise ValueError("文件太小: %s" % path)
        self.count, self.off_unit, self.size_unit, self.shift, self.mask = \
            struct.unpack_from("<5I", self.blob, 0)
        self.idx_off = idx_off
        self.entries: list[tuple[int, int, int]] = []
        for i in range(self.count):
            if idx_off + 4 * i + 4 > len(self.blob):
                break
            e = struct.unpack_from("<I", self.blob, idx_off + 4 * i)[0]
            off = (e >> self.shift) * self.off_unit
            size = (e & self.mask) * self.size_unit
            self.entries.append((off, size, e))

    def read(self, i: int) -> bytes:
        off, size, _ = self.entries[i]
        return self.blob[off:off + size]

    def __len__(self):
        return len(self.entries)


class Dat:
    """DAT.BIN：61 成员；索引 @0x14；成员经 Shade-RLE 解压。成员号 1 基。"""

    def __init__(self, path: str):
        self.path = path
        self.fsys = Fsys(path, idx_off=0x14)
        self._cache: dict[int, bytes] = {}

    def raw(self, m: int) -> bytes:
        return self.fsys.read(m - 1)

    def member(self, m: int) -> bytes:
        if m not in self._cache:
            raw = self.raw(m)
            self._cache[m] = rle_decode(raw) if raw else b""
        return self._cache[m]


# ---------------------------------------------------------------- DAT 表
def _cstr(b: bytes, off: int) -> str:
    if off <= 0 or off >= len(b):
        return ""
    end = b.find(b"\x00", off)
    if end < 0:
        end = len(b)
    try:
        return b[off:end].decode("cp932", "replace")
    except Exception:
        return ""


class DatTables:
    """DAT.BIN 中 EVT/音频相关表：cue 表、BGM 表、名称表、EVT 声音表。"""

    def __init__(self, dat: Dat):
        self.dat = dat
        self.d10 = dat.member(11)   # cue 表 + BGM 属性表
        self.d12 = dat.member(13)   # cue 名 + BGM 名
        self.d44 = dat.member(45)   # EVT 声音表
        # cue 表：3013 条 × 16B @0x1C
        self.cues: list[tuple[int, int, int, int, int, int]] = []
        n_cue = struct.unpack_from("<H", self.d10, 0x18)[0]
        n_cue = n_cue if 0 < n_cue < 4096 else 3013
        for c in range(n_cue):
            o = 0x1C + 16 * c
            if o + 16 > len(self.d10):
                break
            s, k, prg, note, z, a, b, z2 = struct.unpack_from("<8H", self.d10, o)
            self.cues.append((s, k, prg, note, a, b))
        # 名称表：cue 名 3013 ptrs @0x1C；BGM 名 41 ptrs @0x10078
        self.cue_names: list[str] = []
        if len(self.d12) >= 0x1C + 4 * 3013:
            ptrs = struct.unpack_from("<3013I", self.d12, 0x1C)
            self.cue_names = [_cstr(self.d12, p) for p in ptrs]
        self.bgm_names: list[str] = []
        if len(self.d12) >= 0x10078 + 4 * 41:
            bptrs = struct.unpack_from("<41I", self.d12, 0x10078)
            self.bgm_names = [_cstr(self.d12, p) for p in bptrs]
        # EVT 声音表：2File44
        self.evt_bgm_tbl: tuple[int, ...] = ()
        self.evt_cue_tbl: tuple[int, ...] = ()
        if len(self.d44) >= 0x24:
            self.evt_bgm_tbl = struct.unpack_from("<4h", self.d44, 0x1C)
            n = min(250, (len(self.d44) - 0x24) // 2)
            self.evt_cue_tbl = struct.unpack_from("<%dh" % n, self.d44, 0x24)

    # ---- EVT 外部命令索引 → cue / bgm
    def evt_bgm(self, idx: int):
        if 0 <= idx < len(self.evt_bgm_tbl):
            return self.evt_bgm_tbl[idx]
        return None

    def evt_voice_cue(self, idx: int):
        if 0 <= idx < len(self.evt_cue_tbl):
            c = self.evt_cue_tbl[idx]
            return c if c >= 0 else None
        return None

    def cue_name(self, cue: int) -> str:
        if 0 <= cue < len(self.cue_names):
            return self.cue_names[cue]
        return ""

    def bgm_name(self, bgmno: int) -> str:
        if 0 <= bgmno < len(self.bgm_names):
            return self.bgm_names[bgmno]
        return ""

    def cue(self, cue: int):
        if 0 <= cue < len(self.cues):
            return self.cues[cue]
        return None


# ---------------------------------------------------------------- PSPSND
class Psnd:
    """PSPSND.BIN 段落容器 + PS-ADPCM 解码。"""

    COEF = ((0, 0), (60, 0), (115, -52), (98, -55), (122, -60))

    def __init__(self, path: str):
        self.path = path
        with open(path, "rb") as f:
            self.blob = f.read()
        if len(self.blob) < 0x18:
            raise ValueError("PSPSND 太小")
        self.count, self.chunk, self.scale, self.shift, self.mask = \
            struct.unpack_from("<5I", self.blob, 0)
        if self.chunk != 2048 or self.shift != 15:
            raise ValueError("不是 PSPSND 容器 (chunk=%d shift=%d)" % (self.chunk, self.shift))
        self._sec: dict[int, dict] = {}

    def _entry_off(self, i: int) -> tuple[int, int]:
        e = struct.unpack_from("<I", self.blob, 0x14 + 4 * i)[0]
        return (e >> self.shift) * self.chunk, (e & self.mask) * self.scale

    def section(self, i: int):
        """解析第 i 段（0 基）；非 PPHD 段返回 None。"""
        if i in self._sec:
            return self._sec[i]
        self._sec[i] = None
        if i < 0 or i >= self.count:
            return None
        s, sz = self._entry_off(i)
        b = self.blob
        if s + 0x38 > len(b) or b[s + 0x20:s + 0x24] != b"PPHD":
            return None
        pphd = s + 0x20
        pptn = pphd + struct.unpack_from("<I", b, pphd + 0x14)[0]
        ppva = pphd + struct.unpack_from("<I", b, pphd + 0x18)[0]
        if ppva + 0x20 > len(b) or b[ppva:ppva + 4] != b"PPVA":
            return None
        base, last = struct.unpack_from("<II", b, ppva + 0x10)
        if base > last:
            base = 0
        if last > base + 64:
            last = base + 64
        progs = []
        if pptn + 0x20 <= len(b) and b[pptn:pptn + 4] == b"PPTN":
            np = struct.unpack_from("<I", b, pptn + 0x14)[0]
            np = np + 1 if np < 0xFFFF else 0
            np = min(np, 256)
            pend = ppva if ppva > pptn + 0x20 else len(b)
            for p in range(np):
                e = pptn + 0x20 + 0x60 * p
                if e + 0x18 > pend:
                    break
                rec = struct.unpack_from("<I", b, e)[0]
                vol = struct.unpack_from("<I", b, e + 4)[0]
                lo = struct.unpack_from("<I", b, e + 0x10)[0]
                hi = struct.unpack_from("<I", b, e + 0x14)[0]
                progs.append((rec, vol, lo, hi))
        # 记录表：样本字节在 audio_base + off
        recs = []
        n = last - base + 1
        for j in range(n):
            r = ppva + 0x20 + 16 * j
            if r + 16 > len(b):
                break
            o, rate, size = struct.unpack_from("<III", b, r)
            recs.append((o, rate, size))
        maxend = 0
        for o, rate, size in recs:
            if o == 0xFFFFFFFF or size in (0, 0xFFFFFFFF):
                continue
            if o + size > sz:
                continue
            if o + size > maxend:
                maxend = o + size
        if maxend == 0:
            return None
        clen = sz
        d2 = struct.unpack_from("<I", b, s + 8)[0]
        desc2_off = (d2 >> 16) * 0x20
        desc2_len = (d2 & 0xFFFF) * 0x20
        desc2_ok = (0x20 <= desc2_off < clen and desc2_len >= 0x20
                    and desc2_off + desc2_len <= clen and maxend <= desc2_len)
        audio_base = s + (desc2_off if desc2_ok else (clen - maxend))
        info = {
            "index": i, "start": s, "size": sz, "clen": clen,
            "base": base, "last": last, "progs": progs, "recs": recs,
            "audio_base": audio_base, "desc2_off": desc2_off, "desc2_len": desc2_len,
            "maxend": maxend,
        }
        self._sec[i] = info
        return info

    def record_bytes(self, sec: dict, rec: int) -> bytes:
        """取某记录的 PS-ADPCM 原始字节（rec 为记录号，需在 [base,last] 内）。"""
        j = rec - sec["base"]
        if j < 0 or j >= len(sec["recs"]):
            return b""
        o, rate, size = sec["recs"][j]
        if o == 0xFFFFFFFF or size in (0, 0xFFFFFFFF):
            return b""
        a = sec["audio_base"] + o
        if a + size > len(self.blob):
            return b""
        return self.blob[a:a + size]

    @classmethod
    def decode_psadpcm(cls, raw: bytes) -> list[int]:
        """无头 PS-ADPCM → PCM（与 IndexPSPSNDEditor pspsnd.cpp 的 decode 一致）。"""
        out: list[int] = []
        if len(raw) < 16:
            return out
        hist1 = hist2 = 0
        coef = cls.COEF
        for p in range(0, len(raw) - 15, 16):
            if raw[p + 1] == 0x07:       # 终止帧
                break
            loop_end = raw[p + 1] == 0x03
            head = raw[p]
            sh = head & 0x0F
            filt = (head >> 4) & 0x0F
            if filt > 4:
                filt = 0
            c1, c2 = coef[filt]
            for i in range(p + 2, p + 16):
                byte = raw[i]
                for half in (0, 1):
                    nib = (byte & 0x0F) if half == 0 else ((byte >> 4) & 0x0F)
                    s = nib << 12
                    if s & 0x8000:
                        s -= 0x10000
                    s >>= sh
                    s += (hist1 * c1 + hist2 * c2) >> 6
                    if s > 32767:
                        s = 32767
                    if s < -32768:
                        s = -32768
                    hist2 = hist1
                    hist1 = s
                    out.append(s)
            if loop_end:
                break
        return out

    def cue_samples(self, dat: Dat, cue: int) -> list[dict]:
        """按引擎语义把 cue 解析为若干 (section, record, rate, bytes)。

        引擎 SND_Sub_14696C 会遍历 ALL programs（不只第一个），所以 SE 可能命中多条记录。
        """
        t = DatTables(dat)
        c = t.cue(cue)
        if c is None:
            return []
        sec_id, kind, prgno, note, attr_a, attr_b = c
        if sec_id == 0xFFFF or sec_id == 0:
            return []
        sec = self.section(sec_id - 1)
        if sec is None:
            return []
        recs: list[int] = []
        if kind == 1 or kind == 3:      # 语音：记录号 = note
            recs = [note]
        else:                           # SE：遍历所有 note 命中的 program
            for rec, vol, lo, hi in sec["progs"]:
                if lo <= note <= hi and rec not in recs:
                    recs.append(rec)
        out = []
        for rec in recs:
            raw = self.record_bytes(sec, rec)
            if not raw:
                continue
            _, rate, size = sec["recs"][rec - sec["base"]]
            out.append({"section": sec_id - 1, "record": rec, "rate": rate,
                        "raw": raw, "pcm": self.decode_psadpcm(raw)})
        return out


def wav_bytes(pcm: list[int], rate: int, channels: int = 1) -> bytes:
    """16-bit PCM → WAV 字节。"""
    import io
    import wave
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(struct.pack("<%dh" % len(pcm), *pcm))
    return buf.getvalue()


# ---------------------------------------------------------------- PSPBGM
class Psbgm:
    """PSPBGM.BIN：FSYS 容器（索引 @0x14），条目为 ATRAC3+ RIFF；解码依赖 at3tool.exe。"""

    def __init__(self, path: str):
        self.path = path
        # 勘误：PSPBGM 条目表在 0x14（不是 0x1C），旧值会让每轨错位 +2
        self.fsys = Fsys(path, idx_off=0x14)
        self._wav_cache: dict[int, str] = {}

    def __len__(self):
        return len(self.fsys)

    def at3(self, idx: int) -> bytes:
        return self.fsys.read(idx)

    def decode_to_wav(self, idx: int, at3tool: str, workdir: str | None = None) -> str | None:
        """ATRAC3+ 条目 → 临时 WAV 路径（at3tool -d -repeat 1 in.at3 out.wav）。"""
        if idx in self._wav_cache and os.path.exists(self._wav_cache[idx]):
            return self._wav_cache[idx]
        if not at3tool or not os.path.exists(at3tool):
            return None
        workdir = workdir or os.path.join(tempfile.gettempdir(), "evtstudio_audio")
        os.makedirs(workdir, exist_ok=True)
        at3_path = os.path.join(workdir, "bgm_%02d.at3" % idx)
        wav_path = os.path.join(workdir, "bgm_%02d.wav" % idx)
        with open(at3_path, "wb") as f:
            f.write(self.at3(idx))
        flags = 0
        if os.name == "nt":
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            subprocess.run([at3tool, "-d", "-repeat", "1", at3_path, wav_path],
                           check=False, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, creationflags=flags)
        except Exception:
            return None
        if not os.path.exists(wav_path) or os.path.getsize(wav_path) < 44:
            return None
        self._wav_cache[idx] = wav_path
        return wav_path


# ---------------------------------------------------------------- 汇总
def _at3_candidates() -> tuple[str, ...]:
    """at3tool 的默认查找位置：脚本目录 / 当前目录 的 at3tool.exe、tools\\、bgm_work\\。"""
    here = os.path.dirname(os.path.abspath(__file__))
    cwd = os.getcwd()
    out = []
    for base in (here, cwd):
        for sub in ("", "tools", "bgm_work"):
            out.append(os.path.join(base, sub, "at3tool.exe"))
    return tuple(out)


def find_at3tool(hint: str | None = None) -> str | None:
    """查找 AT3→WAV 解码器：显式 hint → 环境变量 EVTSTUDIO_AT3TOOL →
    脚本/当前目录候选（at3tool.exe、tools\\at3tool.exe、bgm_work\\at3tool.exe）→ PATH。"""
    if hint and os.path.exists(hint):
        return hint
    env = os.environ.get("EVTSTUDIO_AT3TOOL")
    if env and os.path.exists(env):
        return env
    for p in _at3_candidates():
        if os.path.exists(p):
            return p
    for name in ("at3tool.exe", "ffmpeg.exe"):
        for d in os.environ.get("PATH", "").split(os.pathsep):
            p = os.path.join(d, name)
            if os.path.exists(p):
                return p
    return None


class Assets:
    """用户导入的资产集合（可只提供部分；缺失时预览降级为无声/仅时间线）。"""

    def __init__(self, evt_path: str | None = None, dat_path: str | None = None,
                 psnd_path: str | None = None, bgm_path: str | None = None,
                 grp_path: str | None = None, at3tool: str | None = None):
        self.evt_path = evt_path
        self.dat_path = dat_path
        self.psnd_path = psnd_path
        self.bgm_path = bgm_path
        self.grp_path = grp_path
        self.at3tool = at3tool
        self.dat: Dat | None = None
        self.tables: DatTables | None = None
        self.psnd: Psnd | None = None
        self.bgm: Psbgm | None = None
        self.grp: Fsys | None = None
        self.grp_textures = None      # evt_grp.GrpArchive（GRP.BIN 贴图解码）
        self.errors: list[str] = []
        self._cue_cache: dict[int, list[dict]] = {}
        self._bgm_cache: dict[int, str | None] = {}
        self._tex_cache: dict[int, dict | None] = {}

    # -- 加载
    def load(self) -> "Assets":
        self.errors = []
        self.dat = self.tables = self.psnd = self.bgm = self.grp = None
        self.grp_textures = None
        self._tex_cache.clear()
        if self.dat_path and os.path.exists(self.dat_path):
            try:
                self.dat = Dat(self.dat_path)
                self.tables = DatTables(self.dat)
            except Exception as e:
                self.errors.append("DAT: %s" % e)
        elif self.dat_path:
            self.errors.append("DAT 文件不存在: %s" % self.dat_path)
        if self.psnd_path and os.path.exists(self.psnd_path):
            try:
                self.psnd = Psnd(self.psnd_path)
            except Exception as e:
                self.errors.append("PSPSND: %s" % e)
        elif self.psnd_path:
            self.errors.append("PSPSND 文件不存在: %s" % self.psnd_path)
        if self.bgm_path and os.path.exists(self.bgm_path):
            try:
                self.bgm = Psbgm(self.bgm_path)
            except Exception as e:
                self.errors.append("PSPBGM: %s" % e)
        elif self.bgm_path:
            self.errors.append("PSPBGM 文件不存在: %s" % self.bgm_path)
        if self.grp_path and os.path.exists(self.grp_path):
            try:
                self.grp = Fsys(self.grp_path, idx_off=0x1C)
            except Exception as e:
                self.errors.append("GRP: %s" % e)
            try:
                from evt_grp import GrpArchive
                self.grp_textures = GrpArchive(self.grp_path)
            except Exception as e:
                self.errors.append("GRP 贴图: %s" % e)
        elif self.grp_path:
            self.errors.append("GRP 文件不存在: %s" % self.grp_path)
        if not self.at3tool:
            self.at3tool = find_at3tool()
        return self

    # -- EVT 声音表查询（evt_timeline 的 tables 接口）
    def evt_voice_cue(self, idx: int):
        return self.tables.evt_voice_cue(idx) if self.tables else None

    def evt_bgm(self, idx: int):
        return self.tables.evt_bgm(idx) if self.tables else None

    def cue_name(self, cue: int) -> str:
        return self.tables.cue_name(cue) if self.tables else ""

    def bgm_name(self, bgmno: int) -> str:
        return self.tables.bgm_name(bgmno) if self.tables else ""

    # -- 音频
    def cue_audio(self, cue: int) -> list[dict]:
        """cue → 若干样本 {section, record, rate, pcm, duration, name}。"""
        if cue in self._cue_cache:
            return self._cue_cache[cue]
        out: list[dict] = []
        if self.dat is not None and self.psnd is not None:
            try:
                name = self.cue_name(cue)
                for s in self.psnd.cue_samples(self.dat, cue):
                    pcm = s["pcm"]
                    rate = s["rate"] or 1
                    out.append({
                        "section": s["section"], "record": s["record"],
                        "rate": rate, "pcm": pcm,
                        "duration": len(pcm) / float(rate) if rate else 0.0,
                        "name": name, "cue": cue,
                    })
            except Exception as e:
                self.errors.append("cue %d: %s" % (cue, e))
        self._cue_cache[cue] = out
        return out

    def bgm_wav(self, bgmno: int) -> str | None:
        """bgmno → 解码后的 WAV 路径（at3tool）。"""
        if bgmno in self._bgm_cache:
            return self._bgm_cache[bgmno]
        path = None
        if self.bgm is not None and 0 <= bgmno < len(self.bgm):
            try:
                path = self.bgm.decode_to_wav(bgmno, self.at3tool or "")
            except Exception as e:
                self.errors.append("bgm %d: %s" % (bgmno, e))
        self._bgm_cache[bgmno] = path
        return path

    def bgm_track_name(self, bgmno: int) -> str:
        return self.bgm_name(bgmno)

    # -- 2D 贴图（op 0x0c/0x0d → GRP 条目号）
    def grp_texture(self, grp_id: int, out_dir: str) -> dict | None:
        """GRP 条目 → PNG 预览文件路径与尺寸（缓存于 out_dir/tex_<id>_view.png）。

        映射规则（texture_spec.md）：EVT op0x0c/0x0d 的 EVS kind6 记录 id 直接是
        GRP.BIN 条目号；条目解压为 SHTXPS → RGBA → 合成到棋盘底 → PNG。
        棋盘底用于让透明/低 alpha 的特效贴图在预览里可见（Tk 直接显示 RGBA 的
        透明处理不可靠）。非 SHTXPS（如 754 是 PSC6 模型）或失败返回 None。
        """
        grp_id = int(grp_id)
        if grp_id in self._tex_cache:
            return self._tex_cache[grp_id]
        info = None
        if self.grp_textures is not None and 0 <= grp_id < len(self.grp_textures):
            try:
                from evt_grp import save_png
                t = self.grp_textures.texinfo(grp_id)
                w, h, rgba = t.to_rgba()
                os.makedirs(out_dir, exist_ok=True)
                # 棋盘底（8px 格）合成预览，使透明/低 alpha 像素可见
                out = bytearray(w * h * 4)
                for k in range(w * h):
                    a = rgba[4 * k + 3]
                    bg = 96 if (((k % w) // 8 + (k // w) // 8) & 1) else 72
                    if a == 255:
                        out[4 * k] = rgba[4 * k]
                        out[4 * k + 1] = rgba[4 * k + 1]
                        out[4 * k + 2] = rgba[4 * k + 2]
                    else:
                        f = a / 255.0
                        out[4 * k] = int(rgba[4 * k] * f + bg * (1.0 - f))
                        out[4 * k + 1] = int(rgba[4 * k + 1] * f + bg * (1.0 - f))
                        out[4 * k + 2] = int(rgba[4 * k + 2] * f + bg * (1.0 - f))
                    out[4 * k + 3] = 255
                p = os.path.join(out_dir, "tex_%04d_view.png" % grp_id)
                save_png(p, w, h, bytes(out))
                info = {"grp": grp_id, "path": p, "w": w, "h": h, "fmt": t.fmt}
            except Exception as e:
                self.errors.append("贴图 %d: %s" % (grp_id, e))
                info = None
        self._tex_cache[grp_id] = info
        return info

    def probe(self) -> dict:
        return {
            "dat": bool(self.dat), "psnd": bool(self.psnd), "bgm": bool(self.bgm),
            "grp": bool(self.grp),
            "grp_entries": len(self.grp_textures) if self.grp_textures is not None else 0,
            "at3tool": bool(self.at3tool and os.path.exists(self.at3tool)),
            "cues": len(self.tables.cues) if self.tables else 0,
            "evt_cue_tbl": len(self.tables.evt_cue_tbl) if self.tables else 0,
            "evt_bgm_tbl": list(self.tables.evt_bgm_tbl) if self.tables else [],
            "psnd_sections": self.psnd.count if self.psnd else 0,
            "bgm_tracks": len(self.bgm) if self.bgm else 0,
            "errors": list(self.errors),
        }


def autodetect(evt_path: str | None = None) -> dict:
    """根据 EVT.BIN 所在目录 / 环境变量 / 程序目录猜测各资产的默认位置（仅路径提示，不读取内容）。

    查找目录（按顺序）：
      1. EVT.BIN 所在目录、其上级目录；
      2. 环境变量 ``EVTSTUDIO_ASSETS`` 指定的目录；
      3. 脚本目录、当前工作目录，以及它们下面的 ``assets\\``、``game\\``。

    每个资产在目录里按常见文件名找：
      DAT: DAT.BIN
      PSPSND: PSPSND.BIN / PSPSND_mod.BIN / PSPSND_mod_fixed.BIN
      PSPBGM: PSPBGM.BIN
      GRP: GRP.BIN
    也可在「资产设置…」里手动指定，或用 ``EVTSTUDIO_AT3TOOL`` / ``EVTSTUDIO_GRP`` 等环境变量覆盖。
    """
    hints = {"evt": evt_path or "", "dat": "", "psnd": "", "bgm": "", "grp": "", "at3tool": ""}
    roots: list[str] = []
    if evt_path:
        d = os.path.dirname(os.path.abspath(evt_path))
        roots.append(d)
        roots.append(os.path.dirname(d))
    env_assets = os.environ.get("EVTSTUDIO_ASSETS")
    if env_assets:
        roots.append(env_assets)
    here = os.path.dirname(os.path.abspath(__file__))
    for base in (here, os.getcwd()):
        roots.append(base)
        roots.append(os.path.join(base, "assets"))
        roots.append(os.path.join(base, "game"))
    seen = set()
    uniq = []
    for r in roots:
        k = os.path.normcase(os.path.abspath(r))
        if k not in seen:
            seen.add(k)
            uniq.append(r)

    def first(*names: str) -> str:
        for name in names:
            for r in uniq:
                p = os.path.join(r, name)
                if os.path.isfile(p):
                    return p
        return ""

    hints["dat"] = first("DAT.BIN", "DAT.bin")
    hints["psnd"] = first("PSPSND.BIN", "PSPSND_mod.BIN", "PSPSND_mod_fixed.BIN",
                          "PSPSND.bin")
    hints["bgm"] = first("PSPBGM.BIN", "PSPBGM.bin")
    hints["grp"] = first("GRP.BIN", "GRP.bin")
    hints["at3tool"] = find_at3tool() or ""
    return hints
