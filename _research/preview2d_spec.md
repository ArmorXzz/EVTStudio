# EVT 2D 特效（op 0x0c / 0x0d / 0x0e）预览语义规范

> 目的：让 Python/Tk EVT 预览器给出**正确、符合预期**的 2D 层合成（纹理、UV、变换、alpha/混合、fade）。
> 证据来源：`eboot-re` 反编译 C / asm + EVT.BIN 实测 + GRP.BIN 实测。所有脚本在 `_research/`（前缀 `_p2d_`），产物在 `_research/out/`。
> 复现：`C:\Program Files\Python313\python.exe _research\_p2d_render.py`（只读导入 `evt_format/evt_timeline/evt_grp`，不改工具文件）。

---

## 0. CONFLICT / 必须修正的点（与 `texture_spec.md` 或"当前实现"不一致）

按重要性排序。标 **[CONFLICT]** 的会直接导致画面错误。

### C1. **[CONFLICT] op0x0d 的 pos/angle/scale/color 来自 `node.blob`（节点级 28 字节），不是 `key.data+4`**
- 运行时：asm `088169c4: lw s6,0xc(s0)`（取 node+0xc = blob 指针）→ `08817598: EVT_Sub_12238(sp+0x30, u16(s6+0), s6+4, 1)`。`08816264_EVT_Sub_16264.c:714-819` 的 `psVar28` 即 blob。
- blob 布局（实测 flags 恒 `0x1212`）：`+0 u16 flags | +2 u16 0x0000 | +4 f32 x | +8 f32 y | +12 f32 angle | +16 f32 sx | +20 f32 sy | +24..27 4B color`。
- **`key.data` 里 op0x0d 记录不是参数**：它是 `[t0, t1, 0xffffff00, 0x00000100, 0x1212, ...]` + 一份内联副本（len 76/100），按 key.data+4 解会得到 `pos=(-1,-1)/scale=1/color=0xff0000ff` 之类垃圾。`_research/_p2d_probe.py` 旧脚本就是这么解的，**旧 `out/p2d_layers.json` 的 pos/scale/color 全错**；已由 `_p2d_render.py` 重算覆盖。
- 当前 `evt_timeline.py:288-306` 已用 `ev.node.blob`（正确）。若 lead 的 Tk 预览直接读 `e.fx["pos"]/["angle"]/["scale"]/["color"]` 即正确；**不要**改回 key.data 偏移，也**不要**把 op0x0d 的 key.data 当参数。

### C2. **[CONFLICT] GRP[792] 不产生任何可见像素 —— 不是"全屏 25% 黑遮罩"**
- 792 是 128×128 T4 贴图，非透明包围盒 `(1,0)-(127,42)`（nz=3375/16384）；其 rect `(32,48,32,16)` 内 **alpha 全 0**（0 个非透明 texel）→ 采样结果 alpha=0 → 混合结果 = 目标色不变。
- 所以 eid 10–37 里"792 层"在运行时**什么都不画**。若预览把它按 128×128 全图 / 全屏 25% 黑遮罩画，是错的。
- 对应地：`texture_spec.md §8` 里"792 行为待定/全屏暗化"应改为"采样区全透明 → 无可见输出（数据漂移或整层失效）"。
- 792 的 quad 几何（供调试标注用）：pos=(240,136), scale=(16,18), angle=0, st8=1 → rect(32,48,32,16) × 16/18 居中 → 屏幕 `(-16,-8)-(496,280)`（覆盖整屏；即"原本想做全屏"的量级）。

### C3. **[CONFLICT] GRP[754] 不是贴图（PSC6 模型）；预览应跳过/占位，不要解码、不要用 753 顶替**
- 见 §5。texture_spec"754 被 113 次当作 type6 引用"结论不变；但运行时该 GRP 项不是 SHTXPS → 无有效图像；画出来是畸形 quad（fmt=0/乱 dims），不可复现也不该复现。

### C4. **[CONFLICT] 时间点：541 不在 eid14@3.3s，891 不在 eid34@9.0s**
时间单位 = tick，`1 s = 1920 tick`（`evt_timeline.UNITS_PER_SEC`，key 的 t0/t1 都是 32 的倍数或 32k−1）。
- **eid14 的 541 窗口 = `[3200,3775]` = 1.667–1.973 s**（不是 3.3s）。t=3.3s 时 eid14 只有 792（不可见）→ 期望画面 = 背景原样。要验证 541 请用 **t≈1.75–1.90 s**（已渲染 `out/p2d_eid14_t1.7.png`、`p2d_eid14_t1.8.png`）。
- **eid34 的 891 窗口 = `[8640,9087]` = 4.50–4.73 s 与 `[11008,11455]` = 5.73–5.97 s**。t=9.0s 时仅 792 + 754（754 key24 `[17280,19199]`=9.00–10.00s 恰好 ON）。要验证 891 请用 **t≈4.6s**（`out/p2d_eid34_t4.6.png`）。
- eid12 的 754 窗口 = `[1.00,2.93]s`（k0）、`[9.98,10.65]s`…；t=3.0s 时无 754（只有不可见 792）。
- eid18 的 17 层 = `tt49 [4.30,8.53]s`、`tt47 [5.03,8.53]s`…（t=14.5s 时没有 17 层）；t=14.5s = 792 + 白 fade `0x00FFFFFF→0xFFFFFFFF`（ratio 0.5 → A=0x80）。
- eid38@5.0s：3 个 754（tt9/11/13，`[9600,10111]`=5.00–5.27s）；无 792、无 fade。

### C5. **[CONFLICT] GRP[17] 的 tint 是黑色 `(0,0,0,255)` —— 17 层是黑色剪影，不是彩色角色贴图**
- eid18 的 17 层 blob color = `00 00 00 ff` → RGB=0 → 采样色被乘成黑；alpha 由 T8 贴图 alpha 决定、tint alpha=1.0 → 画出来是**半透明黑色剪影切片**（配合 tt9 的加色灰雾 + 白 fade）。当前若按白/彩色 tint 画需要改。
- 17 的 rect 全为 `(0,0,256,64)`，但 17 贴图 512×512（T8，alpha 包围盒 `(8,0)-(511,463)`）→ rect 合法（只取左上 256×64 的 alpha 形状）。"17 的 rect 是否漂移"：无法从数据判定意图，但按运行时公式（rect 直接作 UV）它合法且会采样到有效 alpha，**按 rect 画即可**。
- 17 各层：st8=1（以 rect 中心为锚点）；pos/angle/scale 见 `out/p2d_layers.json`（如 tt49 pos=(570,0) ang=4.014(230°) scale=(3.00,2.60)，tt47 pos=(60,-120) ang=5.149(295°) s=(2.80,2.30)，tt45 pos=(500,290) ang=2.793(160°) s=(2.80,1.80) 等）。

