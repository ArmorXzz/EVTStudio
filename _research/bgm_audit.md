# BGM 审计报告 — EVT 是否引用 BGM / 预览器 BGM 播放链路

- 审计对象：`EVT.BIN`（全 63 条目，含 @0x800 的 extra program）、`2File44` BGM 槽位表、EVTStudio 的 BGM 链路（`evt_assets.py` / `evt_audio.py` / `evt_timeline.py` / `evt_studio.py`）。
- 数据路径：USRDIR = `E:\PPSSPP\魔法禁书目录系列\魔法禁书目录[苏帕尔莎汉化组]\UJS00329\UJS00329\PSP_GAME\USRDIR`（EVT.BIN / DAT.BIN / PSPBGM.BIN）；PSPSND 用 `PSPSND_mod_fixed.BIN`；at3tool = `D:\DSHWorkplace\bgm_work\at3tool.exe`。
- 脚本（可复跑，只读工具代码 + 只写 `_research/`）：
  - `_research/_bgm_scan.py` → 全量扫描，输出 `_research/_bgm_scan.json`
  - `_research/_bgm_smoke.py` → `Assets`/`bgm_wav`/合成 op0x13/循环 bug 复现
  - `_research/_bgm_tracks.py` → PSPBGM 轨道表 0x14 vs 0x1C 对照
- 快照时间：2026-12-16 01:05–01:09。工具文件 mtime：`evt_assets.py` 00:20:50、`evt_audio.py` 00:40:07、`evt_timeline.py` 00:17:41、`evt_studio.py` 01:05:50（lead 正在并发编辑 `evt_studio.py`，下文 `evt_studio.py` 行号以该快照为准）。**未修改任何工具文件**；只新增本报告与 `_bgm_*` 脚本/JSON。

---

## (a) 结论（TL;DR）

1. **EVT.BIN 完全不引用 BGM：63 个条目（以及 @0x800 extra program）中 op 0x13（外部命令 0/1 BGM）节点 = 0、key = 0。** 所以 eid 10（TOMA FIN）没有 BGM 是**数据本来的样子，不是预览器漏播**。所有 61 个非空条目都无 BGM；eid 61/62 为空。
2. EVT.BIN 只含 0x14（语音/SE）音频：全量 255 个 0x14 节点，cue 名 100% 是 `VCE_*`（177）或 `SE_*`（586），**没有任何 `BGM_*` 音频 cue**；也没有其他 EVT 文件（USRDIR 只有 `EVT.BIN`，其余为 PSPSND/PSPBGM/GRP/DAT/FARC/ADV 等）。
3. 所以 FIN 演出的 BGM 不在这份 EVT 脚本里：它由战斗/流程宿主在切入 FIN 演出时播放（`2File44 table0 = [11,13,12,0]` 是宿主与 EVT 共用的 BGM 槽位表，分别对应 FINISH/BTLLOST/BTLWON/TITLE；`op 0x13` 是引擎 `SND_Sub_17EA0` 提供的通用路径，但本作 EVT.BIN 未使用它）。`op 0x10` 宿主回调载荷是 UI 指令码（0..13），未发现 BGM 参数；这不是“BGM 藏在 0x10 里”的证据。
4. 预览器的 BGM 链路本身是**接通**的（`_describe_event` 0x13 解析正确；`_preload_entry_assets` 会把 bgm 入队；`_set_time` 过滤含 `bgm`；`_sync_audio` 有 bgm 分支；slot 命名 `bgm:tt:ki` 与 `cue:tt:ki:j` 不冲突）——但**因为数据里没有 op0x13，这条分支在真实数据上永远不会被触发**，所以用户听不到 BGM 是必然结果。
5. 审计发现 **2 个真实 BGM bug**（目前因 0 条 op0x13 而未暴露，一旦有 BGM 或加“试听 BGM”功能就会踩到）：
   - **Bug A（严重）**：`evt_assets.py:343` `Psbgm` 用 `Fsys(path, idx_off=0x1C)`，而 PSPBGM 条目表在 **0x14**（`audio_spec.md` §2/§11.1 已勘误过这个旧工具坑）→ 每个 `bgmno` 实际解码的是 **真实 track bgmno+2**，bgmno 38/39 读到空条目。table0 的 4 个槽位全部错位（FINISH 实际播 BTLLOST，BTLLOST 实际播 LOADEND 占位组……）。
   - **Bug B（中）**：`evt_audio.py` 循环重启用 `from_ms` 偏移而不是 0（`_Voice(..., start*2, start*2, loop, vol)` + `_fill` 里 `pos = start`；MCI 回退同样 `from from_ms`）。带 `from_ms>0` 的循环 BGM 每圈都会跳过开头/从 seek 偏移重播。

