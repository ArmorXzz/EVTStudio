"""EVTStudio — 低延迟软件混音播放器（winmm waveOut + 后台混音线程，纯标准库 ctypes）。

旧实现用 MCI 给每一路声音各自 open/stop/close 一个 waveaudio 设备，且所有
`mciSendStringW` 调用都是同步阻塞的，落在 Tk 主线程上（加上调用方同步解码
VAG / 起 at3tool 子进程），时间线播放因此明显卡顿。

本模块改为：
  * 只打开 **一个** waveOut 输出设备（44100 Hz / 立体声 / 16-bit PCM）；
  * 后台线程循环填充 4 个 20 ms 缓冲并 `waveOutWrite`，多路声音在内存里混合；
  * `play()` / `stop()` 只改混音列表（微秒级，不阻塞调用方）；
  * WAV 解码 + 重采样到 44.1k 在 `preload()` 中完成，调用方可放到后台线程；
  * 每路支持音量 / 起始偏移(ms) / 循环（BGM）；
  * 非 Windows、无输出设备或 waveOut 打开失败时自动回退旧 MCI 实现；
    两者都不可用时 `available=False`，调用方安静降级（只是没有声音）。

用法（接口与旧版兼容）：
    p = AudioPlayer()
    p.preload(r"C:\\...\\cue_1129.wav")     # 可放后台线程；也可省略，play 时会惰性解码
    p.play("a:41:0:0", r"C:\\...\\cue_1129.wav", volume=100, from_ms=0)
    p.poll()                                 # 每帧可调（混音模式下为空操作；MCI 回退时做循环重播）
    p.stop("a:41:0:0"); p.stop_all(); p.close()
"""
from __future__ import annotations

import ctypes
import os
import struct
import sys
import threading
import time
import wave
from array import array

# ---- 输出格式（固定 44.1 kHz 立体声 16-bit） --------------------------------
OUT_RATE = 44100
OUT_CH = 2
FRAME_BYTES = OUT_CH * 2
BUF_FRAMES = 882            # 20 ms @ 44.1 kHz
BUF_COUNT = 4               # 80 ms 总缓冲：停顿/寻址时残留声音很短
_SILENCE = bytes(BUF_FRAMES * FRAME_BYTES)

WAVE_MAPPER = -1
WAVE_FORMAT_PCM = 1
CALLBACK_NULL = 0
WHDR_DONE = 0x00000001


# ============================================================================
# WIN32 结构体
# ============================================================================
if os.name == "nt":
    from ctypes import wintypes

    class WAVEFORMATEX(ctypes.Structure):
        _fields_ = [
            ("wFormatTag", wintypes.WORD),
            ("nChannels", wintypes.WORD),
            ("nSamplesPerSec", wintypes.DWORD),
            ("nAvgBytesPerSec", wintypes.DWORD),
            ("nBlockAlign", wintypes.WORD),
            ("wBitsPerSample", wintypes.WORD),
            ("cbSize", wintypes.WORD),
        ]

    class WAVEHDR(ctypes.Structure):
        _fields_ = [
            ("lpData", ctypes.c_void_p),
            ("dwBufferLength", wintypes.DWORD),
            ("dwBytesRecorded", wintypes.DWORD),
            ("dwUser", ctypes.c_size_t),
            ("dwFlags", wintypes.DWORD),
            ("dwLoops", wintypes.DWORD),
            ("lpNext", ctypes.c_void_p),
            ("reserved", ctypes.c_size_t),
        ]
else:  # pragma: no cover - 仅 Windows 有 waveOut
    WAVEFORMATEX = WAVEHDR = None