### C6. **[CONFLICT-ish] 旋转是"正角 = 屏幕逆时针"，且 angle 单位 = 弧度**
- 公式（来自 op0x0d asm）：`x' = px + cos(θ)*Lx + sin(θ)*Ly`，`y' = py − sin(θ)*Lx + cos(θ)*Ly`（θ=angle，弧度；屏幕 y 向下）。
- 即正角在屏幕上**逆时针**转（局部 +x 轴指向 `(cosθ, −sinθ)`）。若当前实现用了常见屏幕"顺时针/`x'=px+cos*Lx−sin*Ly`"公式，需翻正负号。
- 数据角度为弧度（0.0873=5°、0.5236=30°、1.0472=60°、1.5708=90°、2.793=160°、5.149=295°…）；`vcst` 常数虽标 `vcst_s(S001,2/π)`，但乘数必须取 **1.0**（否则 1.5708 不会是 90° 设计值）。置信：高（数据）/ 中高（vcst 注释存疑，按数据为准）。
- 角度 = 0 时：x'=px+Lx, y'=py+Ly（纯平移）。

### C7. [弱] 色序全局 R↔B 二义（低置信，默认沿用 texture_spec 的 RGBA/ARGB 即可）
见 §9.3。两种读法各自自洽（整套颜色同时 R↔B 互换），只影响 891/754 色调与 fade 色相，不影响布局/alpha。默认保持 `RGBA`/`ARGB`。

### C8. [提示] 层叠顺序：默认"TT 顺序，后出现者在上"；队列证据可能相反（见 §8）
只在多层重叠时可见差异（eid18 的 17 层 vs 加色 fade；eid6 等）。建议做成开关。

### C9. [提示] 存在**无贴图 2D 层**（EVS 不为 kind6，共 56 个 0x0d key，如 eid6）
这类层没有贴图，用 blob color 画**纯色 quad**（rect 取 script 帧表，如 eid6 tt10 `(0,0,512,512)` 灰 128/255、pos=(-160,-72)、st8=0、type=1；tt12 `(0,0,128,272)` 白 @(96,136) scale=(1.25,1.0) st8=1；tt14 `(0,0,480,48)` 白 @(240,208) st8=1）。预览必须支持纯色层，不能只处理有 GRP 的层。

---

## 1. 结论速查（TL;DR）

| 问题 | 结论 | 置信 |
|---|---|---|
| op0x0c 状态何时生效 | 按 key 的 `[t0,t1]` 窗口（`t0<=t<=t1`）写全局 state；本游戏每个 0x0c 单 key 单帧 | 高 |
| 0x0c 的 `frame` 来源 | `u8(key.data+10)`；rect = `script+0x0a+8*frame`（4×s16 u,v,w,h）；本游戏恒 frame=0 → rect 恒定 per script | 高（数据）/ 中（字段语义） |
| 0x0c 动画（cursor/hold） | 帧链记录 `+2==0xFF` 哨兵 → 不推进；cursor 恒 0；**不会**随窗口推进 | 中高 |
| op0x0d 参数 | **node.blob**：pos@4,8；angle@12；scale@16,20；color RGBA bytes@24..27 | 高 |
| 绘制矩形 | 来自 0x0c 的 script 帧表（同一 script 配对）；rect 永不被 blob 覆盖 | 高 |
| st8 语义 | `0` → 原点 = rect 左上角（pos = 左上角屏幕坐标）；`1` → 原点 = rect 中心（pos = 中心屏幕坐标） | 高 |
| 旋转 | 弧度；`x'=px+cos*Lx+sin*Ly; y'=py−sin*Lx+cos*Ly`（正=逆时针） | 中高 |
| 混合 | type0/type1/type4? 见 §8；实测 0x0d 只出现 type 0/1/2（+纯色层 type1）→ `t9=0` 不混合/覆盖、`t9=1` alpha、`t9=2` 加色 | 中 |
| alpha | 有效 alpha = `color[3]/255 × texA`（0x0e 的 A 字节同理）；中间队列 alpha 0..0x80 | 中高 |
| 754 | 非贴图，PSC6 模型；运行时注册畸形 page，会画畸形 quad；预览=占位/跳过 | 高 |
| 792 | SHTXPS，但 rect (32,48,32,16) 全透明 → 无可见像素 | 高 |
| 541 | 有效：rect (1,1,44,62)，pos=(250,150)，θ=60° CCW，scale=5，白、alpha 混合；窗口 [1.67,1.97]s | 高（几何/内容） |
| 891 | 有效：rect (1,1,62,62)，pos=(270,220)，θ=0，scale=15，tint RGBA(16,32,255,255)，**加色**；窗口 4.50–4.73s、5.73–5.97s | 高 |
| 层顺序 | 同一 list/layer 0x441；默认按 TT 升序（后画在上）；LIFO 反序可能 | 中 / 中低 |
| 2D 层 vs 场景 | 2D 全部走 UI 队列 layer 0x441，画在 3D 场景之上；fade 也在同一队列 | 中高 |
| fade | 逐字节线性插值（含 A）；type0/type1 = 普通 alpha 叠加，type2 = 加色；type3 未使用（全 EVT 0 次） | 中 |

---

## 2. op0x0c 运行时状态（问题 1）

证据：`08816264_EVT_Sub_16264.c` 的 op0x0c 处理器（同文件, 位于 op0x0d 段之前）；`evt_timeline.py:117-140 _tex2d_state` 与实机字段一致。