---

## (b) op 0x13 全量出现表

**扫描结果：0 条。** 63 条目 + extra program 全部无 op 0x13 节点/key。

| eid | tt | t0–t1 (s) | key idx | bgmno | name | duration |
|---|---|---|---|---|---|---|
| — | — | — | — | — | — | （无） |

扫描覆盖与计数（`_bgm_scan.py` 输出，完整 JSON 见 `_bgm_scan.json`）：

- 节点 op 总数：`0x01:61, 0x05:56, 0x06:56, 0x07:374, 0x08:374, 0x0b:196, 0x0c:193, 0x0d:193, 0x0e:57, 0x0f:28, 0x10:143, 0x11:9, 0x14:255`；**0x13: 0**。
- extra program @0x800（4096 B）：ops `0x01×1, 0x05×1, 0x06×1, 0x0e×1, 0x10×2`，op13 = 0。
- 条目分布：eid 0–9 无音频（短序章）；**eid 10/11 = TOMA FIN（互为副本，46 节点/164 key，仅 14 个 0x14，0 BGM，时长 13.90 s）**；eid 12/13 MIKO FIN（49 个 0x14）；14/15 STYL（19）；16/17 KANZ（17）；18/19 ACEL（27）；20/21 MISA（36）；22/23 KURO（28）；24/25 TSUC（16）；26/27 SASH（20）；28/29 ORIA（18）；30/31 ITSU（29）；32/33 KAZA（24）；34/35 AQUA（29）；36/37 MUGI（31）；eid 38–60 = BTLSPC（各 2–4 个 0x14）；所有条目 `0x13=0`。
- 全部 61 个非空条目均无 op0x13；无任何 `BGM_*` cue 名（前缀统计：`SE` 586、`VCE` 177）。
- eid 10/11 的 14 个 0x14：`VCE_TOMA_FIN_0..2`（tt41，1.000–11.999 s）、`VCE_TOMA_DAMAGE_A`（tt41，12.000–12.999）、`SE_TOMA_ATK_FOOTSTEP`、`SE_TOMA_ATK_DASH`、`SE_HIT_BLOW_D`、`SE_ACT_CRASH`、`SE_SWING_BLOW_A`、`SE_TOMA_ATK_DRAGON`、`SE_TOMA_ATK_IMGBRK_PUNCH`、`SE_ACT_CRASH`、`SE_HIT_BLOW_C`、`SE_TOMA_PART_IMGBRK_B2`。即 TOMA FIN 只有 3 句 FIN 语音 + 1 句受击语音 + 10 个 SE。
- eid 10 的 5 个 0x10 回调载荷：`[0,5,2,1,0..]`、`[0,4,0,1,0..]`、`[0,4,0,0,0..]`、`[0,9,0,1,0..]`、`[0,9,0,0,0..]`（tt25/26/27）；全 61 条目的 0x10 载荷共 25 种，均为 UI/宿主指令码形态（首项 0..13），无 BGM 槽位号形态。

### op 0x13 语义/映射核对（代码 + `_research/op_spec.md` §1）

- 引擎：`SND_Sub_17EA0(op, script+4, key, ctx)`，op0x13 → case 0（播放/更新）：
  `if (*(s16*)(key+8) >= 0) SND_PlayBgm_2(*(s16*)(BGM_table + *(s16*)(key+8)*2), (s8)*(key+0xD));`
  case 1（超时/结束）：`MCHG_Sub_E284((s8)*(key+0xC))`。