# ============================================================================
# WAV 解码 / 重采样（到 44.1k 立体声交错 int16）
# ============================================================================
def _decode_wav(path: str) -> array:
    """读取 16-bit PCM WAV，返回 44.1 kHz 立体声交错 `array('h')`。"""
    with wave.open(path, "rb") as w:
        nch = w.getnchannels()
        sw = w.getsampwidth()
        fr = w.getframerate()
        nfr = w.getnframes()
        raw = w.readframes(nfr)
    if sw != 2:
        raise ValueError("仅支持 16-bit PCM WAV（当前 %d bit）" % (sw * 8))
    src = array("h")
    src.frombytes(raw)
    if sys.byteorder != "little":
        src.byteswap()
    if nch == 1:
        ch0 = src
        ch1 = src
    elif nch == 2:
        ch0 = src[0::2]
        ch1 = src[1::2]
    else:
        ch0 = src[0::nch]
        ch1 = src[1::nch]
    n = len(ch0)
    if n == 0:
        return array("h")
    if fr == OUT_RATE:
        if nch == 2:
            return src
        out = array("h", bytes(4 * n))
        out[0::2] = ch0
        out[1::2] = ch1
        return out
    # 线性插值重采样
    step = fr / float(OUT_RATE)
    out_n = int(n / step) + 1
    out = array("h", bytes(4 * out_n))
    last = n - 1
    for i in range(out_n):
        x = i * step
        j = int(x)
        if j >= last:
            a0 = ch0[last]
            a1 = ch1[last]
        else:
            f = x - j
            b0 = ch0[j]
            c0 = ch0[j + 1]
            b1 = ch1[j]
            c1 = ch1[j + 1]
            a0 = int(b0 + (c0 - b0) * f)
            a1 = int(b1 + (c1 - b1) * f)
        k = 2 * i
        out[k] = a0
        out[k + 1] = a1
    return out


def _balance(gain: float, pan: int):
    """线性增益(0..2) + 声像(0=全左 64=中 127=全右) → 左右通道增益(0..256, 256=1.0)。"""
    g = max(0.0, min(2.0, float(gain)))
    pan = 0 if pan < 0 else (127 if pan > 127 else int(pan))
    gl = gr = 1.0
    if pan < 64:
        gr = pan / 64.0
    elif pan > 64:
        gl = (127 - pan) / 63.0
    return int(round(g * gl * 256.0)), int(round(g * gr * 256.0))


class _Voice:
    __slots__ = ("slot", "data", "pos", "start_pos", "loop", "gl", "gr")

    def __init__(self, slot, data, pos, start_pos, loop, gl=256, gr=256):
        self.slot = slot
        self.data = data
        self.pos = pos
        self.start_pos = start_pos
        self.loop = loop
        self.gl = gl
        self.gr = gr


