# -*- coding: utf-8 -*-
"""BGM playback path smoke test: Assets.bgm_wav + op0x13 describe + loop bug repro.

Read-only on the tool modules (no GUI, no writing into tool dirs; at3tool
decodes into the tool's normal %TEMP%/evtstudio_audio cache).
"""
from __future__ import annotations

import os
import struct
import sys
import threading
import time
import wave
from array import array

STUDIO = r"D:\DSHWorkplace\EVTStudio"
sys.path.insert(0, STUDIO)

import evt_assets  # noqa: E402
import evt_audio  # noqa: E402
import evt_timeline as TL  # noqa: E402
from evt_format import EvtContainer  # noqa: E402

USRDIR = r"E:\PPSSPP\魔法禁书目录系列\魔法禁书目录[苏帕尔莎汉化组]\UJS00329\UJS00329\PSP_GAME\USRDIR"
EVT = os.path.join(USRDIR, "EVT.BIN")
DAT = os.path.join(USRDIR, "DAT.BIN")
PSND = r"E:\PPSSPP\魔法禁书目录系列\魔禁PSP解包\PSPSND\PSPSND_mod_fixed.BIN"
BGM = r"E:\PPSSPP\魔法禁书目录系列\魔禁PSP解包\PSPBGM\PSPBGM.BIN"
AT3 = r"D:\DSHWorkplace\bgm_work\at3tool.exe"

print("=== Assets probe ===")
a = evt_assets.Assets(EVT, DAT, PSND, BGM, None, AT3)
print("at3tool:", a.at3tool, "exists:", os.path.isfile(a.at3tool or ""))
print("load() ...")
t0 = time.perf_counter()
a = a.load()
print("load ->", type(a).__name__, "%.2fs" % (time.perf_counter() - t0))
print("dat:", a.dat is not None, "| psnd:", a.psnd is not None,
      "| bgm:", a.bgm is not None, "| grp:", a.grp is not None)
print("evt_bgm_tbl:", list(a.tables.evt_bgm_tbl))
print("probe ->", a.probe())

c = EvtContainer(EVT)
tables = a.tables
print("tables attr:", type(tables).__name__)

print("\n=== extract_events for eid 10 and eid 11 (TOMA FIN) ===")
for eid in (10, 11):
    prog = c.program(eid)
    evs = TL.extract_events(prog, tables)
    kinds = {"bgm": 0, "cue": 0, None: 0}
    for e in evs:
        k = (e.audio or {}).get("kind") if e.audio else None
        kinds[k] = kinds.get(k, 0) + 1
    print("eid %d: events=%d audio_kinds=%s" % (eid, len(evs), kinds))
    # active at t=2.0s (tick units): what would _set_time/_sync_audio see?
    ticks = int(2.0 * TL.UNITS_PER_SEC)
    act = TL.events_active(evs, ticks)
    aud = [e for e in act if e.audio and e.audio.get("kind") in ("cue", "bgm")]
    print("  active@2.0s: %d events; audio=%s" % (
        len(act), [(e.tt, e.audio.get("kind"), e.audio.get("name"), e.audio.get("cue")) for e in aud]))

print("\n=== Synthetic op0x13 _describe_event (key layout: t0 u32,t1 u32,idx s16, +0xA,+0xB,+0xC,+0xD) ===")


class FakeKey:
    def __init__(self, data):
        self.data = data
        self.t0 = 0
        self.t1 = 320


class FakeNode:
    def __init__(self, op):
        self.op = op
        self.script = -1
        self.keys = []


for idx, thr, extra in [(0, 0, 0), (1, 0, 0), (2, 0, 0), (3, 0, 0), (4, 0, 0), (-1, 0, 0),
                        (1, 3, 2)]:
    d = struct.pack("<IIhhhh", 0, 320, idx, 0, thr, extra)  # 16 bytes like real op0x14 keys
    key = FakeKey(d)
    node = FakeNode(0x13)
    node.keys = [key]
    ev = TL.EvtEvent(7, 0x13, 0, 320, 0, node, key)
    TL._describe_event(ev, tables, None)
    print("  idx=%2d thr=%d extra=%d -> audio=%r text=%r" % (idx, thr, extra, ev.audio, ev.text))