1. **窗口**：0x0c 的 key 数据 `[t0,t1,...]`；`t0 <= t <= t1` 时写状态。本游戏 0x0c 每个节点 1 个 key（eid 18 有 1 个、eid 12 有 3 个 k0/k1/k2 对应不同时间段，各 key 独立 rect）。
2. **写进 state 的内容**：
   - `script` 由 `node.script` 指定；`st8 = s16(script+8)`；
   - `frame = key.data[10]`（本游戏恒 0）；`t9 = key.data[9]`；`tile_hi = key.data[11]`；
   - `rect = (s16(script+0x0a+8*frame), +2, +4, +6)` = `(u,v,w,h)`；
   - 颜色/其他（0x0c 也写 state+0xac 颜色；0x0d 绘制前用自己 blob field4 覆盖之，故 2D 绘制色以 0x0d blob 为准）。
3. **帧动画（cursor/hold）**：0x0c 的 key 数据里含帧记录链；每帧记录 4 字节（`+0 hold`，`+2` 哨兵标志）；hold 单位 = `hold<<5` tick（1 帧 = 32 tick = 1/60s）。所有本游戏 0x0c key 的下一帧记录 `+2 == 0xFF` → **终止哨兵，cursor 不推进**，frame 恒为 0。结论：**frame 只取 key 字段（0），rect 恒定 per script**；不存在"窗口内自动翻帧"的情况。
   - 万一未来数据出现多帧：按 `0x0c` 的 cursor（从 0 起）在 elapsed ≥ `rec[cursor+1].+0 << 5` 时推进 cursor，帧号取对应记录，rect 随之切换；预览可先按"单帧 + rect 取 frame=0"实现。
4. **脚本与 rect 的实测表**（与 texture_spec §8 一致，本次复核）：754 相关 script rect = `(97,1,30,30)`（eid10/12/14/18/34）、`(96,96,32,32)`/`(4,16,24,32)`/`(0,4,8,8)`→eid38 第三层 k0 为 `(0,4,8,8)`、k1 为 `(8,4,8,8)`；792 = `(32,48,32,16)`；17 = `(0,0,256,64)`；541 = `(1,1,44,62)`；891 = `(1,1,62,62)`；14 = `(0,0,256,64)`（eid6–9；eid8/9 用 `(0,64,256,64)` 越界）。
5. **`type`（key.data+9）/ `tile_hi`（+11）/ `tile` 的绘制作用**：
   - `type` → prim：`0→0x1a0, 1→0x1a1, 2→0x1a2, 3→0x1a4`（`08816264_EVT_Sub_16264.c:749-758`）；prim 的 bit0/1/2 由 `Shade_Sub_11B0EC` 分类为 shade 1/2/3，否则 shade4 → 选混合方式（§8）。0x0d 实测 type 只有 0/1/2；0x0c 的 type 不直接用于绘制。
   - `tile = page_idx + tile_hi*0x100`（`local_d2`；EVS 槽表 `state+0x10+8*slot` 的 tile_hi 与 `state+0x0e+8*slot` 的 page_idx 拼成）。本游戏 EVT 的 0x0c/0x0d 抽查 `tile_hi=0`，每张 SHTXPS 单页 → 预览 **忽略 tile/tile_hi**。
   - EVS 非 kind6（或无 EVS）→ `tile = -1` → 无贴图纯色 quad（C9）。

---

## 3. op0x0d 绘制参数与数学（问题 1 / 4）

### 3.1 blob 布局（28B，实测）
```
+0  u16 0x1212   (flags；EVT_Sub_12238: bits 0x2→field1=2×f32; 0x10→field2=1×f32; 0x200→field3=2×f32; 0x1000→field4=4B)
+2  u16 0x0000
+4  f32 x        pos.x
+8  f32 y        pos.y
+12 f32 angle    弧度
+16 f32 sx       scale.x
+20 f32 sy       scale.y
+24 u8  c0       color 第0字节 → 位16..23  (RGBA 读法 = R；GE 直通读法 = B)
+25 u8  c1       → 位8..15  (G)
+26 u8  c2       → 位0..7   (B / R)
+27 u8  c3       = alpha
```
写 state（asm 088175a8-08817668 / decomp 719-739）：
`state+0x94=pos.x; +0x98=pos.y; +0x9c=angle; +0xa0=sx; +0xa4=sy; +0xac = (A*0x80/0xff)<<24 | (c0*0x80/0xff)<<16 | (c1*0x80/0xff)<<8 | (c2*0x80/0xff)`。
→ RGB 与 A 都按 `x*0x80/0xff` 归一化到 GE 的 0..0x80（0x80=满值，见 §8.3）。

### 3.2 几何（`08816264_EVT_Sub_16264.c:759-810` + asm）
设 `rect=(u,v,w,h)`，`st8∈{0,1}`，`c0 = (w>>1) if st8 else 0`，`c2 = (h>>1) if st8 else 0`：
```
局部四角（相对 anchor）:
  TL = (-c0*sx,        -c2*sy)         uv = (u,   v)
  BL = (-c0*sx,        (h-c2)*sy)      uv = (u,   v+h)
  BR = ((w-c0)*sx,     (h-c2)*sy)      uv = (u+w, v+h)
  TR = ((w-c0)*sx,     -c2*sy)         uv = (u+w, v)
屏幕坐标（θ 弧度）:
  x' = px + cosθ*Lx + sinθ*Ly
  y' = py − sinθ*Lx + cosθ*Ly      # 正 θ = 逆时针（屏幕 y 向下）
```
- 顶点取整：`+0.5` 截断（round）；UV 写 GE 时 `<<4`（固定点，不影响预览）。
- `Chara_Sub_14F704` = vabs（等价恒等）；`Chara_Sub_14FBA4` = vsin；`Chara_Sub_14F9DC` = vcos（文件 `0894f704/0894fba4/0894f9dc`）。
- 采样：UV 直接以 texel 为单位（rect 即像素矩形，不归一化），贴图 128×128/256×64/512×512；越界按 clamp（GE 默认 wrap/clamp 由 TEXWRAP 设，预览用 clamp 即可：eid14 的 14 层 eid8/9 rect `(0,64,256,64)` 在 256×64 图上采到 alpha=0 的下边界 → 无像素，与 clamp 结果一致）。
- 文本/标注：`out/` 里 754 画品红虚线框（占位）、792 画青色虚线框（仅标注其范围；实际运行时不可见）。