# ============================================================================
# waveOut 软件混音后端
# ============================================================================
class _MixPlayer:
    name = "waveOut mixer"

    def __init__(self):
        self.available = False
        self.last_error = ""
        self._lock = threading.RLock()
        self._clips: dict[str, array] = {}
        self._voices: list[_Voice] = []
        self._winmm = None
        self._hwo = None
        self._bufs: list = []
        self._hdrs: list = []
        self._stop = False
        self._thread: threading.Thread | None = None
        if os.name != "nt":
            self.last_error = "非 Windows，waveOut 不可用"
            return
        try:
            winmm = ctypes.WinDLL("winmm")
            winmm.waveOutOpen.argtypes = [
                ctypes.POINTER(ctypes.c_void_p), ctypes.c_uint,
                ctypes.POINTER(WAVEFORMATEX), ctypes.c_size_t,
                ctypes.c_size_t, ctypes.c_uint]
            winmm.waveOutOpen.restype = ctypes.c_uint
            winmm.waveOutPrepareHeader.argtypes = [
                ctypes.c_void_p, ctypes.POINTER(WAVEHDR), ctypes.c_uint]
            winmm.waveOutPrepareHeader.restype = ctypes.c_uint
            winmm.waveOutWrite.argtypes = [
                ctypes.c_void_p, ctypes.POINTER(WAVEHDR), ctypes.c_uint]
            winmm.waveOutWrite.restype = ctypes.c_uint
            winmm.waveOutUnprepareHeader.argtypes = [
                ctypes.c_void_p, ctypes.POINTER(WAVEHDR), ctypes.c_uint]
            winmm.waveOutUnprepareHeader.restype = ctypes.c_uint
            winmm.waveOutReset.argtypes = [ctypes.c_void_p]
            winmm.waveOutReset.restype = ctypes.c_uint
            winmm.waveOutClose.argtypes = [ctypes.c_void_p]
            winmm.waveOutClose.restype = ctypes.c_uint
            self._winmm = winmm
        except Exception as e:  # pragma: no cover
            self.last_error = "winmm: %s" % e
            return
        if not self._open():
            return
        self.available = True
        self._thread = threading.Thread(target=self._loop, name="evt-audio-mix",
                                        daemon=True)
        self._thread.start()

    # ------------------------------------------------------------------ 设备
    def _open(self) -> bool:
        winmm = self._winmm
        fmt = WAVEFORMATEX()
        fmt.wFormatTag = WAVE_FORMAT_PCM
        fmt.nChannels = OUT_CH
        fmt.nSamplesPerSec = OUT_RATE
        fmt.wBitsPerSample = 16
        fmt.nBlockAlign = FRAME_BYTES
        fmt.nAvgBytesPerSec = OUT_RATE * FRAME_BYTES
        fmt.cbSize = 0
        hwo = ctypes.c_void_p()
        try:
            rc = winmm.waveOutOpen(ctypes.byref(hwo), WAVE_MAPPER,
                                   ctypes.byref(fmt), 0, 0, CALLBACK_NULL)
        except Exception as e:  # pragma: no cover
            self.last_error = "waveOutOpen: %s" % e
            return False
        if rc != 0:
            self.last_error = "waveOutOpen rc=%d" % rc
            return False
        self._hwo = hwo
        size = BUF_FRAMES * FRAME_BYTES
        for _ in range(BUF_COUNT):
            buf = ctypes.create_string_buffer(size)
            hdr = WAVEHDR()
            hdr.lpData = ctypes.cast(buf, ctypes.c_void_p)
            hdr.dwBufferLength = size
            hdr.dwBytesRecorded = 0
            hdr.dwUser = 0
            hdr.dwFlags = 0
            hdr.dwLoops = 0
            rc = winmm.waveOutPrepareHeader(self._hwo, ctypes.byref(hdr),
                                            ctypes.sizeof(WAVEHDR))
            if rc != 0:
                self.last_error = "waveOutPrepareHeader rc=%d" % rc
                self._close_device()
                return False
            self._bufs.append(buf)
            self._hdrs.append(hdr)
            # 先写入静音，随后循环只会在 DONE 的缓冲上重填
            winmm.waveOutWrite(self._hwo, ctypes.byref(hdr),
                               ctypes.sizeof(WAVEHDR))
        return True

    def _close_device(self):
        winmm = self._winmm
        if winmm is None:
            return
        try:
            if self._hwo is not None:
                winmm.waveOutReset(self._hwo)
                for hdr in self._hdrs:
                    try:
                        winmm.waveOutUnprepareHeader(self._hwo, ctypes.byref(hdr),
                                                     ctypes.sizeof(WAVEHDR))
                    except Exception:
                        pass
                winmm.waveOutClose(self._hwo)
        except Exception:
            pass
        self._hwo = None
        self._bufs = []
        self._hdrs = []

    # ------------------------------------------------------------------ 混音
    def _fill(self) -> bytes:
        """按 20 ms 取一段混音结果（bytes，立体声 16-bit 交错）。"""
        n = BUF_FRAMES
        with self._lock:
            voices = self._voices
            if not voices:
                return _SILENCE
            mix = [0] * (n * 2)
            dead = []
            for v in voices:
                d = v.data
                total = len(d)
                pos = v.pos
                start = v.start_pos
                gl = v.gl
                gr = v.gr
                produced = 0
                while produced < n:
                    avail = (total - pos) >> 1
                    if avail <= 0:
                        if not v.loop:
                            break
                        pos = start
                        avail = (total - pos) >> 1
                        if avail <= 0:
                            break
                    left = n - produced
                    take = avail if avail < left else left
                    mi = produced * 2
                    if gl == 256 and gr == 256:
                        for k in range(take * 2):
                            mix[mi + k] += d[pos + k]
                    elif gl > 0 or gr > 0:
                        for k in range(0, take * 2, 2):
                            mix[mi + k] += (d[pos + k] * gl) >> 8
                            mix[mi + k + 1] += (d[pos + k + 1] * gr) >> 8
                    produced += take
                    pos += take * 2
                v.pos = pos
                if not v.loop and pos >= total:
                    dead.append(v)
            if dead:
                self._voices = [v for v in voices if v.pos < len(v.data) or v.loop]
        vals = [(-32768 if x < -32768 else (32767 if x > 32767 else x))
                for x in mix]
        return struct.pack("<%dh" % (n * 2), *vals)

    def _loop(self):  # pragma: no cover - 线程
        winmm = self._winmm
        hdrs = self._hdrs
        n = len(hdrs)
        i = 0
        while not self._stop:
            hdr = hdrs[i]
            guard = time.perf_counter() + 0.25
            while not (hdr.dwFlags & WHDR_DONE) and not self._stop:
                if time.perf_counter() > guard:
                    break
                time.sleep(0.001)
            if self._stop:
                break
            data = self._fill()
            ctypes.memmove(self._bufs[i], data, len(data))
            hdr.dwFlags &= ~WHDR_DONE
            rc = winmm.waveOutWrite(self._hwo, ctypes.byref(hdr),
                                    ctypes.sizeof(WAVEHDR))
            if rc != 0:
                self.last_error = "waveOutWrite rc=%d" % rc
                break
            i = (i + 1) % n

    # ------------------------------------------------------------------ 接口
    def preload(self, path: str) -> bool:
        if not path or not os.path.isfile(path):
            return False
        with self._lock:
            if path in self._clips:
                return True
        try:
            data = _decode_wav(path)
        except Exception as e:
            self.last_error = "decode %s: %s" % (os.path.basename(path), e)
            return False
        if len(data) < 2:
            return False
        with self._lock:
            self._clips[path] = data
        return True

    def is_loaded(self, path: str) -> bool:
        with self._lock:
            return path in self._clips

    def play(self, slot: str, path: str, volume: int = 100,
             from_ms: int = 0, loop: bool = False,
             gain: float | None = None, pan: int = 64) -> bool:
        if not self.available or not path:
            return False
        with self._lock:
            data = self._clips.get(path)
        if data is None:
            if not self.preload(path):
                return False
            with self._lock:
                data = self._clips.get(path)
        if not data:
            return False
        frames = len(data) >> 1
        if frames <= 0:
            return False
        start = int(max(0.0, float(from_ms)) * OUT_RATE / 1000.0)
        if loop:
            start %= frames
        elif start >= frames:
            return False
        g = (float(volume) / 100.0) if gain is None else float(gain)
        gl, gr = _balance(g, pan)
        # 循环回绕点必须是 0（仅首次起播用 from_ms 偏移），否则每圈都会跳过开头
        v = _Voice(slot, data, start * 2, 0 if loop else start * 2, bool(loop), gl, gr)
        with self._lock:
            self._voices = [x for x in self._voices if x.slot != slot]
            self._voices.append(v)
        return True

    def stop(self, slot: str) -> None:
        with self._lock:
            self._voices = [x for x in self._voices if x.slot != slot]

    def stop_all(self) -> None:
        with self._lock:
            self._voices = []

    def poll(self) -> None:
        # 混音线程自己处理循环，无需轮询
        return None

    def playing_slots(self) -> list[str]:
        with self._lock:
            return [v.slot for v in self._voices]

    def is_playing(self, slot: str) -> bool:
        with self._lock:
            return any(v.slot == slot for v in self._voices)

    def close(self) -> None:
        self.stop_all()
        self._stop = True
        th = self._thread
        if th is not None:
            th.join(timeout=0.5)
        self._close_device()
        self.available = False


