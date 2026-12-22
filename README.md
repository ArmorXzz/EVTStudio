# EVTStudio — 魔禁 PSP EVT 事件演出预览 / 编辑器

[![CI](https://github.com/ArmorXzz/EVTStudio/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/ArmorXzz/EVTStudio/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

逆向分析 `EVT.BIN` 事件脚本，把演出**时间轴**画出来并按时间播放：语音 / SE / BGM 能播放的都播放，
**2D 特效按 480×272 画布实时合成预览**（贴图 / UV / 位置 / 缩放 / 旋转 / 颜色 / 层级 + 全屏 fade），
粒子特效、相机 / PWM / 宿主回调逐条列出；支持缩放/拖动时间线、音频类型分轨（同类智能分轨）+ 按类型静音、试听宿主 BGM、
修改时间窗并重新打包 `EVT.BIN`（保存为副本，不改原文件）。

> **English (short)** — EVTStudio is a timeline viewer / editor for the `EVT.BIN` event scripts of
> *A Certain Magical Index* (PSP). It parses the event bytecode with your own game files (no game
> assets are bundled), plays voice / SE / BGM, composes the 2D effect preview onto a 480×272 canvas
> (texture / UV / transform / rotation / color / blend + full-screen fade), and lets you retime
> key windows and repack `EVT.BIN` into a copy. Requires Python 3.10+ with tkinter; `Pillow` is
> optional (2D preview). Tested on Windows 11 / Python 3.13. See §1 for the quick start, [LICENSE](LICENSE) for licensing.
>
> **本工具不包含任何游戏资产**。运行前需要自己导入 `EVT.BIN` 及被它引用的资产
> （`DAT.BIN` / `PSPSND.BIN` / `PSPBGM.BIN` / `GRP.BIN`，BGM 播放另需 `at3tool.exe`）。
> 界面字体：**全局使用本机已安装的 OPPO Sans 4.0**（按 `OPPO Sans 4.0` → `OPPO Sans 4.0 Medium` →
> `OPPO Sans 4.0 SemiBold` → `OPPO Sans 4.0 Light` → `Microsoft YaHei UI` … 依次回退；Tk 默认字体、
> 菜单、下拉列表、列表/画布/按钮/输入框全部统一，见 `evt_studio._apply_global_font`）。
> Python 3 标准库 + `tkinter` 界面；**2D 合成预览需要 `Pillow`**（`pip install pillow`，缺失时仍可播放/看时间线/fade 色块）；自动截图脚本也用 Pillow。
> 运行环境：Windows + Python 3.10+（音频播放走 Windows `winmm`：默认 **waveOut 软件混音**，失败时回退 MCI；
> 非 Windows 下静默降级为无声）。
> 在 Python 3.13 / Windows 11 上测试。

---

## 1. 快速开始

```bash
python evt_studio.py                     # 启动界面
python evt_studio.py --evt <EVT.BIN>     # 启动并直接载入 EVT.BIN
python evt_studio.py --selftest --evt <EVT.BIN>   # 无界面自检（校验格式层、时间轴、资产、编辑往返）
python evt_studio.py --smoke --evt <EVT.BIN>      # 界面冒烟测试（自动播放/定位/编辑/还原后退出）
```

**首次使用需要导入资产**：点击工具栏「资产设置…」，按需填下面几项。也可点「自动探测」自动查找：
会在 `EVT.BIN` 所在目录 / 上级目录、环境变量 `EVTSTUDIO_ASSETS` 指定的目录、脚本目录 / 当前目录及其
`assets\`、`game\` 子目录里寻找同名资产（`PSPSND` 另外接受 `PSPSND_mod.BIN`、`PSPSND_mod_fixed.BIN`）。

| 资产 | 说明 | 是否必须 |
|---|---|---|
| `EVT.BIN` | 事件脚本容器（EBOOT 的 FSYS 成员 14）。63 个 EVT 条目 + 0x800 处一个索引外附加程序。 | 必须 |
| `DAT.BIN` | 数据中心（FSYS 容器）。**成员 45 = `2File44`** 的 2 张小表提供 EVT 的声音索引映射；成员 16 提供角色名。 | 必须（声音/名称） |
| `PSPSND.BIN` | 音效/语音库（2124 段，PS-ADPCM VAG）。用于把 cue 号解码成可播放 WAV。 | 声音播放 |
| `PSPBGM.BIN` | BGM 库（40 轨，AT3）。EVT 的 BGM op（0x13）用它播放。 | BGM 播放 |
| `GRP.BIN` | 贴图/模型/特效归档。2D 特效（op0x0c/0x0d）引用的 SHTXPS 贴图解码后在预览框按 480×272 合成（UV/位置/缩放/旋转/颜色/混合 + fade）。 | 可选（贴图预览） |
| `at3tool.exe` | 外部 AT3→WAV 解码器（常见于 `bgm_work\at3tool.exe`）。BGM 播放需要。 | BGM 播放 |

路径记住在 `evtstudio_settings.json`（与脚本同目录）。所有资产在运行时读取，工具目录里不复制游戏内容。
可选环境变量：`EVTSTUDIO_ASSETS`（额外的资产搜索目录）、`EVTSTUDIO_AT3TOOL`（`at3tool.exe` 路径）、
`EVTSTUDIO_GRP` / `GRP_BIN`（`GRP.BIN` 路径）。
资产缺失时不报错：时间轴仍可浏览，对应声音/名称显示为不可用。

英文版 / 日文版 / 汉化版数据均可：EVT 与资产按内容解析，`PSPSND` 读取采用容器表里标注的偏移（支持
`desc2` 重排的 PSPSND，也兼容原版）；`DAT.BIN` 的 `FSYS` 容器与 Shade-RLE 解压通用。

---

## 2. 界面

```
┌ 工具栏: 打开 EVT.BIN… | 资产设置… | 重新加载资产 | 保存 EVT.BIN… | 1 帧@60Hz = 32 tick，1 秒 = 1920 tick | 资产状态
├─ 左：EVT 条目（选择播放）──────────────┬─ 右上：播放控制 + 时间线画布 ────────────────────────────────────────────┐
│  编号 时长 节点数 事件数 摘要          │ ▶ 播放 ⏹ 停止 ☑循环 速度 1.0x 开始 0.000 还原 结束 15.233 自动 帧 0/914 │
│  14  15.233 65 158 角色 FIN 演出       │ M 全部静音  ♪ 试听宿主 BGM ▾                                            │
│  15  …                                 │ 时间刻度；音频类型轨：♪ BGM / ♪ 语音 / ♪ 命中 SE / ♪ 角色 SE·… / ♪ 通用 SE │
│  ++  extra@0x800 索引外程序            │   同类按时间窗智能分轨（重叠各占子轨）；M 框=按类型静音；TT 行=节点        │
│                                        │ 选中 key 黑边；起止虚线；红色播放头；横/纵向滚动；Ctrl+滚轮缩放；Ctrl+…  │
│                                        ├─ 右下：当前命中事件 | 2D 合成预览 300×170 | 选中 key 编辑 ───────────────┤
│                                        │ 预览：0x0c/0x0d 贴图按 UV/位置/缩放/旋转/颜色叠加 + fade；下方说明层/贴图   │
│                                        │ 编辑：开始/结束秒 → 应用 / 还原该键 / 还原全部 → 保存 EVT.BIN…            │
└────────────────────────────────────────┴──────────────────────────────────────────────────────────────────────────┘
```

操作要点：

- **播放/定位**：`空格` 播放/暂停；`←/→` ±0.5 s（`Shift` ±0.1 s）；`Home/End` 跳开始/结束；`PgUp/PgDn` ±2 s；
  `+/-` 缩放、`0` 适配；`⏹` 停止回区间起点。循环、速度（0.25x–4x）可调。
- **时间线交互**（类 AU 体验）：滚轮上下滚；`Ctrl+滚轮` 以鼠标位置为中心缩放；`Shift+滚轮` 平移；
  底部横向滚动条可在缩放后平移；**拖色块**移动该 key 时间窗，**拖色块两端**改起止；
  **拖刻度/空白**刷播放头（带音频跟随）；**双击**色块/刻度跳转；点击色块选中（黑边）。
- **音频类型轨（分类分轨）**：顶部按音频类型分组显示——`♪ BGM`（恒显示；无事件时提示「EVT.BIN 全量 0 条」）、
  `♪ 语音`（`VCE_*`）、`♪ 命中 SE`（`SE_HIT_*`）、`♪ 角色 SE·<角色>`（`SE_<角色>_*`，14 名角色，标签自动带中文名：
  上条/美琴/ステイル/神裂/一方通行/御坂妹/白井黒子/土御門/サーシャ/オリアナ/五和/風斬/アックア/麦野）、
  `♪ 通用 SE`（`SE_SWING_*`/`SE_ACT_*`/`SE_BTL_*` 等）、`♪ 其他`。每种类型一行组头（含 `×数量`），
  组内**同类音频智能分轨**：按发声窗口起止贪心分配到最早空闲的子轨，重叠的音频各占一条子轨、不挤在同一条
  轨道上（子轨数 = 该类型的最大并发；如 EVT 14 角色 SE ×11→5 子轨、EVT 18 角色 SE ×24→11 子轨），
  子轨里的色块带事件名（短块只显示颜色）。播放头扫过时按窗口起止自动起停、循环。
  每个类型组左上有 `M` 框（**按类型静音**，静音后该组标签变红、色块变灰），TT 行左侧也有 `M`（按节点静音），
  工具栏 `M 全部静音` 一键静音/恢复；**静音只影响发声，不动时间线与预览**。
- **试听宿主 BGM**：EVT 里没有 BGM 指令时，可用工具栏 `♪ 试听宿主 BGM ▾` 任选 PSPBGM 的 40 轨试听
  （循环，再点一次停止）——这是战斗/菜单界面（EBOOT 宿主代码）直接调 `SND_PlayBgm_2` 播的曲子，供对照。
- **开始时间**可手动编辑并「还原」回 0；**结束时间**可手动填写或点「自动」（= 全部 key 的 `t1+1`，
  即最后一个 key 的结束帧）；两端都是 60fps 帧对齐，播放范围限定在这两个时间之间。
- **编辑**：选中一个 key 后右侧出现「开始/结束」秒数，改完点「应用」（立即重画时间线并生效）；
  「还原该键」撤销当前 key 修改，「还原全部」撤销本条目全部修改；工具栏「保存 EVT.BIN…」把
  **所有修改过的条目**（含被同步的变体条目）重新打包写出，默认文件名 `<原名>_edited.BIN`，不会覆盖原文件。
- **同内容变体联动**：原版 EVT 里有多对**逐字节完全相同**的条目（如角色 FIN 的左右机位变体：
  EVS 11/12 = EVT 10/11，`Tbl_210BB0_Callback_11` 事件 0xc 按 `Chara_Sub_5C868()` 的符号**二选一**执行）。
  判据是「把 key 时间窗归零后整条 `dec` 相同」，所以**已经只改过其中一个变体的文件也能识别**。
  这类条目在左侧列表里带 `⇄10/11` 标记；选中后编辑面板出现「☑ 同步同内容变体条目」（默认勾选），
  点「应用」/拖动改时间窗/「还原该键」「还原全部」都会把当前条目的 key 时间窗**镜像到同组其它条目**
  （例如改 EVT 10 会同时改 EVT 11），避免实机走到没改的那个变体而看似“失效”；取消勾选则只改当前条目。
  保存时每个有改动的条目都会 `pack()` 并 `set_dec()`，再统一 `rebuild()`。
- **2D 预览**：按 480×272 合成后缩放到 300×170（规格见 `_research/preview2d_spec.md`）：`0x0c` 状态
  （UV 矩形/锚定/帧号）+ `0x0d` 绘制（位置/缩放/旋转/颜色）配对成层；**层与全屏 fade 按 TT 升序混排**
  （同 TT：层先、fade 后），按混合模式合成：`t9=1` 普通 alpha、`t9=2` 加色、`t9=0` 覆盖；fade `type0/1`
  alpha、`type2` 加色；最近邻采样（与 EBOOT/参考实现一致）。PSC6 模型（GRP#754）显示占位块；
  GRP#792 的 rect 落在全透明区＝无可见输出（按原样呈现）；预览下方列出当前贴图层（GRP#、rect、尺寸）
  与粒子/模型计数。
- **流畅性**（v1.1 重写播放核心；v1.2 缓存/节流 + 引擎声像）：选条目后，该 EVT 用到的 cue、BGM、贴图都在**后台预热线程**里完成，
  界面线程不做重活；音频由 winmm waveOut 单设备 + 混音线程以 4×20 ms 缓冲连续输出（每路独立增益/左右声像）；
  时间线用 `after(16)` 并调 `timeBeginPeriod(1)`（实测 tick ≈17–19 ms）；2D 合成按图层签名缓存，fade 变化只重合成不重解码；
  GRP 条目/贴图元信息（`entry_info`/`texinfo`）与「缩放+旋转」后的层图也缓存；标签（fade/图层/时间/发声）未变化不刷新 Tk。
  实测 `_set_time`（60 fps 逐 tick，含不停关键帧变化）：EVT18 5.6–7.2 s（3 层旋转贴图 + 加色 fade）从 **~235 ms → avg 4.6 ms**
  （p50 1.7 ms）、EVT14 0.58 ms、EVT10 1.84 ms、EVT34 5.8 ms；解码未完成时下一 tick 自动补播并按窗口内偏移对齐。

---

## 3. 时间轴语义（已由 EBOOT 反编译核对）

- 时间单位：**1 tick = 1/1920 秒**（1/32 帧 @60 Hz，1 帧 = 32 tick）。EBOOT 里 `EVT_ParseTimelineTrack`
  直接拿 key 的 `[t0, t1)` 与程序当前时间比较：`t0 <= t < t1` 为窗口内（phase `0x80`），
  `t1` 帧为离开帧（`0x800`）、`t0` 帧为进入帧（`0x400`）、key 变化（`0x200`）。
- 每个 TT 节点：头字节 `op`，`u16 @ +2` = key 数，`+8` 是 key 记录指针数组，
  `+0x10` 是当前 key 游标。每条 key 记录前 8 字节固定：`t0: u32, t1: u32`，其后是参数体。
- 每个 op 的 key 参数体长度固定（结构体）。本工具对**时间字段**（前 8 字节）以及部分 op 的
  简单参数做识别；其余按 `未知`/`2D 特效`/`3D 音效` 等形式列出并显示十六进制摘要。
- 时间线的 `t0/t1` 在编辑器里以 60fps 帧对齐：`t0 = frame*32`、`t1 = frame*32 − 1`
  （与原始 EVT 的编码习惯一致；原始 EVT 的所有边界都是 `N*32` / `N*32−1`）。
- **成对变体条目**：原版 EVT 里 14 对条目内容逐字节相同（`[10,11]`、`[12,13]`…`[36,37]`；玩家角色 FIN 的
  左右机位变体；EVS 11/12 = EVT 10/11）。`Tbl_210BB0_Callback_11` 事件 0xc 在实机按 `Chara_Sub_5C868()`
  的符号二选一执行 EVS 0xb / 0xc（`FSYS_ReadFile` 成员号 1 基 → `EVS id = EVT 条目号 + 1`）；所以
  **只改其中一个变体，实机走到另一个时看不到修改**，必须成对修改（编辑器的同内容变体同步机制见 §2）。

常见 op（EVT 实际用到的 13 种）：

| op | 名称 | 播放/展示 |
|---|---|---|
| 0x01 | 时间轴跳帧 | 事件全时长；`key+8` 为目标时间 |
| 0x05 / 0x06 | 相机锚点 A / B | 仅列出窗口 |
| 0x07 / 0x08 | PWM 特效 / 轨迹对象（全参数） | 仅列出窗口、key 数量与 EVS kind3 模型/特效 id |
| 0x0B | 粒子特效 PTC | 列出 EVS 记录号 → PTC 粒子 id（EVS kind8，如 916/919/927）；仅展示，不模拟粒子 |
| 0x0C / 0x0D | 2D 特效状态 / 2D 特效绘制 | **2D 合成预览**：0x0c 提供 UV 矩形/锚定/帧号，0x0d 提供位置/缩放/旋转/颜色/混合（t9=1 alpha、t9=2 加色、t9=0 覆盖）；配对成层，与 fade 按 TT 顺序合成到 480×272 画布；`script+4` 指向 EVS[0] 记录（kind6）→ GRP 条目号 → SHTXPS；PSC6 模型（754）占位块 |
| 0x0E | 全屏 fade | **预览**：窗口内按 `u=(t−t0)/(t1−t0)` 插值 4 字节 BGRA→RGBA；`type = key[16]`，type0/1 普通 alpha、type2 加色、type3 未用；与 2D 层按 TT 混排 |
| 0x0F | 画面参数 | 列出窗口 |
| 0x10 | 宿主回调 | 列出窗口与回调索引（回调指针来自 EVT 程序 +0x48/+0x4C，属于 EBOOT 运行期） |
| 0x11 | 3D 音效参数 | 列出窗口 |
| 0x13 | BGM 起止 | **播放**：取 `2File44` 表 0（`[11,13,12,0]`）得 BGM 号，`PSPBGM` 解码播放，窗口内循环 |
| 0x14 | 语音 / SE | **播放**：取 `2File44` 表 1（250 项）得 cue 号，`PSPSND` 解码播放；SE 按引擎 `SND_Sub_E500` 模型换算音量/声像（见下） |

`0x14` key：`+8` `i16` = 表 1 索引，`+0xA` `u8` = 音量（×10），`+0xB` `u8` = 声像（×10）。
引擎换算（`SND_Sub_E500` @0x0880E500，已从 EBOOT 反编译核对；仅 SE `cue.kind=0` 走此路径，语音走 `SND_PlayVoice(cue,0,0)` 不传 vol/pan）：
`音量 = clamp(((vol%+pan%)/200) × cue[+0x0C], 0, 127)`（`cue[+0x0C]` 为每 cue 音量刻度：127=满，SE 里还有 0/50/85/102/110/120…）、
`声像 = clamp(((pan%−vol%)/100) × 64 + 64, 0, 127)`（0=全左、64=中、127=全右）。
本工具播放时按 `gain = 音量/127`、线性平衡声像（0→左、64→居中、127→右）输出；事件列表/发声行标 `→ 引擎 音量=x 声像=y`。
`0x13` key：`+8` `i16` = 表 0 索引，其余同。窗口进入时开始播放，离开（或跳转）时停止。
`0x14` 的索引 −1 表示无声音。

声音解析（与本仓库 `IndexPSPSNDEditor` 的结论一致）：

1. `2File44`（DAT 成员 45，540 B）：头 `[2, 0x218, 0x1C, 0x1C, 4, 0x24, 250]`；
   `@0x1C` = BGM 表 4×i16；`@0x24` = SE/语音表 250×i16（cue 序号）。
2. `DAT10`（DAT 成员 11，48,896 B）：`@0x1C` = 3013 条 cue × 16 B（`+0 u16 section`、`+2 u16 kind`、
   `+6 u16 note`；`kind==1/3` 为语音）。名称表在 `DAT12`（成员 13）：3013 个 cue 名 + 41 个 BGM 名。
3. `PSPSND`：cue → 段 → `PPTN` 表里 `note_lo ≤ note ≤ note_hi` 的 program → 记录 → PS-ADPCM 解码；
   语音 cue 走 `record = note`。BGM 号 → `PSPBGM` 的 AT3 成员 → `at3tool -d -repeat 1 in.at3 out.wav`。

---

## 4. 文件结构

| 文件 | 作用 |
|---|---|
| `evt_format.py` | 自包含格式层：FSYS 容器读写、Shade-RLE 编解码、EVT 三段式程序解析/打包、key 时间字段读写、保留 0x800 附加区、`rebuild()` 重打包。 |
| `evt_timeline.py` | 时间轴语义：tick↔秒、phase 位、op 名称/颜色、事件抽取（`extract_events`）、`auto_end`、当前命中事件、音频起止。 |
| `evt_assets.py` | 资产层：FSYS / DAT 读取（Shade-RLE）、`2File44` 表、PSPSND 容器 + PS-ADPCM 解码 + WAV 写出、PSPBGM + at3tool、GRP 贴图（`grp_texture` 棋盘底预览）、路径自动探测、`Assets` 门面（带缓存）。 |
| `evt_grp.py` | GRP.BIN 容器 + SHTXPS 贴图解码（T4/T8/T32/F32）：RGBA 导出与 PNG 写出（自包含，源自 `_research/texture_proto.py`）。 |
| `evt_audio.py` | 播放层：winmm **waveOut 软件混音**（44100 Hz/立体声/16-bit，4×20 ms 缓冲，后台线程；多路混合/循环/**增益+声像**（每路左右通道增益）/起始偏移，`preload()` 缓存解码）+ 旧 MCI 实现作回退（仅整体音量）；非 Windows 自动降级。 |
| `evt_studio.py` | tkinter 界面（缩放/拖动时间线、音频类型分轨+同类智能分轨+按类型/节点静音、BGM 试听、2D 合成预览、key 编辑/保存）+ `--selftest` / `--smoke` / 命令行入口。 |
| `_research/` | 逆向过程留档：研究脚本（`dump_evt.py`、`sum_evt.py`、`evs_dump.py` 等）；`texture_proto.py`（贴图原型，已接入为 `evt_grp.py`）、`audio_proto.py`（音频参考实现，113 项自测）；规格文档 `op_spec.md`（op 语义/资产映射）、`audio_spec.md`（音频解析）、`texture_spec.md`（贴图映射）、`preview2d_spec.md`（2D 合成/混合/fade 规格与验证表）；`_p2d_render.py`（独立参考渲染器，用于逐像素对照）、`_cmp2d.py`（把工具预览与参考图对比）。`out/` 为派生文本 dump 与对照图，由脚本在本地生成，已 gitignore、不入库。 |
| `docs/` | 界面截图（`gui_main.png`、`gui_2d_fade.png`、`gui_2d_fade_pv.png`）。格式笔记见 `_research/texture_spec.md`、`preview2d_spec.md`、`op_spec.md`；EBOOT 反编译文档（`eboot-re/docs/`）为作者另存的配套逆向笔记，不在本仓库。 |

格式/音频/时间线层只用标准库；**2D 合成预览、逐像素对照与截图脚本需要 Pillow**（缺失时 2D 预览退回 Tk 色块近似）。

---

## 5. 验证

`python evt_studio.py --selftest --evt <EVT.BIN>` 会做：

- EVT 容器：63 条目、0x800 附加区 4096 B 存在、**未修改时 `rebuild()` 与原文件逐字节一致**
  （237,568 B）、附加区程序可解析。
- 时间轴：条目 10（上条当麻 FIN 演出）46 个节点、`auto_end = 26688 ticks`（13.900 s）、
  `VCE_TOMA_FIN_0/1/2` 窗口 `1920–8639 / 13056–15935 / 17792–23039`。
- 资产：DAT 载入 3013 条 cue、`2File44` 表 250 项 / BGM 表 `[11,13,12,0]`、PSPSND 2125 段、
  PSPBGM 40 轨、at3tool 可用；`FIN_0` 解析出 cue 1129 `VCE_TOMA_FIN_0`，解码 3.717 s。
- 贴图/粒子：EVT 10 的 2D 特效解析出 GRP#792（TT04/TT05，全程）与 GRP#754（TT02/TT03，5.267–6.999 s）；
  2D 状态/绘制事件各 2 条，绘制事件带 rect/pos/scale（pos=(240,136)）；PTC 粒子 id=916（TT30，0.350 s 起）；
  GRP#792 解码为 128×128 并写出棋盘底预览 PNG。
- 2D 合成（headless，含 Pillow 时）：`fade type2 additive`、`fade type1 alpha`、`EVT10 fade type0/1`、
  `EVT18 fade type2`、`eid10@2.4 bg only (792 invisible)`、`eid10@5.2 fade overlay`、`eid14@1.8 texture drawn`。
另有独立参考渲染器对照：`_research/_cmp2d.py` 输出 `_research/out/cmp_eid*.png`（本地生成，不入库）与平均/超阈值像素差
  （非占位场景平均差 ≤1.2/255：eid14@1.8 s 0.79、eid34@4.6 s 0.62、eid18@6.0 s 0.14）。
- 音频分轨（`build_audio_layout`）：EVT 10 类型轨 `bgm/voice/hit/char/common`、子轨数 `[0,1,2,3,2]`、
  `node_top=230`；EVT 14 `[0,1,2,5,1]` 且角色标签 `♪ 角色 SE·ステイル`；EVT 18 角色 SE 24 条→11 子轨
  （标签含「一方通行」）；EVT 16 类型/子轨 `[0,1,3,1]`（标签 `♪ 角色 SE·神裂`）；另外**对全部 63 个条目**
  逐一校验：763 条音频事件恰好各入一条子轨、各子轨内无时间重叠（`viol=0 seen=763/763`）；
  类型判定样例与 `_is_muted` 类型静音过滤。
- 引擎声像/衰减（`SND_Sub_E500` 模型）：`(vol%,pan%,cue_vol)` → `(引擎音量,声像)` 样例
  `(100,100,127)→(127,64)`、`(80,100,127)→(114,77)`、`(70,20,127)→(57,32)`、`(70,40,127)→(70,45)`、`(100,100,110)→(110,64)`；
  EVT 14 的 15 条 SE + 4 条语音（`SWING_BLOW_A` 增益 0.504、语音声像恒 64、cue 刻度 127）；混音平衡
  `_balance`（1.0/64→(256,256)、1.0/0→(256,0)、1.0/127→(0,256)、0.5/60→(128,120)）。
- 编辑：改 key 时间 → `pack()` → 重新 `parse()` 往返一致 → `rebuild()` 后再解析仍保留修改
  且附加区仍在。
- 同内容变体：原版 EVT.BIN 检出 14 组逐字节相同的成对条目（`[10,11]`、`[12,13]`…`[36,37]`；空条目
  61/62 不入组），EVT 10/11 的 `capture_entry_orig` 相同（164 个 key）；改 EVT 10 的 TT41-K1 后
  `sync_program_keys` 把时间窗镜像到 EVT 11（changed=1），`set_dec` 两个条目并 `rebuild()` 后重载
  两变体都保留修改、附加区仍在。

`--smoke` 会真实建窗口：载入 EVT、从 1.2 s 开始播放 2.6 s（确认语音+SE 两路同时发声）、暂停、
定位到 2.0 s、修改 TT41-K0 为 1.000–4.000 s 并应用（同时验证 EVT 11 变体同步：
`twin_synced: True`、`dirty_entries: [(10, 1), (11, 1)]`）、测试 M 静音与缩放、还原全部
（两变体都还原：`twin_reverted: True`），最后 `SMOKE OK` 退出；
同时打印音频后端（`backend='waveOut mixer'`）、tick 间隔统计（本机实测 avg≈19 ms，目标 16 ms）、
音频分轨布局（本机 EVT 10：`[('bgm',0,0),('voice',4,1),('hit',2,2),('char',5,3),('common',3,2)] node_top=230
overlap_viol=0 seen=14/14`）与按类型静音效果（静音 `♪ 语音` → `active=0 label='发声: —'`，取消 → 恢复 1 路）。

已验证的 GUI 截图见 `docs/gui_main.png`（EVT 14 @1.8 s：2D 贴图旋转/缩放合成、音频轨与静音框、缩放时间线）；
`docs/gui_2d_fade.png`（EVT 18 @6.0 s：黑色剪影模板层 + `type=2` 加色 fade 灰雾）。

---

## 6. 已知限制 / 未实现

- **2D 预览按 `_research/preview2d_spec.md` 实现**：0x0c/0x0d 的 UV/位置/缩放/旋转/颜色/混合
  （`t9=1` alpha、`t9=2` 加色、`t9=0` 覆盖）与 fade（type0/1 alpha、type2 加色）按 TT 顺序合成、最近邻采样；
  GRP#792 rect(32,48,32,16) 内全透明→无可见输出（按原样呈现）、GRP#754 实为 PSC6 模型→占位块、
  部分 UV 越界按裁剪；未模拟粒子（PTC）与 3D 模型渲染。GE 底层细节/未决项见 spec §12、§13；
  对照用参考渲染器 `_research/_p2d_render.py`（本轮修正了它对 fade type2 曾按 alpha 处理的偏差）。
- **BGM**：EVT.BIN 的 63 个条目没有任何 0x13（BGM 指令）；实际战斗/菜单 BGM 由 EBOOT 宿主代码直接
  调用 `SND_PlayBgm_2`（见 `_research/bgm_audit.md`），本工具用「试听宿主 BGM」手动对照。
- **粒子（0x0b）/模型（0x07/0x08）**只解析出 EVS kind8 的 PTC id / kind3 的模型 id 并列出，
  不模拟粒子系统与 3D 模型（详见 `_research/op_spec.md`）。
- **宿主回调（op0x10）**、**相机（0x05/0x06）**、**PWM/轨迹（0x07/0x08/0x10/0x11）**只列事件，不模拟效果。
- **fade 预览**：与 2D 层按 TT 混排；type0/1 真 alpha、type2 加色；`0x0e` 的 4 字节按 `BGRA` 序解释
  （如 `0xFFFFFFFF` = 白、`0x00FFFFFF` = 透明）。无 Pillow 时退回 Tk stipple 近似。
- **音量/声像**：SE 按 EBOOT `SND_Sub_E500` 模型换算（`vol%/pan%` + `cue[+0x0C]` 音量刻度 → 引擎音量/声像 0..127，
  再按线性平衡输出左右通道）；**语音**按 `vol%` 当增益（引擎 `SND_PlayVoice(cue,0,0)` 不传 vol/pan，实际 voice 衰减未建模）；
  引擎 E3E4 同 cue 冷却节流（`cue[+0x0A]` ms）与 3D 声像/距离衰减未模拟；MCI 回退后端只支持整体音量、不支持声像。
- 修改保存写「所有修改过的条目」（含被同步的变体），未改条目复用原始压缩流（保证未修改时字节级一致）；
  保存不会自动回写进镜像，需要自行替换 `EVT.BIN`。
- 同内容变体联动只按「key 时间窗归零后整条 `dec` 相同」识别成对条目（原版即逐字节相同；已改过其中一条
  也能识别），并按相同 TT/key 下标镜像时间窗；若两个变体的实际差异不止时间窗（或结构不同），
  不会归为一组、不保证完全同步（FIN 的 14 对变体实测 key 时间窗之外完全相同，已覆盖）。
- `--selftest` 依赖本机测试用的 EVT.BIN 与资产路径；换机器时请用 `--evt` 与 `资产设置…` 指定。

---

## 7. 数据来源与依据

- 配套 EBOOT 反编译研究笔记 `eboot-re/docs/13_evt_bytecode.md`、`18_evt_deep_dive.md`、`19_shtxps_to_png.md`、
  `docs/evtops.md` 与 `tools/{bytecode,fsys,shtxps,psnd,bgm,tools}.py`（EBOOT 反编译与容器/音视频研究）；
  这些笔记不在本仓库，格式细节摘要已整理进 `_research/*.md`。
- 关键 EBOOT 函数：`EVT_ParseTimelineTrack`（0x08811460）、`EVT_Sub_11F50`（0x08811F50，时间推进）、
  `EVT_Sub_16264`（0x08816264，op0x13/0x14/0x10 分派）、`EvtMapPrg_Sub_15B88`（每帧 delta）、
  `EvtMapPrg__vfunc_8`（0x08961D2C，delta 计算）、`SND_Sub_17EA0`（0x08817EA0，声音调度）、
  `GU_Sub_117F14`（0x08917F14，每帧计时器：1/1920 秒标定）。
- 时间单位标定过程：`step = frame_delta_cs * speed_q7 / 12800`，60fps 稳定下 `step = 32`，
  即 `1 tick = 1/1920 s`；EVT 键边界全部是 32 的倍数/减 1，经 `GU_Sub_117F14` 反编译确认；
  这修正了早先「按毫秒读」的错误结论（见配套笔记 `18_evt_deep_dive.md §12.1`）。

## 8. 研究留档

- `_research/op_spec.md`：24 个 op 的语义/资产映射（EVS[0] 记录表：kind3=模型、kind6=贴图、kind8=PTC 粒子）。
- `_research/audio_spec.md` + `audio_proto.py`：容器/DAT/PSPSND/VAG/BGM 的独立解析与自测（113 项通过）。
- `_research/texture_spec.md` + `texture_proto.py`：GRP/SHTXPS 解析、EVT 2D 特效贴图映射、UV 矩形；
  `texture_proto.py` 已并入主程序为 `evt_grp.py`。
- `_research/bgm_audit.md`：EVT BGM（op0x13）审计——63 条目全量无 0x13，BGM 由宿主/战斗播。
- `_research/preview2d_spec.md` + `_p2d_render.py` + `out/cmp_eid*.png`：2D 合成规格、参考渲染器与逐像素对照。
- `_research/out/`（本地生成，不入库）：派生文本 dump（条目 10/12 解析、`tt_10_12.txt` 时间线摘要、
  `evt_2d_effects.tsv`）与对照图，由研究脚本重新生成。
  游戏资产派生的 wav/at3/png 仅在运行时写到系统临时目录（`%TEMP%/evtstudio_audio`），不入库。
- 研究脚本（`_research/*.py`）中保留了作者开发时的本机资产路径，仅作研究留档，按需自行修改。

## 9. 许可与声明

- 本仓库以 **MIT License** 开源，见 [LICENSE](LICENSE)；Copyright (c) 2026 ArmorXzz。
- 本项目为个人逆向学习 / 研究工具，**与《魔法禁书目录》（とある魔術の禁書目録）的版权方、发行方无任何关联**，亦未获其授权或认可。
- 游戏本体及 `EVT.BIN` / `DAT.BIN` / `PSPSND.BIN` / `PSPBGM.BIN` / `GRP.BIN`、`at3tool.exe` 等均**不包含在本仓库中**，
  版权归各自权利人所有；请使用自备的正版游戏文件，仅限个人学习研究，不要用于商业用途或再分发游戏资产。
- `docs/` 中的界面截图仅用于展示工具；`_research/out/` 的派生数据不入库。