### 3.3 alpha 与色调节
- 有效 alpha `a = (color[3]/255) × texAlpha`；颜色 = `texRGB × tintRGB`（逐通道 0..1）。
- 队列把 alpha 存 0..0x80，顶点构建时再映射到 GE 0..0xff（`UI_Sub_11B120`: `jal 0x08920398(color0)` → `sw v0,0x8(vertex)`；该 helper 未反编译，但端点 0x80↔1.0 由 `11B9A4` 的 "alpha>0x80 钳到 0x80" 与 `A*0x80/0xff` 推定）。**净效果 = A/255**；误差 ≤0.4%。置信：中高。

---

## 4. 图层/队列/顺序（问题 4 / 5）

### 4.1 队列模型
- 所有 EVT 2D 绘制经 `UI_Sub_11B9A4` 入队；`UI_Sub_11AFD4(layer=P+8, prim=P+4, …)` 决定 list 与 depth：对 prim 0x1a0–0x1a4（均含位 0x20，layer=0x441≥4）→ **`list = 0x441`**，depth = `min(UI_Sub_10473C(),0.9999)*K + 100000`。
- `layer` 值：`prog+8`（= `state+0x248`）；`EvtMapPrg_Sub_14F94` 把 EVT 程序的 layer 设为 **0x441**（所有 EVT 程序相同）。即 EVT 的 2D 层全部在同一个 bucket，没有按层号排序的机制。
- 入队记录结构（`UI_Sub_117A2C`，记录 `R` 首字段 0x80019f）：`+0 0x80019f | +4 u16 tile | +6 0 | +8 u16 prim | +0xa u8 shadeClass | +0x10 4×顶点{u,v,color,x,y,z}`；`UI_Sub_11B120` 填 4 角（prim&0x80 已置；UV 四角；prim&0x200 清 → 单色；坐标直接给）。
- 最终 GE 包：`P+0 u32 color0 | P+4 u16 prim | P+6 u16 tile | P+8 u16 list | P+0xc f32 depth | P+0x10 4×{u16 x,u16 y} | P+0x20 4×{u16 u,u16 v}(<<4) | P+0x30 4×u32 顶点色`。
- `PSP_GuFinishCheck` 按 `[0,8) → [8,0x440) → [0x440,0x460)` 分批 flush → EVT 的 0x441 在最后一批，即 **2D 层画在其它 UI（layer<0x440）与 3D 场景之后**（预览：2D 叠在场景/背景上；fade 也在这层）。

### 4.2 同一 bucket 内的相对顺序
- 同一 bucket 是链表；`UI_Sub_117A2C` 按链表头→尾发射。入队若为头插（LIFO），则**后入队者先画 → 先出现（TT 小）的层反而压在上面**；若为尾插/倒序发射则 TT 升序（后出现在上）。
- 目前证据不足以 100% 定论（asm 里链表插入/遍历方向没能完全钉死）。**建议默认：TT 升序（后出现者在上面）**；提供开关，只有在多层重叠且非平凡 alpha 时才有差别。
- 受影响的具体场景：
  - eid18 @6.0s：fade(tt9, 加色灰) vs 17 层(tt45/47/49, 黑色剪影)：TT 顺序 = 先加色雾后剪影（剪影在雾上）；反序 = 剪影在雾下。
  - eid10@5.5s：754(tt3)/792(tt5) 都不可见 → fade(tt14) 无论顺序都在最上（可见）。
  - eid6：纯色层与 14 层同 bucket，需按 TT。
- 同一节点的多个 key 不会同时激活（窗口互斥）→ 无冲突。

---

## 5. GRP[754] 结论（问题 2）

- 754 文件是 **PSC6 模型**（`EF03_MAELSTROM_M00`，RLE 解压后 1168B 含该名字；"MAELSTROM"=大漩涡/旋风特效模型，非 2D 贴图）。GRP 里 791/793 也是 PSC6。
- `TEX_LoadSHTXPS` → `TEX_SHTXPSParser` 对 754：magic "PSC6" ≠ "SHTX" → `Debug_PrintError`；subtype `0x0102` 既非 "SP" 也非 "PD" → fmt 保持 0；随后按 `u16@6=4`、`s16@8=160` 做 `4*160*4=2560B` 拷贝（良性）；`TEX_Sub_1076B8` 因 magic 不匹配清零 dim 并返回 −1。→ **页面仍被注册**（fmt=0/尺寸乱值），`Tbl_Sub_11A3A0` 仍走 else 分支绑定纹理，`Tbl_Sub_142500` 用畸形 page 画 quad：运行时会画"某种坏纹理的 quad"，不可预测/不可复现。
- 不是版本差异：CN/JP/EN/MOD 共 5 个 GRP.BIN 里 754 都是 PSC6 464B、792 都是 SHTXPS 1712B、753 都是 SHTXPS 1968B。
- 没有发现 kind6 的 id 重映射（`EVT_LoadDatFile` kind6 直接 `TEX_RegistGrpAsset(resolved, 0, 0x8f, 0, 0, 0)`；EVS 记录 id 直接作 GRP 下标，1-based 与否已由 17/792/541/891 等命中验证：**0-based**）。
- **预览结论**：754 层 → 不画图像，画占位框/标注（"GRP#754 非贴图 PSC6 模型，运行时为畸形纹理绘制"），不要把 754 当 SHTXPS 解码，也不要拿相邻的 753（另一张 128×128 T4、nz=5627，与 754 的 rect 是否对应未证实）顶替。
- 754 的 rect 都是 128×128 附近的区域（如 `(97,1,30,30)`、`(96,96,32,32)`、`(4,16,24,32)`、`(0,4,8,8)`）→ 统计上支持"原本是一张 128×128 的贴图图集，后期被 PSC6 替换/数据错位"的猜测；但无法据此还原画面。期望画面：**无 754 图像**。

---

## 6. GRP[792] 结论（问题 3）