# ============================================================================
# MCI 回退后端（旧实现；waveOut 不可用时使用）
# ============================================================================
_BUF = 512


class _MciPlayer:
    name = "MCI"

    def __init__(self):
        self._lock = threading.RLock()
        self._aliases: dict[str, str] = {}
        self._loop_restart: dict[str, tuple] = {}
        self._seq = 0
        self._buf = ctypes.create_unicode_buffer(_BUF)
        self._mci = None
        self.available = False
        self.last_error = ""
        try:
            if os.name == "nt":
                self._mci = ctypes.windll.winmm.mciSendStringW
                self.available = True
        except Exception as e:
            self.last_error = "mci: %s" % e
            self._mci = None
            self.available = False

    def _cmd(self, cmd: str) -> int:
        if self._mci is None:
            return -1
        try:
            return int(self._mci(cmd, self._buf, _BUF, None))
        except Exception:
            return -1

    def _out(self, cmd: str) -> str:
        if self._mci is None:
            return ""
        try:
            rc = int(self._mci(cmd, self._buf, _BUF, None))
            return self._buf.value if rc == 0 else ""
        except Exception:
            return ""

    def preload(self, path: str) -> bool:
        return False

    def is_loaded(self, path: str) -> bool:
        return False

    def play(self, slot: str, path: str, volume: int = 100,
             from_ms: int = 0, loop: bool = False,
             gain: float | None = None, pan: int = 64) -> bool:
        if not self.available or not path or not os.path.exists(path):
            return False
        with self._lock:
            self.stop(slot)
            self._seq += 1
            alias = "evt%d" % self._seq
            rc = self._cmd('open "%s" type waveaudio alias %s' % (path, alias))
            if rc != 0:
                self.last_error = "open rc=%d %s" % (rc, self._buf.value)
                return False
            g = (float(volume) / 100.0) if gain is None else float(gain)
            vol = max(0, min(200, int(round(g * 100.0))))
            if vol != 100:
                self._cmd("setaudio %s volume to %d" % (alias, min(1000, vol * 10)))
            base = "play %s" % alias
            # 循环时不带 from：MCI repeat 每圈都会跳过开头
            if from_ms and from_ms > 0 and not loop:
                base += " from %d" % int(from_ms)
            looped = False
            if loop:
                if self._cmd(base + " repeat") == 0:
                    looped = True
            if not looped:
                rc = self._cmd(base)
                if rc != 0:
                    self.last_error = "play rc=%d %s" % (rc, self._buf.value)
                    self._cmd("close %s" % alias)
                    return False
                if loop:
                    self._loop_restart[slot] = (alias, path, int(volume), 0)
            self._aliases[slot] = alias
            return True

    def stop(self, slot: str) -> None:
        with self._lock:
            self._loop_restart.pop(slot, None)
            alias = self._aliases.pop(slot, None)
            if alias:
                self._cmd("stop %s" % alias)
                self._cmd("close %s" % alias)

    def stop_all(self) -> None:
        with self._lock:
            self._loop_restart.clear()
            for alias in list(self._aliases.values()):
                self._cmd("stop %s" % alias)
                self._cmd("close %s" % alias)
            self._aliases.clear()

    def poll(self) -> None:
        if not self._loop_restart:
            return
        with self._lock:
            for slot, (alias, path, volume, from_ms) in list(self._loop_restart.items()):
                pos = self._out("status %s position" % alias)
                length = self._out("status %s length" % alias)
                try:
                    pos_i, len_i = int(pos), int(length)
                except Exception:
                    continue
                if len_i > 0 and pos_i >= len_i - 80:
                    self._cmd("stop %s" % alias)
                    self._cmd("close %s" % alias)
                    rc = self._cmd('open "%s" type waveaudio alias %s' % (path, alias))
                    if rc == 0:
                        if volume != 100:
                            self._cmd("setaudio %s volume to %d" % (
                                alias, min(1000, volume * 10)))
                        if from_ms and from_ms > 0:
                            self._cmd("play %s from %d" % (alias, from_ms))
                        else:
                            self._cmd("play %s" % alias)

    def playing_slots(self) -> list[str]:
        with self._lock:
            return list(self._aliases.keys())

    def is_playing(self, slot: str) -> bool:
        with self._lock:
            return slot in self._aliases

    def close(self) -> None:
        self.stop_all()
        self._mci = None
        self.available = False