- key 布局（op0x14 实测 16 B 同族；op0x13 因 0 条样本，长度/key+0xA/+0xB/+0xC/+0xD 仅为代码推断）：`+0 u32 t0, +4 u32 t1, +8 s16 idx, +0xA ?, +0xB ?, +0xC s8 结束阈值(帧, 提前量), +0xD s8 附加参数`；idx **有符号**，`<0` 不播。
- **table0 映射已实测确认**（`evt_assets.DatTables`：`d44` = DAT member45 的 `@0x1C`；`_bgm_scan.py` / `_bgm_smoke.py`）：
  `table0 = [11, 13, 12, 0]` → idx 0 → bgmno 11 `BGM_INDEX_FINISH`；idx 1 → 13 `BGM_INDEX_BTLLOST`；idx 2 → 12 `BGM_INDEX_BTLWON`；idx 3 → 0 `BGM_INDEX_TITLE`。idx `<0` / `>=4` → `None`（越界）。任务里给的猜测映射（0→FINISH, 1→BTLLOST, 2→BTLWON, 3→TITLE）**正确**。
- `evt_timeline._describe_event`（`evt_timeline.py:199-215`）对 0x13 处理**正确**：`idx=_s16(d,8)` → `tables.evt_bgm(idx)` → `bgmno` → `tables.bgm_name(bgmno)` → `ev.audio={"kind":"bgm","idx","bgmno","name"}`、`ev.text="BGM  idx=%d → bgmno=… [name]"`。合成 key 测试（`_bgm_smoke.py`）：idx 0/1/2/3 → 11/FINISH、13/BTLLOST、12/BTLWON、0/TITLE；idx 4/-1 → `bgmno=None`（不崩）。
- 未建模：key+0xC（t1 前阈值/提前结束）、key+0xD（附加参数，疑似淡出/音量类，全部数据未验证）；`audio` dict 里无 vol/pan；`_sync_audio` 固定 `volume=100`。因 0 条 op0x13，这些目前不影响任何现有条目。
- 语义注：引擎在 key 窗口内周期调用宿主 `(P+0x240)(0, …)`，接近 t1（阈值 `key+0xC` 帧）时回调 `(P+0x240)(1, …)` 表示结束；预览器目前是“t1 到点即 `player.stop(slot)`”，没有提前量/淡出。同样因 0 条而不影响现状。

---

## (c) 工具 BGM 播放链路核对 / bug

### C1. 端到端可测部分（真实数据无法触发 op0x13，故用组件级 + 合成事件验证）