- 792 = SHTXPS 128×128 T4（1712B 原始）；alpha 包围盒 `(1,0)-(127,42)`；rect `(32,48,32,16)` 落在 alpha 全 0 区（0 非透明 texel）→ **绘制结果恒为"无变化"**（alpha = 0.25 × 0 = 0）。
- 不是"采样整张 128×128"：运行时 rect 直接从 script 帧表来（frame=0），无其它 UV 约定/页面偏移；`tile_hi=0`；`tile` 单页；没有"UV 单位不同"或"帧号来自 cursor"的机制（frame 恒 0）。
- 颜色 = (0,0,0,64)（黑，A=0x40→约 0.25）——原本意图大概是 25% 暗化 / 或某种"全屏暗角"，但当前贴图 rect 指向透明区 → 整层失效。这是数据漂移，不是引擎行为。
- 对 eid 10–37 的"期望可见结果"：**792 无贡献**；这些 eid 的 2D pass 实际可见内容 = 754 占位（不可复现）+ 其它有效层（541/891/17/14/纯色层）+ fade。即：eid10@2.4s、eid12@3.0s、eid14@3.3s、eid34@9.0s → **只有背景**（无 2D 可见变化）。
- 17 的 rect `(0,0,256,64)`：合法（贴图 512×512），取到左上角 alpha 形状；14 的 `(0,64,256,64)`（eid8/9）越过 64 高 → clamp 到下边界（alpha=0）→ 无像素（与 eid6 的 `(0,0,256,64)` 对比：eid6 有效）。这两条是数据漂移，按公式渲染即可自动得到"无像素"，不必特殊处理。
- 14 的 rect `(0,0,256,64)` 在 256×64 图上合法（bbox `(0,0)-(252,62)` 有 13462 非透明）→ 有效层。

---

## 7. 541 / 891 / 17 验证（"期望画面"实测）

| 层 | eid / 时间 | rect | pos | θ(rad) | scale | st8 | color | blend | 画面 |
|---|---|---|---|---|---|---|---|---|---|
| 541 | eid14 @1.67–1.97s | (1,1,44,62) | (250,150) | 1.0472 (60°) | 5,5 | 1 | (255,255,255,255) | alpha | 220×310 的链状贴图，以 (250,150) 为中心逆时针 60°，屏幕四角 `(61,168),(329,323),(439,132),(171,-23)`，有效像素 66,659；1.7s 时另有白色 alpha fade A≈0x2A（0.16） |
| 891 | eid34 @4.50–4.73s | (1,1,62,62) | (270,220) | 0 | 15,15 | 1 | (16,32,255,255) | **加色** | 62×62×15 = 930×930 全屏覆盖的放射光团；蓝色（RGBA 读法）加色；4.6s 时 fade `0x000046FF→0x8071B8FF` ratio 0.20 → A≈0x1A；4.55s 无 fade |
| 891 | eid34 @5.73–5.97s | 同上 | 同上 | 0 | 15,15 | 1 | 同上 | 加色 | 同第二次爆发 |
| 17 | eid18 @4.30–8.53s | (0,0,256,64) | 见 layers.json | 各层不同 | 各层 | 1 | **(0,0,0,255)** | alpha | **黑色剪影**（T8 alpha 形状）；配合 tt9 加色灰雾（type2，`0x202020` 等）与白 fade |
| 14 | eid6–9 | (0,0,256,64) | 见 layers.json | 各层 | 各层 | 1 | 见 layers.json | alpha | 有效笔刷/遮罩贴图（256×64, nz=13462）；eid8/9 的 rect (0,64,256,64) → 无像素 |
| 纯色 | eid6 tt10/12/14 等 | 见 C9 | — | 0 | — | 0/1 | 灰128 / 白 | alpha | 纯色矩形 quad（无贴图） |

已渲染验证图（`_research/out/`）：
- `p2d_eid14_t1.7.png`、`p2d_eid14_t1.8.png`（541 旋转 + 白 fade）
- `p2d_eid34_t4.6.png`、`p2d_eid34_t4.55.png`（891 加色 + 蓝 fade）
- `p2d_eid18_t6.0.png`（17 黑色剪影×3 + 加色灰雾 0x5F202020 + 792 标注框）、`p2d_eid18_t5.0.png`
- `p2d_eid10_t5.2.png`（白 alpha fade 0x40FFFFFF = 25% 白）、`p2d_eid12_t1.5.png`（754 占位 + 792 标注）
- `p2d_eid38_t0.2.png`（3×754 占位）
- 七份指定时间点：`p2d_eid10_t2.4.png`、`p2d_eid10_t5.5.png`、`p2d_eid12_t3.0.png`、`p2d_eid14_t3.3.png`、`p2d_eid18_t14.5.png`、`p2d_eid34_t9.0.png`、`p2d_eid38_t5.0.png`
- 数据：`out/p2d_layers.json`（`_p2d_render.py` 输出；含每层 rid/rect/pos/angle/scale/color/st8/t9、fade 的 from/to/ratio/interp、以及 `info` 文本）。

---

## 8. 混合模式（证据与保留）

### 8.1 已知证据
- `Tbl_Sub_14350C` 发 GE `0xDF` BLENDMODE：`0xDF000000 | op<<8 | b<<4 | a`，配 E0/E1 = fixA/fixB。全二进制只有 1 处 `0xDF` 常量（在 014 相关函数），说明 2D 混合是统一表驱动。
- `Tbl_214E04` 是回调表（依据/类型索引）；相关回调：`Callback_4`（`PSP_Sub_142210(0,0,9); Tbl_Sub_142E98(1,1)`）、`Callback_6/7`（`PSP_Sub_142210(5); (9)`）、`Callback_14`（`(2); (0x11)`）、`Callback_15`（`(3)`）、`Callback_16`（`(1)`）等——都是 GE enable/disable 类操作，完整 blend 参数位于其上游（未完全定位到 `Tbl_Sub_14350C` 的调用点）。
- 之前对 `Tbl_214E04` 的解读（"type1→(a=6,b=7)，type2→(a=6,b=10) fixB=white，type4→(a=10 fixA=0,b=1)，type0/4 关闭 ALPHABLEND"）方向可用（`6`≈SRC_ALPHA、`7`≈1−SRC_ALPHA、`10`=FIX、`1`≈ONE），但**未最终定论**。