print("\n=== assets.bgm_wav(bgmno) for table0 targets (and a few unused) ===")
for bgmno in (11, 13, 12, 0, 1):
    t0 = time.perf_counter()
    try:
        wav = a.bgm_wav(bgmno)
    except Exception as e:
        wav = None
        print("  bgmno %2d EXC %r" % (bgmno, e))
    dt = time.perf_counter() - t0
    name = a.bgm_name(bgmno)
    if not wav:
        print("  bgmno %2d %-18s -> None (decode failed) %.2fs" % (bgmno, name, dt))
        continue
    exists = os.path.isfile(wav)
    size = os.path.getsize(wav) if exists else -1
    dur = ch = rate = bits = 0
    if exists:
        try:
            with wave.open(wav, "rb") as w:
                ch, rate, bits = w.getnchannels(), w.getframerate(), w.getsampwidth()
                dur = w.getnframes() / float(rate)
        except Exception as e:
            print("  wave read error:", repr(e))
    # cache hit timing
    t1 = time.perf_counter()
    wav2 = a.bgm_wav(bgmno)
    dt2 = time.perf_counter() - t1
    print("  bgmno %2d %-18s -> %s | %d B | %d ch %d Hz %d bit | %.3f s | decode %.2fs, cached %.3fs | %s" % (
        bgmno, name, ("OK" if exists else "MISSING"), size, ch, rate, bits, dur, dt, dt2, wav))

print("\n=== AudioPlayer backend ===")
p = evt_audio.AudioPlayer()
print("available=%s backend=%r last_error=%r" % (p.available, p.backend, p.last_error))
if p.available:
    try:
        r = p.play("test", wav, loop=False)
        print("  play(long wav, loop=False) ->", r, "| slots:", p.playing_slots())
        p.stop_all()
    except Exception as e:
        print("  play EXC", repr(e))
    p.close()

print("\n=== Loop-restart bug repro on _MixPlayer._fill (device-free) ===")
m = evt_audio._MixPlayer.__new__(evt_audio._MixPlayer)
m._lock = threading.Lock()
m._voices = []
m._clips = {}
TOTAL = 20000          # frames
START_FRAME = 4410     # = 100 ms @ 44.1 kHz (from_ms=100), sample index 8820
data = array("h", ((i // 2) % 30000 for i in range(TOTAL * 2)))  # frame value = frame index
v = evt_audio._Voice("bgm:test", data, START_FRAME * 2, START_FRAME * 2, True, 100)
m._voices = [v]
v.pos = len(data) - 100 * 2      # 100 frames before end, so next _fill wraps
out = m._fill()
n = evt_audio.BUF_FRAMES
vals = struct.unpack("<%dh" % (n * 2), out[:n * 4])
frames = [vals[2 * i] for i in range(n)]
print("  BUF_FRAMES=%d; voice.start_pos=%d (%.0f frames = %d ms); wrapped pos after fill=%d" % (
    n, v.start_pos, v.start_pos / 2.0, v.start_pos / 2.0 / 44.1, v.pos))
print("  mixed frame[0]=%d (expect 19900 = tail) | frame[100]=%d | frame[101]=%d" % (
    frames[0], frames[100], frames[101]))
print("  -> correct loop-to-0 would give frame[100]=0, frame[101]=1; observed frame[100]=%d, frame[101]=%d (loop start = from_ms offset)" % (
    frames[100], frames[101]))
print("  after-wrap pos frames = %.0f (correct-to-0 would be %d)" % (
    v.pos / 2.0, n - 100))

print("\n=== _Voice signature check for AudioPlayer.play(loop=True, from_ms>0) ===")
print("  AudioPlayer.play line 378-384: start=from_ms*OUT_RATE/1000; start %= frames; _Voice(slot,data,start*2,start*2,loop,vol)")
print("  => loop restart offset == start_pos == from_ms offset (not 0).")
print("done")