- `Assets(..., EVT, DAT, PSND, PSPBGM, None, at3tool).load()`：0.12 s；`probe()` = `{dat:True, psnd:True, bgm:True, grp:False, at3tool:True, cues:3013, evt_cue_tbl:250, evt_bgm_tbl:[11,13,12,0], psnd_sections:2125, bgm_tracks:40, errors:[]}`。
- `extract_events`：eid 10 / eid 11 各 164 事件，`audio_kinds={'bgm':0,'cue':14}`；`events_active` @2.0 s 只含 `(tt41,'cue','VCE_TOMA_FIN_0',1129)`（即 `_set_time` 的 `("cue","bgm")` 过滤对真实数据只会看到 cue）。
- `assets.bgm_wav(bgmno)`（at3tool 解码，缓存 `%TEMP%\evtstudio_audio\bgm_XX.wav`，实测本机在 `D:\DSHWorkplace\tmp\evtstudio_audio\`）：

| 调用 bgmno | 名称 | 实测 WAV | 实测时长 | 实际解码到的真实轨（Bug A） | 应得时长（正确映射） |
|---|---|---|---|---|---|
| 11 | BGM_INDEX_FINISH | OK，2,317,708 B，2ch/44100/16bit | 13.139 s | track 13（BTLLOST） | **15.092 s**（track 11，665,558 帧） |
| 13 | BGM_INDEX_BTLLOST | OK，1,771,988 B | 10.045 s | track 15（LOADEND，与 DUMMY 同组） | **13.139 s**（track 13，579,416 帧） |
| 12 | BGM_INDEX_BTLWON | OK，2,218,012 B | 12.574 s | track 14（VS） | **13.139 s**（track 12，579,416 帧） |
| 0 | BGM_INDEX_TITLE | OK，5,105,120 B | 28.940 s | track 2（CHRSEL） | **30.857 s**（track 0，1,360,799 帧） |
| 1（未用） | BGM_INDEX_MENU | OK，10,644,520 B | 60.343 s | track 3（BTL01） | 28.729 s（track 1） |

  解码耗时 0.07–0.30 s/轨；缓存命中 0.000 s。WAV 帧数 = 对应真实轨 `fact` 帧数（44 B 头 + fact×4 B），说明 at3tool 对未裁剪 padding 的 `.at3` 也能正确输出（`decode_to_wav` 写的是完整 raw 条目；`audio_spec` 建议裁剪到 RIFF 尾，实测非必需）。
- 合成 op0x13 事件过 `_describe_event` 正常（见上）。
- 真实 op0x13 的端到端（eid 播放）**无法在 EVT.BIN 上验证**：全 0 条，任何条目都不会进入 `_sync_audio` 的 bgm 分支。lead 若要端到端验证，需要：修 Bug A 后，用“试听 table0”按钮或在临时副本里把某个 0x14 key 改成 op0x13（不建议写入正式数据）。
- `AudioPlayer()`：`available=True, backend='waveOut mixer', last_error=''`；`play(wav, loop=False)` 返回 True、slot 生效。本机音频设备可用。

### C2. 代码路径（`evt_studio.py` 快照 01:05:50）

- `_preload_entry_assets`（`:726-742`）：遍历 `self.events`，`a.kind=="cue"` → `_enqueue_cue`；**`a.kind=="bgm" and a.bgmno is not None` → `_enqueue_bgm(a["bgmno"])`（`:735-736`）**；贴图同理。入口在 `_select_entry`（`:808` 附近）与 `_on_apply_key`。→ **2D 预加载路径会入队 BGM，逻辑没问题**。
- `_preload_worker`（`:663-712`）kind=="bgm"：`wav = assets.bgm_wav(bgmno) if assets.bgm is not None else None`；成功则 `player.preload(wav)`；`gen` 未变则 `_bgm_ready[bgmno]=wav`（`:686-696`）。
- `_enqueue_bgm`（`:720-724`）：`_preload_bgms` 去重 + `(gen,"bgm",bgmno)` 入队。
- `_set_time`（`:1189-1210`）：`active=[e for e in act if e.audio and e.audio.get("kind") in ("cue","bgm")]`（`:1201-1202`）；`new={(e.tt,e.key_index):e}`；`force_audio` 时 `stop_all` + 清空 active/slots；`force_audio or keys 变化` → `_sync_audio`。→ **op0x13 事件（若有）会到达 `_sync_audio`**。
- `_sync_audio`（`:1361-1440`）bgm 分支（`:1409-1434`）：`bgmno=None` → note“BGM idx=… 无映射”并标记 started；`bgmno not in _bgm_ready` → 入队 + note“BGM[n] 解码中…” + `continue`（不进 `_active_audio`，下一 tick 重试）；就绪且 `wav` 非空 → `slot="bgm:%d:%d"%(tt,ki)`，`from_ms=int(max(0.0,(ti-ev.t0)/UNITS_PER_MS))`，`player.play(slot, wav, volume=100, from_ms=from_ms, loop=True)`；`wav` 为空 → note“BGM … 无法解码（缺 at3tool/PSPBGM）”；离开窗口时 `player.stop(slot)`（`:1365-1368`）。
- **slot 命名/键冲突检查**：bgm slot = `"bgm:tt:ki"`，cue slot = `"cue:tt:ki:j"`；`_slots`/`_active_audio` 键 = `(tt, key_index)`，每个 key 只属于一个节点/op，不会 cue/bgm 撞键。**无冲突**。
- `_entry_hint`（`:127-155`）会把音频名含 `BGM_` 的条目标为 “BGM”，但 EVT 没有 `BGM_*` cue，故 FIN 条目标为角色 FIN（符合预期）。
- 当前 `_redraw`（`:879-946`）只画 key 行（op_color；0x13/0x14 均 `audio` 橙色）和播放头，**没有 BGM/音频专用轨道**；但 lead 已在 `__init__` 加了轨道脚手架（`:224` `_muted_lanes`、`:227` `_audio_bar_items`、`:235-237` `_audio_top/_lane_h/_node_top` 注释“24 + 2×16 audio lanes”），正在做音频车道。

### C3. Bug A — PSPBGM 轨道表错位 2 轨（`evt_assets.py:343`，严重）

- 位置：`evt_assets.py:343` `self.fsys = Fsys(path, idx_off=0x1C)`（`Psbgm.__init__`）；同文件 `:11` 的 docstring 也写成“索引 @0x1C”。
- 事实：PSPBGM.BIN 头 = `(40, 0x800, 16, 18, 0x3FFFF)` 五个 u32，**条目表从 0x14 开始**（0x14 就是 entry[0] = `0x47904` → off 0x800/size 495,680；0x18 是 entry[1] = `0x3d070a9` → off 0x7A000）。`audio_spec.md` §2/§11.1 明确勘误：“条目表 @0x14（不是 @0x1C）”，并点名 `bgm.py/fsys.py` 的 @0x1C 旧错。工具里 `Fsys` 默认 `idx_off=0x14`（DAT/GRP/EVT 都正确），唯独 `Psbgm` 传了 0x1C。
- 后果：`entry i` 实际读的是真实 track `i+2`；track 38/39 读成 `(0,0,0)` 空条目（`at3tool` 失败 → `bgm_wav` 返回 None）。实测（`_bgm_tracks.py`）：
  - `bgm_wav(11)` → 真实 track 13（fact 579,416，13.139 s），应为 track 11（665,558，15.092 s）；
  - `bgm_wav(13)` → 真实 track 15（442,986，10.045 s，属 `LOADEND/DUMMY` 占位同组），应为 track 13（579,416，13.139 s）；
  - `bgm_wav(12)` → 真实 track 14（554,492，12.574 s），应为 track 12（579,416，13.139 s）；
  - `bgm_wav(0)` → 真实 track 2（1,276,269，28.940 s），应为 track 0（1,360,799，30.857 s）。
- 影响：所有 BGM 都播错曲（table0 四个槽位全错）；`bgmno 38/39` 直接解码失败。以前没暴露是因为 EVT.BIN 里没有 op0x13。
- 修复：`evt_assets.py:343` 改为 `Fsys(path, idx_off=0x14)`（顺带改 `:11` / `:339` 的 docstring）。修后自检：`bgm_wav(11)` WAV = 2,662,276 B / 665,558 帧 / 15.092 s；`bgm_wav(13)` 与 `bgm_wav(12)` = 2,317,708 B / 13.139 s；`bgm_wav(0)` = 5,443,240 B / 1,360,799 帧 / 30.857 s（与 `audio_spec.md` §9 样本一致）。

### C4. Bug B — 循环 BGM 从 `from_ms` 偏移处重启（`evt_audio.py`，中）

- 位置：`AudioPlayer.play` → `_MixPlayer.play`（`evt_audio.py:378-384`）：`start = from_ms*OUT_RATE/1000`；`if loop: start %= frames`；`_Voice(slot, data, start*2, start*2, bool(loop), vol)` → `pos` 与 **`start_pos` 都等于 `from_ms` 偏移**。`_MixPlayer._fill`（`:284, :292`）：`start = v.start_pos`；到尾时 `pos = start`。MCI 回退同理（`:486-487` `play … from from_ms`；`:538-541` 循环重启仍 `from from_ms`）。
- 复现（`_bgm_smoke.py`，device-free 直接调 `_fill`）：`TOTAL=20000` 帧、`from_ms=100`（`start_pos=8820` 采样 / 4410 帧）、`pos` 置于尾前 100 帧；`_fill()` 后混合帧 `frame[100]=4410`、`frame[101]=4411`（应为 0、1）；`wrap 后 pos=5192 帧`（应为 782 帧）。即**循环回跳到了 seek/入场偏移处，而不是曲首**。
- 影响：op0x13 若存在，BGM 在 `ev.t0 + 解码延迟` 处起播（`from_ms` 通常几十 ms）；每次循环跳过开头几十 ms（若循环体是整曲，相当于每次都从几十 ms 处开始，开头永不重播）；用户 seek 到曲中后再循环，则每圈都从 seek 偏移重播（若 seek 超过曲长，`start %= frames` 还会落到曲中随机位置）。整曲 `loop=True` 是否应回到 0 还是 smpl loop_start 见下。
- 修复建议：
  1. 最小改动：`AudioPlayer.play(..., loop=True)` 时 `_Voice(..., start_pos=0, loop=True)`，仅用 `pos=start` 作为首次起播位置；MCI 循环重启固定 `play alias`（不带 `from from_ms`），并把 `_loop_restart` 里记录的重启偏移改为 0。
  2. 更准确（可选）：PSPBGM 轨带 `smpl` 循环区（表见 §(d)）；`-repeat 1` 给单遍全长（含编码延迟 2,801 帧），循环应回到 `(loop_start - delay)` 而不是 0。仅 track 0/12/13 有 smpl；track 11 无。当前预览器忽略 smpl（整曲循环），对 FINISH/BTLWON/BTLLOST/TITLE 可接受但有开头静音/延迟。
- 其它小项（不算 bug，记录）：`_sync_audio` 对 BGM 固定 `volume=100`、无 key+0xD/0xC 语义；`bgm_wav` 缓存 `%TEMP%/evtstudio_audio`，进程内 `_wav_cache` 只在 `Psbgm` 实例；`decode_to_wav` 用 `bgm_%02d.at3/.wav` 文件名，同一 TEMP 目录下多实例/多游戏不隔离（可接受，注意覆盖）。

---

## (d) PSPBGM 时长 / 占位轨（bonus）

- table0 引用的 4 个 bgmno 均**不是** DUMMY 占位轨（DUMMY06..10 = track 35..39；`audio_spec` / CSV 标注）；但 **BTLWON 与 BTLLOST 是同一段音频**（track 12/13 均为 579,416 帧、同一 smpl `(274274, 583311)`、内容相同），属“同曲复用”。`BGM_INDEX_BTLLOST`/`BTLWON` 在正确映射下都约 13.14 s。
- 正确映射下 table0 目标轨（`Fsys(idx_off=0x14)` 实测 `fact` 帧数 / 时长 / smpl）：
  - `0 TITLE` → track 0：fact 1,360,799 = **30.857 s**；smpl loop `78,389..1,363,599`（含 2,801 编码延迟；`audio_spec` CLI 修正 75,588..1,360,798）。
  - `11 FINISH` → track 11：fact 665,558 = **15.092 s**；**无 smpl**（单遍曲）。
  - `12 BTLWON` → track 12：fact 579,416 = **13.139 s**；smpl loop `274,274..583,311`。
  - `13 BTLLOST` → track 13：fact 579,416 = **13.139 s**；smpl loop 同 track 12（内容与 12 相同）。
  - （对照：track 14 VS = 554,492 / 12.574 s 无 smpl；track 15 LOADEND 与 29/30/35..39 = 442,986 / 10.045 s、smpl `30,081..206,479`。Bug A 下 bgmno 13 正好落到这个 10.045 s 占位组。）
- 结论：BGM 本身存在且可解码；**EVT.BIN 没引用它们**，所以“eid 10 预览没 BGM”不是解码失败/at3tool 缺失（`probe` 全 True）。用户若想听 FIN 相关 BGM，目前预览器没有入口（除非加“试听 table0 BGM”或 EVT 数据出现 op0x13；注意先修 Bug A，否则播错曲）。

---

## (e) 给预览器的 UX 建议

1. **明确告诉用户“EVT 不控制 BGM”**：条目信息/音频标签处，当该条目 op0x13 计数为 0 时显示如 `无 BGM 指令（EVT.BIN 全量 0 条；FIN/BTL 曲目由战斗宿主播放）`，避免用户以为漏播或工具故障。可在 `_fill_summaries`/`_select_entry` 统计 `n_bgm`（`extract_events` 里 `audio.kind=="bgm"` 计数），显示在 entry 行/标题/`lbl_audio`。
2. **音频轨道（lead 正在做）**：
   - 分两条 lane：`语音/SE (0x14)` 与 `BGM (0x13)`；BGM lane 即使为空也保留标题/说明（“本条目无 BGM 指令”），让“没有”这件事可见；有 op0x13 时画色块标 `BGM idx=0 → FINISH` 等（`ev.audio["name"]` 已带名字），并在 key 列表 `ev.text` 显示（已正确）。
   - BGM 轨道建议标注 `t0..t1`（窗口语义 = 播放起止/超时标记）；可把 `key+0xC` 阈值画成 t1 前的虚线/提前结束标记（当前数据无样本，可先不做）。
   - 顶栏“发声: N 路”对 BGM 单独计数（如 `BGM 1 路 · 语音/SE 3 路`），`_sync_audio` notes 已能显示 `BGM[n] 名称`。
3. **“试听 table0 BGM”开发/调试入口（可选，需先修 Bug A）**：在“资产/设置”或预览侧栏加 `试听 FINISH / BTLLOST / BTLWON / TITLE`（显示 bgmno、估算时长、循环），并明确标 `宿主 BGM（非 EVT 引用）`；这能直接回答用户“FIN 的 BGM 是什么”的疑问。注意与 EVT 播放互斥（`player.stop_all`/slot 管理），以及修 Bug B 后再循环试听。
4. **文档/注释**：`evt_assets.py` 文件头与 `Psbgm` docstring 的“索引 @0x1C”改为 0x14；在 README/`bgm_audit` 说明 EVT.BIN 无 op0x13。
5. 若用户期望“预览 FIN 时像游戏一样有 BGM”，可做**宿主模拟**：选中 eid 10/11（或其他 FIN 对）时默认播 `BGM_INDEX_FINISH`（table0 idx 0），但必须在 UI 标注这是“宿主 BGM 模拟”，不是 EVT 数据；否则与“EVT 数据无 BGM”的事实混淆。

---

## 附：复跑与证据位置

- 全量扫描：`python _research/_bgm_scan.py` → 终端表 + `_research/_bgm_scan.json`（`op13: []`、`per_entry[].audio/callbacks`、`evt_bgm_tbl`、`bgm_names`）。
- 播放链路：`python _research/_bgm_smoke.py` → `Assets` probe、eid10/11 `extract_events`、合成 op0x13 `_describe_event`、`bgm_wav(11/13/12/0/1)` 实测、AudioPlayer、循环 bug 数值复现。
- 轨道映射：`python _research/_bgm_tracks.py` → 0x14 vs 0x1C 对照与 table0 期望/实际时长。
- 引擎语义来源：`_research/op_spec.md` §1（`SND_Sub_17EA0` / `EVT_Sub_16264` case 0x13）、`_research/audio_spec.md` §2/§5/§9/§11.1（容器 0x14、table0、PSPBGM、旧工具 @0x1C 勘误）。
- 未验证/局限：op0x13 的 key 实际长度与 `+0xA/+0xB/+0xC/+0xD` 值（0 条样本，仅按引擎代码推断）；宿主 `SND_PlayBgm_2` 的调用点（eboot 战斗逻辑）未在本次审计内定位；未在 GUI 里跑真实 op0x13 端到端（数据无样本）。
- 工具文件未被修改（`evt_*.py` mtime 未变）；仅新增 `_research/bgm_audit.md`、`_research/_bgm_scan.py`、`_research/_bgm_scan.json`、`_research/_bgm_smoke.py`、`_research/_bgm_tracks.py`。