### 8.2 预览采用的行为（由数据反推，最自洽）
- `t9=1`（prim 0x1a1）：**普通 alpha 混合** `out = src*a + dst*(1-a)`，`a = tintA * texA`。
- `t9=2`（prim 0x1a2，仅 891/加色 fade）：**加色** `out = dst + src*a`（clamp 255）。
- `t9=0`（prim 0x1a0）：不混合/覆盖（`out = src`）——EVT 2D 数据中 t9=0 只出现在 `t9=0` 的纯色/无贴图层（如 eid6 tt10）与 0x0e type0 fade；**0x0e type0 实际表现为 alpha 混合**（见 §9.2），所以若 0x0d 也出现 t9=0 的带贴图层，建议同样按 alpha 混合处理。
- `t9=3`（prim 0x1a4）：未在 EVT 0x0d 数据中出现；按"乘/特殊混合"处理或直接 alpha。
- 置信：中（行为方向确定；factor 编号映射未 100% 钉死）。

### 8.3 alpha 范围
- 中间队列/顶点色 alpha 空间是 0..0x80（`A*0x80/0xff`，且 `11B9A4` 把 >0x80 钳到 0x80）；顶点构建时扩展回 0..0xff（`0x08920398`，未反编译）。**净有效 alpha = A/255**（已用于渲染公式：fade/eid10 k1 0xC0→0.75、eid18 0x80→0.5 等）。
- 若发现实机比我们暗/透明，唯一需检查的是 `0x08920398` 是否 `<<1`；改一处 `tint_a = A/128` 即可验证。

---

## 9. op0x0e 全屏 fade（问题 4 / 5）

### 9.1 解析
- key 数据：`t0=u32@0, t1=u32@4, from=u32@8, to=u32@12, type=u8@16`（len≥16；`evt_timeline.py` 的 `ev.fade` 也有 from/to）。
- `EVT_Sub_136A8`：逐字节线性插值（含 A 字节）：`c = c0 + (c1-c0)*ratio`，`ratio=(t-t0)/(t1-t0)`。
- 颜色字节：`local_98 = rgb24 | ((A*0x80/0xff)<<24)`；全屏 quad `(0,0)-(480,272)`；tile=−1。
- type → prim：`0→0x20, 1→0x21, 2→0x22, 3→0x24`。全 EVT fade 统计：**type0=168, type1=216, type2=18, type3=0**。
- 所有 fade key 都是全屏、无贴图；窗口按 t0/t1（可能跨多个连续 key 拼接成一条序列）。

### 9.2 混合语义（由序列连续性反推）
- **type0 与 type1 = 普通 alpha 叠加**（`out = dst*(1-a) + RGB*a`，`a=A/255`）：
  - eid10 的 k1..k7 组成**一条连续的颜色/alpha 轨迹**，却在 type0/type1 间切换（k1–k3 type0：`00FFFFFF→C0FFFFFF→C0C0A0FF→C0FFFFFF`；k4–k6 type1：`C0FFFFFF→40C0A0FF→20C0A0FF→A0FFFFFF`；k7 type0：`A0FFFFFF→00FFFFFF`）——相邻 key 的端点字节精确相接 → type0/type1 在视觉上必须等价，故都按 alpha 叠加。
  - eid38 起始 `FF000000→00000000`（黑→透明）只有 alpha 叠加能实现"从黑淡入"；若 type0 是"不混合/覆盖"则整段黑屏、无法淡入。
  - 另：type0 的 RGB 只会是黑/白（或极少数），type1 全是彩色的；eid18 type0 `00FFFFFF→FFFFFFFF` 是"白色淡入"。可能 type0/type1 只是 blend factor 写法不同（如 prim 0x20 vs 0x21），视觉同为 alpha 叠加；无法排除 type0 实为加色，但"从黑淡入"排除了加色与覆盖。
- **type2 = 加色**：`out = dst + RGB*a`；eid18 k4–k11 `00202020→20202020→…→70202020`（灰雾渐亮）、k17 `80404040`（暖灰）→ 与 891 的加色一致。
- type3 未使用。
- 置信：type2 高；type0/type1 = alpha 叠加 中高（序列连续性 + 从黑淡入两条独立证据）。

### 9.3 颜色字节序（C7，低置信，默认 RGBA/ARGB）
- 0x0d field4（4 字节）与 0x0e fade 词共用同一 GE 颜色语义；若按 "GE 0xAABBGGRR（低字节 R）" 读，则 field4 应为 `(B,G,R,A)`，fade 词 `0x8071B8FF` = 金橙 (255,184,113)、891 = 暖橙红 (255,32,16)、754 = 淡黄；若按 RGBA/ARGB 读：891 = 蓝 (16,32,255)、fade = 浅蓝 (113,184,255)、754 = 淡青。**两套读法各自自洽**（整组颜色同时 R↔B 互换），仅影响色相、不影响布局/alpha。当前 `evt_timeline.py` 按 RGBA/ARGB → 预览保持该约定；若实机截图显示 891 是暖色/橙红，则把 `color` 读法与 `word_argb` 一起换成 ABGR/BGRA 即可。

---

## 10. 指定时间点的期望合成（问题 5）

判定规则：`t_tick = round(sec*1920)`；0x0c/0x0d/0x0e 的 key 满足 `t0<=t<=t1` 才生效；按 TT 顺序合成（后出现在上；2D 全部在场景/背景之上）。