# ============================================================================
# 对外统一入口
# ============================================================================
class AudioPlayer:
    """低延迟混音播放器（优先 waveOut 混音；失败回退 MCI）。

    接口：available, backend, last_error, preload(path), is_loaded(path),
          play(slot, path, volume=100, from_ms=0, loop=False), stop(slot),
          stop_all(), poll(), playing_slots(), is_playing(slot), close()
    """

    def __init__(self):
        self.last_error = ""
        self.backend = "none"
        self._impl = None
        try:
            m = _MixPlayer()
            if m.available:
                self._impl = m
            elif m.last_error:
                self.last_error = m.last_error
        except Exception as e:  # pragma: no cover
            self.last_error = "mixer: %s" % e
        if self._impl is None:
            try:
                mc = _MciPlayer()
                if mc.available:
                    self._impl = mc
                elif mc.last_error:
                    self.last_error = (self.last_error + "; " + mc.last_error).strip("; ")
            except Exception as e:  # pragma: no cover
                self.last_error = (self.last_error + "; mci: %s" % e).strip("; ")
        self.available = self._impl is not None
        if self._impl is not None:
            self.backend = self._impl.name

    # ---- 委托 ----------------------------------------------------------
    def preload(self, path: str) -> bool:
        if self._impl is None:
            return False
        return self._impl.preload(path)

    def is_loaded(self, path: str) -> bool:
        if self._impl is None:
            return False
        return self._impl.is_loaded(path)

    def play(self, slot: str, path: str, volume: int = 100,
             from_ms: int = 0, loop: bool = False,
             gain: float | None = None, pan: int = 64) -> bool:
        if self._impl is None:
            return False
        return self._impl.play(slot, path, volume=volume, from_ms=from_ms,
                               loop=loop, gain=gain, pan=pan)

    def stop(self, slot: str) -> None:
        if self._impl is not None:
            self._impl.stop(slot)

    def stop_all(self) -> None:
        if self._impl is not None:
            self._impl.stop_all()

    def poll(self) -> None:
        if self._impl is not None:
            self._impl.poll()

    def playing_slots(self) -> list[str]:
        if self._impl is None:
            return []
        return self._impl.playing_slots()

    def is_playing(self, slot: str) -> bool:
        if self._impl is None:
            return False
        return self._impl.is_playing(slot)

    def close(self) -> None:
        if self._impl is not None:
            try:
                self._impl.close()
            finally:
                self._impl = None
                self.available = False


if __name__ == "__main__":
    p = AudioPlayer()
    print("available:", p.available, "| backend:", p.backend,
          "| err:", p.last_error)
    if len(sys.argv) > 1:
        wav = sys.argv[1]
        t0 = time.perf_counter()
        ok = p.preload(wav)
        t1 = time.perf_counter()
        print("preload:", ok, "%.1f ms" % ((t1 - t0) * 1000))
        ok = p.play("test", wav, loop=("--loop" in sys.argv))
        print("play:", ok, "| slots:", p.playing_slots())
        for i in range(20):
            time.sleep(0.05)
            if i % 5 == 0:
                print("  t=%.2fs slots=%r" % ((i + 1) * 0.05, p.playing_slots()))
        p.close()