| eid@t | 活跃 2D 层（TT 序） | 期望可见结果 |
|---|---|---|
| **10 @2.4s** | 792(tt5, no key) | 仅 792（采样透明）→ **无 2D 变化**，背景原样 |
| **10 @5.5s** | 754(tt3, [5.27,7.00]s) → 792(tt5) → fade(tt14, k4 [5.43,5.70]s, type1) | 754 占位（无图）；792 无；**fade = 0xC0FFFFFF→0x40C0A0FF @ratio 0.2505 → interp 0xA0EFE7FF = RGB(239,231,255), A=160(0.63) → 全屏 63% 淡紫白叠加**。画面 ≈ 背景被淡紫白洗亮 63%。（无 754 时看不到"漩涡"） |
| **12 @3.0s** | 792(tt4) only | 754 窗口 [1.00,2.93]s 已结束、[9.98,10.65]s 未到；fade k2 [2.40,2.57]s 已结束、k3 [3.30,3.47]s 未到 → **无 2D 变化** |
| **14 @3.3s** | 792(tt4) only | 541 窗口是 [1.67,1.97]s，不在 3.3s；754 窗口 [5.73,7.23]s 等 → **无 2D 变化**（要 541 请看 1.7–1.9s：链状贴图 220×310 逆时针 60° 居中，另加白 fade） |
| **18 @14.5s** | 792(tt5) → fade(tt9, k22 [14.00,15.00]s, type0) | 792 无；**fade 0x00FFFFFF→0xFFFFFFFF @ratio 0.5 → 0x80FFFFFF = 白 A=128(0.50) → 全屏 50% 白叠加**（白闪淡入中段） |
| **34 @9.0s** | 754(tt2, k24 [9.00,10.00]s, rect (97,1,30,30)) → 792(tt4) | 754 占位；792 无；**无 fade**（附近 fade 在 7.53–7.70s / 12.87–13.03s）；→ 无可见 2D 变化 |
| **38 @5.0s** | 754(tt9, [5.00,5.27]s) → 754(tt11, [5.00,5.27]s) → 754(tt13, [5.00,5.27]s) | 三层都是 754 占位；无 792；无 fade → 无可见 2D 变化（与实机可能有畸形纹理 quad 的差异，预览不复现） |
| （补充）18 @6.0s | 792(tt5) → fade(tt9 k11 type2 加色) → 17(tt45,tt47,tt49) | 加色灰雾 `0x5F202020`（R=G=B=32, a=0.37 → 加 12 灰）+ 3 个黑色剪影（tint 黑、alpha 来自 T8 形状） |
| （补充）14 @1.8s | 792(tt4) → 541(tt47, [1.67,1.97]s) → fade(tt7) | 链状 541 贴图（220×310，逆时针 60°，中心 (250,150)）+ 白 fade（1.67–1.72s 为 A=0x80→0，1.8s 已过；见 json） |
| （补充）34 @4.6s | 792(tt4) → 891(tt6, [4.50,4.73]s) → fade(tt9 k3 [4.57,4.73]s type1) | 891 蓝色加色光团（930×930 覆盖全屏）+ 蓝 fade `0x1A175DFF`（a≈0.10） |
| （补充）38 @0.2s | 754 tt9/11/13 only | 占位（无 fade） |
| （补充）12 @1.5s | 754(tt2, [1.00,2.93]s) → 792(tt4) | 754 占位 + 792 无 |

注：`eid10@5.5` 的 fade 端点/窗口以 `out/p2d_layers.json` 的实测为准（窗口 [10432,10943] tick）。

---

## 11. 预览实现配方（问题 6，可直接照写）

```python
# t = round(sec * 1920)
# 1) 收集事件：extract_events(prog) 后 events_active(evs, t)；0x0c/0x0d/0x0e 都按 key 窗口。
#    op0x0d 的 pos/angle/scale/color 取 ev.node.blob（见 C1）；rect/st8/t9 取同 script 的 0x0c 状态
#    （evt_timeline.extract_events 已做好配对；没有 0x0c 时用 0x0d 自己 script 的帧表）。
# 2) 建立 2D 事件序列：[(tt, 'layer', draw_event), (tt, 'fade', fade_event)]，按 (tt, kind) 升序。
#    （若确认队列是 LIFO 反序，则改降序——只影响 eid18 等重叠情形。）
# 3) canvas = 背景/场景（480x272 RGB float）
# 4) for each event:
#    ---- 0x0d 层 ----
#    rid  = evs_rec[1] if evs_rec and evs_rec[0]==6 else None
#    if rid is None:            # 无贴图纯色层（C9）
#        draw_color_quad(rect, st8, pos, angle, scale, r,g,b,a=color[3]/255, blend=t9)
#    elif GRP.kind(rid) != 'SHTXPS':   # 754 等：占位
#        draw_placeholder_outline(rect, st8, pos, angle, scale); continue
#    else:
#        tex = GRP.decode(rid)          # w,h,rgba
#        draw_textured_quad(tex, rect, st8, pos, angle, scale,
#                           tint=color.rgb/255, tint_a=color[3]/255,
#                           blend=t9)    # 0:覆盖 1:alpha 2:additive
#    ---- 0x0e fade ----
#    ratio = (t-t0)/(t1-t0); w = lerp_bytes(from, to, ratio)   # ARGB
#    a = ((w>>24)&255)/255; rgb = ((w>>16)&255,(w>>8)&255,w&255)
#    canvas = canvas*(1-a) + rgb*a        # type 0/1
#    # type2: canvas = min(255, canvas + rgb*a)
#    # type3: 未用

def draw_textured_quad(tex, rect, st8, pos, angle, scale, tint, tint_a, blend):
    u0,v0,w,h = rect; px,py = pos; sx,sy = scale
    c0 = (w>>1) if st8 else 0; c2 = (h>>1) if st8 else 0
    ca, sa = cos(angle), sin(angle)
    for each dst pixel (X,Y) in bbox(quad corners):
        dx, dy = X-px, Y-py
        Lx =  ca*dx - sa*dy          # inverse of  [ca  sa; -sa ca]
        Ly =  sa*dx + ca*dy
        lx, ly = Lx/sx + c0, Ly/sy + c2
        if not (0 <= lx <= w and 0 <= ly <= h): continue
        # 采样（clamp 到贴图；rect 越界自然落到边界/透明）
        tx = clamp(int(u0+lx), 0, tex.w-1); ty = clamp(int(v0+ly), 0, tex.h-1)
        r,g,b,ta = tex[ty][tx] * tint  (RGB 乘 tint；ta 乘 tint_a)
        a = ta * tint_a
        if blend == 2:  dst += rgb * a
        elif blend == 0: dst = rgb                # 覆盖
        else:           dst = dst*(1-a) + rgb*a   # alpha
    # 屏幕 bbox 裁剪；正角=逆时针；st8=1 时 pos 是 rect 中心，st8=0 时 pos 是 rect 左上
```

**其余实现要点**
- 2D 合成在场景/背景之上；fade 也是 2D 层（与 0x0d 同序，按 TT）。
- `_research/_p2d_render.py` 是上述公式的可运行参考实现（numpy 逐像素逆变换 + clamp 采样 + 三种混合 + 占位标注；`out/p2d_*.png` 即其输出）。
- 预览 UI 建议：对 754 显示"占位：GRP#754 为 PSC6 模型，非贴图"；对 792 显示"rect 全透明，无可见输出"；对 EVS≠6 的层显示"纯色层"；fade 显示 `ARGB from→to, ratio, interp, type`。
- 若只做"预期画面合成"而不做逐像素：最小实现 = 0x0d 纹理 quad（alpha/additive）+ 纯色 quad + 0x0e fade（alpha 叠加/加色）；754/792 按上面规则跳过并标注。

---

## 12. 仍未知 / 低置信项（务必知晓）

| 项 | 现状 | 置信 | 影响 / 如何验证 |
|---|---|---|---|
| 队列内同 bucket 相对顺序（TT 升序 vs LIFO 反序） | 默认 TT 升序（后出现在上） | 中（默认）/ 中低（队列 LIFO 反序证据） | 仅 eid18 的 17 vs 加色 fade、eid6 纯色层 vs 14 层等重叠场景；实机截帧可判（17 黑剪影是否被灰雾盖住） |
| 0x0d 的 `t9=0`（prim 0x1a0）是否真的"不混合" | 按覆盖；0x0e type0 按 alpha | 中 | 数据里 t9=0 只用于无贴图层；若实机显示为 alpha，统一改 alpha 即可 |
| type0 vs type1 fade 的 blend factor 区别 | 预览同为 alpha 叠加 | 中高 | 若实机 type0 白闪比预览更亮（像加色），检查 `Tbl_Sub_14350C` 调用点与 `Tbl_214E04` 索引 |
| 0x08920398（顶点色构建）是否 ×2 扩展 alpha | 假定扩展（净 alpha=A/255） | 中高 | 若整体比实机透明的，把 `tint_a`/fade `a` 改成 `A/128` 试 |
| 颜色字节序（RGBA/ARGB vs ABGR/BGRA） | 默认 RGBA/ARGB | 低 | 只影响 891/754/541 色相与 fade 色；实机截图看 891 是蓝还是橙红 |
| 0x0c 帧链字段精确布局 / cursor 推进语义 | 数据全单帧（+2=0xFF 哨兵），frame=0 | 中（字段）/ 高（数据结论） | 只在未来多帧数据上有用 |
| 754 原本意图/是否应对应 753 或旧贴图 | 未知；建议占位 | — | 需更早版本数据或模型资源 |
| 792 原意（为何 rect 指到透明区） | 数据漂移；运行时无可见输出 | 高（运行时结果） | — |
| op0x0c/0x0d 的 `tile_hi` 非 0 时行为 | 预览忽略 | 中 | 本游戏全 0 |
| 2D 层是否受 GE 深度测试影响（depth≈100000 区域） | 预览忽略深度，按 TT 顺序 | 中 | 同 bucket 内深度相同（都 ≈ 100000−…），顺序由 list 决定，符合预览做法 |

---

## 13. 证据索引（文件 / 行 / 地址）

**反编译（`D:\DSHWorkplace\eboot-re\decompiled\reloc2\decomp\`）**
- `08816264_EVT_Sub_16264.c:714-819` — op0x0d 处理器（blob→EVT_Sub_12238；state 写入；rect/st8/frame；几何；prim/type；入队；UV<<4）。
- 同文件 op0x0c 处理器（op0x0d 段之前）— 状态写入、帧表、cursor/hold、blob 字段。
- `08812238_EVT_Sub_12238.c` — 字段链解析（flags 位→field1..5；输出指针/计数）。
- `088136a8_EVT_Sub_136A8.c` — fade 逐字节插值。
- `0894f704` / `0894fba4` / `0894f9dc` — vabs / vsin / vcos。
- `Tbl_214E04_Callback_{2,3,4,5,6,7,14,15,16}.c`、`08942210_PSP_Sub_142210.c`、`Tbl_Sub_14350C`（`0894350c`）— GE enable/blend；`Tbl_Sub_11B0EC`；`UI_Sub_11B9A4` / `UI_Sub_11AFD4` / `UI_Sub_117A2C` / `UI_Sub_11B120` / `UI_Sub_11B620`（队列与顶点打包）。
- `TEX_SHTXPSParser`、`TEX_Sub_1076B8`、`0880b584_TEX_RegistGrpAsset.c`、`0880b3c4_TEX_LoadSHTXPS.c`、`EVT_LoadDatFile`（`088157f0`）、`Tbl_Sub_11A3A0`、`Tbl_Sub_142500`、`Tbl_Sub_143058`、`Tbl_Sub_142E98` — 754 失败路径与纹理注册/绘制。
- `EvtMapPrg_Sub_14F94` — layer=0x441；`PSP_GuFinishCheck` — 分层 flush 顺序；`GU_Sub_117F14` — 每帧 32 tick。
- asm（`asm_all.txt`）：`088169c4`（lw s6,0xc(s0)）、`08817598`（EVT_Sub_12238 调用）、`088175a8-08817668`（state 写入）、`0881766c+`（tile/prim）、`0891b29c-0891b2b0`（顶点色 helper 0x08920398）。

**数据/脚本**
- `_research/_p2d_render.py` — 层提取 + 合成渲染（本报告全部数值与 PNG 由它产生）。
- `_research/_p2d_probe.py` — 旧探针（**注意：op0x0d 参数按 key.data+4 解析，已过时，仅供 EVS 清点参考**）。
- `_research/_p2d_ram.py` — 读 RAM 快照（state 结构/常量辅助）。
- `_research/out/p2d_layers.json` — 重算后的层数据（含 7 个指定时间点 + 补充时间点 + info 文本）。
- `_research/out/p2d_*.png` — 渲染验证图（见 §7 列表）。
- 参照：`_research/texture_spec.md §8`、`_research/op_spec.md §0.1/§3`。

**关键实测常量**
- 时间：`1 s = 1920 tick`；`1 帧 = 32 tick`。
- EVT layer = `0x441`；fade type 分布 `{0:168, 1:216, 2:18, 3:0}`；0x0d 无贴图层 56 个（EVS 非 kind6）。
- GRP：17=512×512 T8（alpha bbox (8,0)-(511,463)）；14=256×64 T4（bbox (0,0)-(252,62)）；792=128×128 T4（bbox (1,0)-(127,42)；rect 区全透明）；541=128×128 T4（bbox 满，nz=16239）；891=128×128 T4（bbox 满，nz=8368）；754=PSC6 模型 `EF03_MAELSTROM_M00`；753=128×128 T4（bbox (0,6)-(127,95)，nz=5627）。
