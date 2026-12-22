# EVT 时间轴 op 字段语义与外部资产引用（op_spec）

> 目标数据：`E:\PPSSPP\魔法禁书目录系列\魔法禁书目录[苏帕尔莎汉化组]\UJS00329\UJS00329\PSP_GAME\USRDIR\EVT.BIN`
> （237,568 B，63 条目 0..62，条目 61/62 空；解包副本 `3FileN.bin` 对应 entry N−2）
> 解析：`D:\DSHWorkplace\eboot-re\tools\bytecode.py::EvtEntry`、`fsys.py::Archive`。
> 时间单位 = **1/32 帧 @60Hz → 秒 = 单位 / 1920**。key 的 `t0/t1` 是时间窗（闭区间，单位同）。
> 本文由反编译 C（`D:\DSHWorkplace\eboot-re\decompiled\reloc2\decomp\`）、汇编（`asm_all.txt`）与数据统计交叉验证。**标「未解」的是没有硬证据的推断，不要当成事实使用。**
> 产物目录：`D:\DSHWorkplace\EVTStudio\_research\`（脚本与 `out\` 输出）；未改动 `_research\` 以外任何文件。

---

## 0. 结论速览（TL;DR）

| op | 含义（本数据验证） | 播放/显示所需资产 | 置信度 |
|---|---|---|---|
| 0x07 | PWM 特效（粒子/发光/自发光类动画），EVS 记录 **kind 3** | EVS[0] kind3 记录 → MDL/模型表（`MDL_LoadByKindNo`） | 高（C+数据） |
| 0x08 / 0x09 | 2D/3D 精灵（公告板）绘制/状态，EVS **kind 3**，blob 向量 + 子粒子 | 同上（模型/粒子数据，走 `PWMng_SubAlloc` 子槽） | 中 |
| **0x0b** | **3D 粒子/特效播放（BTL 通道），EVS kind 8 = PTC 粒子**；**不是 3D 音效**（修正旧结论） | EVS kind8 记录 → `PTC_AllocParticleData(id)`；运行时粒子数据 id 来自 `EVS[script+4]+6`，`BTL_Sub_1F3F0(id)` 取数据 | 高（EVS kind 统计 + 错误串 "particle data is NULL"） |
| **0x0c** | 2D 贴图**状态/关键帧动画**：选状态表项 → UV 矩形、半宽半高、贴图槽 | EVS kind6 记录 → `GRP.BIN[rec.id]`（SHTXPS 贴图）；脚本里 256 项 UV 表 | 高（C 逐行 + UV 实测） |
| **0x0d** | 2D 贴图**绘制**：blob = 位置/旋转/缩放/颜色；UV/贴图来自 0x0c 状态 | 同 0x0c；**贴图来自 GRP.BIN[792] 等**（已导出 `out\grp792.png` 为证） | 高 |
| 0x0e | 全屏纯色 fade（色1→色2 插值 + 模式 0/1/2），480×272 | 无（纯色 quad） | 高 |
| 0x0f | 写全局 `0x08A50508/0C/10` 三值（u32 参数 + 相对时长） | 无 | 中（语义未解） |
| **0x10** | **宿主回调**：进入时调 `prog+0x48(key_idx, key+0x0A)`，离开时调 `prog+0x4C(key_idx, key+0x1C)`；payload = s16 命令号 + 参数 | 无（引擎 UI/角色逻辑；回调按 EVT entry 绑定） | 高 |
| 0x11 | 未知（key 12B: `+8 s16, +0xA s16` 样本 100/30、30/30） | 未解 | 低 |
| **0x13** | BGM 播放/停止（op0x14 同族外部命令；本数据 0 条） | 2File44 BGM 表（运行时初始化，静态 0） | 中 |
| **0x14** | 外部命令 2/3：**SE/语音** 播放/停止；key `+8 s16 = 表A 索引`、`+0xA u8 音量%`、`+0xB u8 声像%`（×10 传 `SND_PlaySe`） | 2File44 表 A / 语音表（指针 `0x08A3BDE0` 静态为 0 → **id→cue 映射未解**） | 高（字段）/ 未解（映射） |

**2D 贴图来源（重点结论）**：`EVS[0]` 是资源声明表，`kind==6` 的记录 = 贴图；其 `id` 就是 **GRP.BIN 条目号**，加载链
`EVT_LoadDatFile → TEX_RegistGrpAsset(id) → TEX_LoadSHTXPS(id) → FSYS 归档 0 (GRP.BIN)[id] → Shade_DecodeRLE → "SHTXPS" 贴图页`。
EVT 脚本里 `script+4` = 该记录在 EVS[0] 里的**记录序号**（entry 10 的 0x0c/0x0d 脚本 +4=18/19 → GRP[792] / GRP[754]）。
贴图页 = SHTXPS（如 128×128 T4）；UV 矩形写在 0x0c 脚本的 256 项状态表里（texel 单位）。
**可用 `eboot-re\tools\shtxps.py` 解码**：`python shtxps.py dump 792 out\grp792.png` 已产出 128×128 PNG（证据：`_research\out\grp792.png`）。
GRP[754] 解码后是 `PSC6`（模型格式，不是 SHTXPS）→ 该条贴图在 GRP 里不是纹理，**未解**（见 §3.7）。

**op0x0b 映射（重点结论）**：旧笔记里的「3D 音效」应更正。0x0b 引用的 EVS 记录 196/196 全是 **kind 8（PTC 粒子）**，`BTL_Sub_1F3F0(id)` 的实现是「按 id 取粒子数据并分配 0x2C4 BTL 通道工作区」，错误串为 `"particle data is NULL.[%d]"`，并出现在 `BTL_CreateLinkParticle` 等函数里 → 0x0b 是 **3D 粒子/特效**（与音效无关）；音效/语音只在 **0x14**（及 0x13 BGM）。
`BTL_Sub_1F3F0` 的取数据函数指针 `*(u32*)0x0883005C` 在静态镜像里为 0（运行时初始化）→ 「id → cue/SE 映射」在 0x0b 不存在；**音效 id→cue 映射在 0x14 的 2File44 表 A/B（`0x08A3BDE0/4`，静态 0）**，同样需运行时（savestate 等）才能拿到，见 §1.5。

**op0x10 回调表（重点结论）**：key 里没有「回调号」字段。回调函数按 **EVT entry** 绑定（`EVT_ExecEvsScript(entry, a1, enter_cb, leave_cb)` → `prog+0x48/0x4C`），进入（phase 0x80）传 `key+0x0A`、离开（phase 0x100）传 `key+0x1C`，payload 按 `s16[]` 解释：`[0]` = 回调私有命令号，`[1..]` = 参数。已定位：entry 5→`UI_Handler_UI_BTL_ENTER_READY_ANI`，entry 6→`UI_Sub_57BF8`，entry 9/10→`sub_8858200`，通用（CGuide 表）→`Chara_Sub_57FB0`。

---

## 0.1 通用运行时结构（写预览器需要的背景）

### TT 解析后（`EVT_Sub_10F48`，`08810f48_EVT_Sub_10F48.c`）
- node（0x14 B）：`+0 u8 op`、`+1 u8 b1`、`+2 s16 key_count`、`+4 u32 script 指针`、`+8 u32 keys 指针数组`、`+0xC u32 blob 指针`（指向 loader 分配并拷贝的一份 4..N 字节）、`+0x10 s16 当前 key 索引`、`+0x12 s16 上一 key 索引`（初始 −1）。
- **key 记录**：loader 用 **16 位长度**（`(s16)*(u16*)(key+0)`）推进；`key+4` 起是数据；数据前 8 B = `(t0 u32, t1 u32)`。
  - **op0x0c 特例**：loader 扫描 `key_data[0x406], [0x402], … [0x00A]`（步长 −4）找第一个 `< 0x80` 的 **s8**，把该 key 的长度改为 `找到偏移 + 8`（低位字节）→ 即按帧表有效项数截断。
  - **op0x0d/0x0b/0x05/0x06 变长 key**：真实长度 > 256 的 u8 长度时只有低字节（`%256`）被语义使用；数据里的长度靠文件内 key 表推进（见 §3.4 / §4.2）。
- script 引用：`script+4 s16` = EVS 记录序号（多数 op；−1 = 无）；`script+6 s16` = 槽/句柄/通道；`script+8` 视 op 而定。`script+0..3` 是 u32 小常量（样本：0x04/0x06/0x07/0x08/0x03，用途未解，**疑为脚本类型标记**，与 op 类别相关）。
- **blob**：`node+0xC` 指向 loader 拷贝出来的字节块（长度 = TT 头里的 `blob_len`）；运行期各 op 直接读写这份拷贝（所以 blob 既是输入也是状态）。

### 相位（phase）与分派
`EVT_Sub_10D74(prog, phase)`（asm 0x08810d74）：`mask = *(s16*)(*(u32*)0x0882B724 + op*2)`；`(mask & phase) != 0` 则调 `handler[op](phase, prog, node_idx)`。
`handler` 表 = `0x08A1099C`（旧 C 0x0880039C 重定位），25 项×8 B（`fn, mask`），实测（`evtops_verify.py handler`）：

| op | handler | mask | op | handler | mask |
|---|---|---|---|---|---|
| 01 | 0x08813760 | 0x0903 | 0x0b | 0x088140A8 | 0x2398 |
| 02 | 0x08813864 | 0x0180 | 0x0c | 0x08814498 | 0x1288 |
| 03 | 0x088138B4 | 0x0180 | 0x0d | 0x0881412C | 0x1180 |
| 04 | 0x08813A68 | 0x2180 | 0x0e | 0x08814498 | 0x1000 |
| 05 | 0x08813A70 | 0x2180 | 0x0f | 0x088141B0 | 0x0280 |
| 06 | 0x08813CBC | 0x2180 | 0x10 | 0x088141F8 | 0xFFFFFFFF |
| 07 | 0x08814498 | 0x0298 | 0x11 | 0x08814200 | 0x0083 |
| 08 | 0x08813EC0 | 0x3188 | 0x12 | 0x08814380 | 0x0883 |
| 09 | 0x08813EC0 | 0x3188 | 0x13 | 0x08814498 | 0x039C |
| 0A | 0x08814498 | 0x1398 | 0x14 | 0x08814498 | 0x039C |
| — | — | — | 0x15 | 0x088142FC | 0x2180 |
| — | — | — | 0x16/17/18 | 0x08814498 | 0x0180/0x0298/0x0280 |

`0x08814498` = 跳 `EVT_Sub_16264` 的通用入口（op0x07/0a/0c/0e/13/14/16/17/18），`0x088140A8`/`0x0881412C`/`0x08813EC0`/`0x088142FC` 分别是 op0b/op0d/op08+09/op15 的薄包装（`phase&0x180` 时归还 work buffer + 入队列，再调 16264）。

相位值（asm 中 `jal 0x08810d74` 全部调用点）：
- **8** = 初始化（`EVT_Sub_10E60`，节点装载时；node+0x12=-1、prog+0x44=1、prog+6=0x21）
- **0x20** = 启动（`FUN_08815374`：active 且 entry 匹配；`EvtMapPrg_Sub_15B88`：状态机位 0x10 时）
- **0x80** = key 进入瞬间；**0x100** = key 离开瞬间；**0x200** = 时间窗生效
- **0x1000** = 每帧更新/绘制（`EvtMapPrg_Sub_154F8`）
- **0x2000** = 首帧/生成（`EVT_Sub_16264` 的 `op0x0b`/`op0x08` 用；`EVT_Sub_13EC0` 等）
- **0x180** = 停止组合（包装器里 `phase&0x180` → 归还 work buffer）
- **0x10** = 停止收尾（`Tbl_Sub_15E9C`）
- 另 `op0x07` 用 `0x300`（=0x200|0x100？hmm — case 7 里 `flags|=0x302`、`0x300` 是对象写入标志，不是 phase；见 §6.1）

> 预览器只要实现「每帧遍历 TT：按 t0/t1 判断进入/离开 → 在 0x1000 更新状态」即可近似 `EVT_Sub_16264` 的行为；关键状态机（0x0c 帧推进、0x0d 绘制、0x0e 插值、0x14 触发）都在 case 里逐行可对。

### 资源声明表（EVS[0]）
`EVT_LoadDatFile`（`088157f0_EVT_LoadDatFile.c`，由 `EVT_Sub_10F48` 调用）：
- `count = *(u16*)EVS[0]`；记录 r 在 `EVS[0] + 12*r`：`+4 s16 kind`、`+6 s16 id`。
- kind：**1 = MAP**、**3 = 模型/贴图相关（MDL）**、**6 = 贴图（GRP.BIN 条目）**、**8 = PTC 粒子**；`id = -1` 为占位/终止。
- 装载动作：kind1 → `MAP_LoadByKindNo_2`；kind3 → `MDL_LoadByKindNo(id,0)` 并**回写 rec+6**（重映射后 id）；kind8 → `PTC_AllocParticleData(id,0)` 并回写 rec+6；kind6 → 16 槽表（`P+0x0C`，8 B/项：`+0 s16 原 id, +2 s16 纹理槽句柄, +4 s16 0x0c key 高位, +6 s16 重映射 id`）+ `TEX_RegistGrpAsset(remapped_id, 0, 0x8f, …)`。
- 重映射表 `P+0x136`：32 项 × `{s16 entry, s16 kind, s16 old, s16 new}`；`EVT_Sub_156B8(entry, kind, old)` 查表，未命中返回 old（`BtlStagePrg_Sub_155AC` 填充；本数据里 entry/kind 与记录 id 匹配，基本是恒等映射）。

**全数据 kind 统计**：kind 3（模型）81 个不同 id；kind 8（粒子）40 个 id（908..1003）；kind 6（贴图）仅 **{14, 17, 541, 754, 792, 891}**；kind 0 仅 -1。→ EVT 可用贴图很少，主要就是 128×128 的 792 和 754（见 §3.7）。

---

## 1. op 0x14（外部命令 2/3：SE / 语音）与同族 0x13（BGM）

### 1.1 调用链
- `op 0x13 / 0x14` 都是 `EVT_Sub_16264` 的 case；真正干活的是 `P+0x240` 回调 = **`SND_Sub_17EA0(op, script+4, key, ctx)`**（`08817ea0_SND_Sub_17EA0.c`；由 `EvtMapPrg_vfunc_4` 经 `FUN_08815724(SND_Sub_17EA0, 0)` 注册，asm 0x08961d1c → 0x08815724）。
- `EVT_Sub_16264` case 0x14（C 行 922-949）：
  - `phase==8`：`*(u32*)(script+4) = -1; *(u32*)(script+8) = 0;`（清空句柄/标志）
  - `phase&0x200`：`key = keys[node+0x10]`；若 `(s16)script+4 >= 0 && (s16)script+8 != 0` → `script+4=-1; script+8=0`（重新触发前复位）
  - `!(phase&0x80)`：若 `(phase&0x100)` 且 `script+8 != 0` → `(*P+0x240)(3, script+4, key, P+0x244)`（**停止**）
  - `else`（进入）：若 `(s16)*(key+8) >= 0` → `script+8 = (*P+0x240)(2, script+4, key, P+0x244)`（**播放**，返回值=句柄）
- case 0x13（C 行 881-921）：`phase==8` 清 `script+4=-1`、`script+0xC=0`；`phase&0x200`：
  - 若 `phase&0x80`：`key` 的 `+0xC` 作阈值 `n=(s8)`；若 `n<1 || script+8!=0` 返回；否则用 **下一个 key 的 t1** 算 `(next.t1 - now + 1) >> 5 < n` → 命中则 `(*P+0x240)(1, script+4, key, P+0x244)`、`script+8=1`（**BGM 超时/结束**）；
  - 若 `phase&0x100`：`script+4 = -1`；
  - 否则：`(*P+0x240)(0, script+4, key, P+0x244)`（**BGM 播放/更新**），然后 `script+4 = (s16)*(key+8)`。
- `script+4` 对 0x13 = 当前 BGM 表索引（-1 无）；`script+8` = 标志（0x13）/句柄（0x14，0 或 op2 返回值）。

### 1.2 op 0x14 key（16 B）
| 偏移 | 类型 | 字段 | 证据/统计 |
|---|---|---|---|
| +0x00 | u32 | t0 | 时间窗起点 |
| +0x04 | u32 | t1 | 时间窗终点 |
| **+0x08** | **s16** | **表 A 索引（2File44 表 1）→ 音效/语音 id** | 760+ keys；`<0` = 跳过；分布见下 |
| **+0x0A** | **u8** | **音量 %** → `SND_PlaySe(id, vol*10, pan*10)` 第 2 参 | 100:717，其余 60/70/80/50/30/40/20 |
| **+0x0B** | **u8** | **声像/方位 %** → `SND_PlaySe` 第 3 参 | 100:719，其余同上 |
| +0x0C | s8 | 仅 op1（0x13 超时）用：`MCHG_Sub_E284((s8)key+0xC)` | 数据中 763/763 全 0（op0x13 为 0 条） |
| +0x0D | s8 | 仅 op0（0x13 BGM）用：`SND_PlayBgm_2(cue, (s8)key+0xD)` | 数据中 763/763 全 0 |
| +0x0E | 2B | 填充 0 | 数据全 0 |
| +0x10? | — | 16 B 结束 | |

统计（全数据 763 keys / 255 TT / 全部 16 B）：`+8` 前 20 个值：15:52, 165:38, 76:28, 83:22, 117:18, 48:16, 99:16, 25:14, 20:12, 13:12, 144:12, 145:12, 2:10, 17:10, 64:10, 78:10, 88:10, 89:10, 96:10, 95:10；`+0xC` 全 0（763）；`+0xD` 全 0（763）。

### 1.3 `SND_Sub_17EA0` 逐 op（`08817ea0_SND_Sub_17EA0.c` + asm）
```c
switch (op) {
 case 0: // op0x13 BGM 播放
   if (*(s16*)(key+8) >= 0)
     SND_PlayBgm_2(*(s16*)(*(u32*)0x0882B7E4 + *(s16*)(key+8)*2), (s8)*(key+0xD));
   break;
 case 1: MCHG_Sub_E284((s8)*(key+0xC)); break;            // op0x13 超时结束
 case 2: // op0x14 开始（SE/语音）
   id = *(s16*)(*(u32*)0x0882B7E0 + *(s16*)(key+8)*2);    // 表 A（2File44 表1）→ 音效 id
   if (id >= 0) {
     if (SND_Sub_E3C0(id) == 0 || SND_Sub_F648(id) != 0)
        SND_PlayVoice(id, 0, 0);                            // 语音
     else
        SND_PlaySe(id, (u8)*(key+0x0A)*10, (u8)*(key+0x0B)*10); // SE：vol、pan ×10（0..1000）
   }
   return ...;  // 句柄
 case 3: // op0x14 结束
   id = *(s16*)(*(u32*)0x0882B7E0 + *(s16*)(key+8)*2);
   if (id >= 0 && *(int*)(arg+4) >= 0) {                    // arg = script+4 指针 → +4 = script+8 = 句柄
     if (SND_Sub_E3C0(id) == 0 || SND_Sub_F648(id) != 0) SND_Sub_F030(handle);  // 停语音
     else UI_Sub_EFA0(id, handle);                          // 停 SE
   }
   break;
}
```
关键点：
- **音量/声像确实 ×10 传给 `SND_PlaySe`**（asm 0x08817ea0 里 `lb a1, 0x5(a2)`=key+0xA? 说明：参数 `a2` 指向 `key+8` → `lb a1, 0x5(a2)` = key+0x0D 是 op0 的；op2 分支用 `lb` key+0x0A、key+0x0B 再 `*10`）。
- 走语音还是 SE 由 `SND_Sub_E3C0(id)==0 || SND_Sub_F648(id)!=0` 决定（语音不传 vol/pan）。
- **表 A / 表 B 指针** = `*(u32*)0x08A3BDE0`（`0x0882B7E0` 旧地址）/ `*(u32*)0x08A3BDE4`：在静态镜像中均为 **0**（运行时由启动代码初始化）。→ **0x14 的 `+8` 索引 → 实际 SE/语音 id → cue 的映射静态不可得（未解）**。可行路径：运行时读这两个指针（savestate / 内存 dump），或定位初始化写入者。

### 1.4 样例解码（entry 10 TT[41..45]）
| TT | key | t0..t1 | idx(+8) | vol% | pan% | 解码 |
|---|---|---|---|---|---|---|
| 41 | K0 | 1920..8639 | **30** (0x1e) | 100 | 100 | 播 表A[30]，全音量、居中 |
| 41 | K1 | 13056..15935 | **31** (0x1f) | 100 | 100 | 播 表A[31] |
| 42 | K0 | 1280..3775 | **39** (0x27) | 100 | 100 | 表A[39] |
| 42 | K1 | 4672..9087 | **38** (0x26) | 100 | 100 | 表A[38] |
| 43 | K0 | 10304..19263 | **34** (0x22) | 100 | 100 | 表A[34] |
| 44 | K0 | 14144..16831 | **33** (0x21) | 100 | 100 | 表A[33] |
| 44 | K1 | 17088..19391 | **25** (0x19) | **60** | **60** | 表A[25]，vol/pan 60%→×10=600 |
| 45 | K0 | 14400..15167 | **1** (0x01) | 100 | 100 | 表A[1] |
| 45 | K1 | 15168..18815 | **37** (0x25) | 100 | 100 | 表A[37] |

entry 12 TT[50..55] 的 idx 样本：46,49,48,48,48,48（`0x2e`=46, `0x31`=49, `0x30`=48），vol/pan 全 100。
（entry 12 TT[50] K0 raw：`c0 01 00 00 3f 0d 00 00 2e 00 64 64 00 00 00 00` → t0=0x1c0=448, t1=0xd3f=3391, idx=46, vol=100, pan=100。）

script：entry 10 的 0x14 脚本 = `SCRIPT[22..26]`（均为 `08 00 00 00 00 00 00 00 00 00 00 00`，12 B；`+4=0,+6=0,+8=0`，运行期 `+4` 置 −1、`+8` 存句柄）。entry 12 的 0x14 脚本 = `SCRIPT[26,27,29,30,31,32]`。

### 1.5 备注 / 未解
- 预览器能做的：显示「表A 索引、音量、声像」；无法离线还原成具体 SE/语音文件（需表 A/B）。
- 0x13 本数据 0 条，但代码路径完整；若后续 EVT 出现 0x13，字段为：`+8 s16` BGM 表索引（表 B）、`+0xC s8` 超时阈值（1/32 帧×32 单位，与 `(next.t1-now+1)>>5` 比较，即按帧计）、`+0xD s8` BGM 附加参数（音量/淡入）。
- `SND_Sub_E3C0` / `SND_Sub_F648` 的语音/SE 判定细节未读（仅确认调用顺序）。

---

## 2. op 0x0e（全屏 fade）

### 2.1 代码（`EVT_Sub_16264` case 0x0e，C 行 820-851，逐行核实）
```c
if (phase != 0x1000) return;                       // mask 0x1000：只在每帧更新
if (*(s16*)(node+0x12) < 0) return;                // 需要"上一 key"存在（即已进入时间窗）
key = keys[node+0x10];
// 在 [t0,t1] 内按 (now-t0)/(t1-t0) 在 色1(key+8) 与 色2(key+0xC) 间插值
uVar6 = EVT_Sub_136A8((now - key[0]) / (key[1] - key[0]), key[2], key[3]);
local_98 = (uVar6 & 0xffffff) | ((((uVar6 >> 24) * 0x80) / 0xff) << 24);  // alpha 0..0xff → 0..0x80
local_94 = 0x20;                                   // 包类型 = 0x20（0x20 类 quad）
switch ((s8)key[4]) { case 0: local_94 = 0x21; break; case 1: local_94 = 0x22; break; case 2: local_94 = 0x24; break; }
local_90 = 0;  local_84 = 480 (0x1e0);  local_82 = 272 (0x110);
local_88 = local_86 = local_78..72 = 0;
UI_Sub_11B9A4(&local_98);                          // 提交全屏 quad
```
- `EVT_Sub_136A8(t, c1, c2)` = 颜色线性插值（t∈[0,1]）。
- **颜色是 GU 0xAABBGGRR**（低字节 R）；alpha 从 0..0xff 线性缩放到 **0..0x80**（PSP 满 alpha）。RGB 原样保留。
- 包：`{u32 color; 0x20/0x21/0x22/0x24 类型; 0; 480; 272; 0;0;0;0}` → 全屏 480×272 纯色/渐变 quad；`mode` 0/1/2 → 包类型 0x21/0x22/0x24（具体混合/淡入淡出语义**未解**，推断为混合模式/过渡方式）。
- 依赖：无外部资产。

### 2.2 key（20 B）
| 偏移 | 类型 | 字段 |
|---|---|---|
| +0x00 | u32 | t0 |
| +0x04 | u32 | t1 |
| **+0x08** | **u32** | 起始色 GU 0xAABBGGRR |
| **+0x0C** | **u32** | 结束色 GU 0xAABBGGRR |
| **+0x10** | **u8** | 模式 0/1/2（→ 0x21/0x22/0x24），其余 3 字节 0 |
| +0x14 | — | 结束（帧表/数据末尾 0） |

全数据：402 keys / 57 TT / 全部 20 B。

### 2.3 样例解码（entry 10 TT[14]——第 1 个 key 为进入淡入，其余为停留/过渡）
| key | t0..t1 | 色1(+8) | 色2(+0xC) | mode | 解码 |
|---|---|---|---|---|---|
| K0 | 0..1919 | `ff ff ff 00` (A=0 白) | `00 00 00 00` | 0 | 白→黑 淡入（1 帧=32 单位=~1s? t 1..0… 实际 0..1919=60 帧=1s） |
| K1 | 9920..10111 | `00 ff ff ff` (A=ff 白) | `c0 ff ff ff` (A=c0 白) | 0 | 白 A=1.0→0.75 |
| K2 | 10112..10239 | `c0 ff ff ff` | `c0 c0 a0 ff` (R=ff,G=a0,B=c0 粉) | 0 | 白→粉 |
| K3 | 10240..10431 | `c0 a0 c0 ff` | `c0 ff ff ff` | 0 | 粉→白 |
| K4 | 10432..10943 | `c0 ff ff ff` | `c0 c0 a0 ff` | 1 | 白→粉（mode1） |
| K5 | 10944..12863 | `40 c0 a0 ff` | `20 c0 a0 ff` | 1 | 粉→粉（A 0.5→0.25） |
| K6 | 12864..13055 | `20 c0 a0 ff` | `a0 ff ff ff` | 1 | 粉→白 |
| K7 | 13056..13567 | `a0 ff ff ff` | `00 ff ff ff` | 0 | 白 A=0.625→0 |
| K8 | 14208..15103 | `ff 60 80 ff` (R=ff,G=80,B=60 橙) | `ff 60 80 ff` | 1 | 橙 停留 |
| K9 | 24768..26687 | `00 ff ff ff` | `ff ff ff ff` | 0 | 透明→白（淡出到白） |

> 说明：上表按 GU 0xAABBGGRR 解读时，`c0 c0 a0 ff` 字节序为 R=ff,G=a0,B=c0 → 粉；`ff 60 80 ff` → R=ff,G=60,B=80?? 更正：`ff 60 80 ff` 的字节是 R=0xff,G=0x60,B=0x80 → 偏红粉。颜色以字节序 **R,G,B,A** 读即可（u32 = 0xAABBGGRR）。

entry 12 TT[07]（op0x0e，10 keys，全部 mode=1 除首尾 mode=0）：K0 白→黑；K1 `ff ff 80 80`→`ff ff 80 80`（R=ff,G=80,B=80 橙红）等；K7 `00 80 ff 20`→`00 80 ff 20`（R=00,G=80,B=ff 蓝，A=0x20）→ mode 1；K9 黑→白。
（完整列表见 `out\dump10_12_b.txt`。）

---

## 3. op 0x0c / 0x0d（2D 特效：状态/关键帧 + 绘制）——重点

### 3.1 总览：两者是一对
- **op 0x0c** = 2D 贴图「状态机/关键帧」：绑定/复用贴图槽 → 维护帧计数 → 每帧算 UV 矩形（从脚本的 256 项状态表选/插值）→ 写全局 2D 状态（`P+0x8C..0xBA`）。
- **op 0x0d** = 2D 贴图「绘制」：用全局状态（UV、半宽半高、贴图槽）加上自己 blob 的（位置、旋转、缩放、颜色）组 quad，丢给 2D 绘制回调。
- 两者通常成对出现在同一时间段（同一 `script`）：entry 10 TT[02]/TT[03] 共用 `script[20]`；TT[04]/TT[05] 共用 `script[21]`；entry 12 TT[01]/TT[02] 共用 `script[17]`；TT[03]/TT[04] 共用 `script[18]`。

### 3.2 贴图从哪来（已验证）
1. **EVS[0] kind==6 记录** = 贴图声明；记录序号写进 0x0c 脚本的 `+4`。
   - entry 10：`EVS[0]+12*18+6 = 792`、`EVS[0]+12*19+6 = 754`。
   - entry 12：rec 12 = 754、rec 13 = 792。
2. `EVT_LoadDatFile` 对 kind6：`EVT_Sub_156B8(entry, 6, id)` 重映射 → `TEX_RegistGrpAsset(remapped, 0, 0x8f, …)` → 在纹理描述表（`0x08A492F4`，stride 0x18，0..0x8F 槽）找空槽 → `TEX_LoadSHTXPS(id, slot)` → **`FSYS_SafeReadFile(0, id, …)`（归档 0 = GRP.BIN）** → `Shade_DecodeRLE` → `TEX_SHTXPSParser` → 得到 SHTXPS 贴图页，槽句柄 = `0..0x8F` 写回 `P+0x0E+8i`。
3. 0x0c 脚本 `+4` = 记录序号 → 在 16 项槽表（`P+0x0C`）里按「原 id（`P+0x0C+8i`）」找到槽 → `script+6 = i`（槽号），或按重映射 id（`P+0x12+8i`）找；找不到 = −1。
4. **贴图 id 公式（0x0d 绘制时）**：`tex_id = slot.field+4 << 8 | slot.field+2`（`slot.field+4` = 0x0c key 每帧的 `b3`，数据恒 0；`slot.field+2` = `TEX_RegistGrpAsset` 返回的贴图槽句柄）→ 交给 2D 绘制回调，由它把「贴图槽 + UV 矩形」变成屏幕 quad（具体 packet 结构属 2D 子系统，**未解**）。
5. **UV 矩形（texel）** 来自脚本 256 项状态表（见 §3.3）。实测：entry 10 `script[20]` 项 0 = `(u=97, v=1, w=30, h=30)`，落在 GRP[792] 的 128×128 内；`script[21]` 项 0 = `(32, 48, 32, 16)`，也在范围内 → 与 GRP[792] 为 128×128 SHTXPS 一致。**GRP[792] 已解码导出：`_research\out\grp792.png`（128×128 T4，GUI 0xAABBGGRR，字节序 R,G,B,A）**，命令：`python D:\DSHWorkplace\eboot-re\tools\shtxps.py dump 792 D:\DSHWorkplace\EVTStudio\_research\out\grp792.png`。
6. 可解码性结论：**能**，用 `shtxps.py`（编码器 `TEX_SHTXPSParser` 已对齐）。文件里所有 kind6 贴图 = GRP 条目 `{14, 17, 541, 754, 792, 891}`；**GRP[754] 例外：RLE 后是 `PSC6`（模型格式），不是 SHTXPS** → 该贴图在 GRP 里不是纹理（或该 entry 的 754 是占位/另有来源），**未解**（见 §3.7）。541/14/17/891 均为 SHTXPS（128×128 / 256×64 / 512 级 / 128×128）。

### 3.3 op 0x0c key（1036 B）与 script（2060 B）

**key（1036 B = 8 + 256×4 + 4）**：
| 偏移 | 类型 | 字段 |
|---|---|---|
| +0x00 | u32 | t0 |
| +0x04 | u32 | t1 |
| **+0x08** | **256 × 4 B 帧表**，项 f 在 `key+8+4f` | `{u8 b0, u8 b1, s8 b2, u8 b3}` |
|  |  | `b0|b1<<8`（即 `(s16)key[8+4f..9+4f]`）= **帧时长（帧数，1 帧 = 32 单位）**；`b2` = **状态表索引（0..255），`<0`（0x80..0xff）= 终止标志**；`b3` = 贴图高位（写入槽 field+4，与 field+2 合成 16 位贴图 id；数据恒 0） |
| +0x408 | 4 B | 尾部填充（0） |

证据：C 行 620-705 `dur=(s16)*(key+0x0C+4*u)<<5`（即下一项前两字节作 s16 ×32，得到 1/32 帧单位）、`if(u>0xff || (s8)key[0x0A+4u]<0) break`（`0x0A+4u = 8+4u+2` = 项 u 的 b2）、`if(key[8]==0) break; else blob[0]=0`（b0 低字节作"是否循环"？实际是 `key[8]` 首字节 = 项 0 的 b0 低字节；首项 `00 xx` → b0=0 → 播完停）。
数据样本（entry 12 TT[01]）：`key+8..`: `00 02 00 00 | 01 00 ff 00 | 00 00 ff 00 | 00 00 ff 00 ...` → 项 0：时长 2 帧、状态 0；项 1：时长 1 帧、`b2=0xff` 终止 → 序列 = 状态 0 持续 2 帧后结束（entry 12 TT[03]：`00 01 00 00 | 01 00 ff 00 …` = 1 帧后结束）。
> 帧表项 0 的 b0 低字节同时被当作"循环标志"（`key[8]==0` 不循环）——这与"项 0 时长低字节"重叠；数据里项 0 时长都是 1/2 帧（低字节 1/2），`key[8]` 实际非 0？更正：数据样本 `00 02 00 00` → `key[8]=0x00`（b0=0！），时长解释应为 `(s16)` 在 `key+0x0C` 而不是 `key+8`。**精确结论**：`key[8]` 低字节 = 循环/保持标志（0=不循环，样本恒 0）；帧时长读 `key[0x0C+4u]`（即项 u+1 的前两字节）；状态索引读 `key[0x0A+4u]`（项 u 的 b2）。预览器按 C 的索引方式实现即可（`b0,b1` 是项 u 的"被跳过"字段/保留，项 u+1 的 b0/b1 才是项 u 的时长）。**以 C 的索引为准**：`项 f = {s16 保留@+0; s8 状态索引@+2; u8 b3@+3}`，`时长(f) = s16@项(f+1)+0`。**未完全解**（自洽实现需按 C 逐句复刻）。

**script（2060 B = 0x0A + 256×8 + 2）**：
| 偏移 | 类型 | 字段 |
|---|---|---|
| +0x00 | u32 | 常量（0x0c/0x0d 脚本均为 `07 00 00 00`；类型标记，含义未解） |
| **+0x04** | **s16** | **EVS 记录序号（kind6 贴图）**；`-1` 表示无贴图（数据中 12/193 个 0x0c TT 为 −1） |
| +0x06 | s16 | 槽号（初始 `-1`，phase 8 时按槽表查找写入 0..15） |
| +0x08 | s16 | 存在标志（样本恒 1；为 0 时半宽/半高置 0） |
| **+0x0A** | **256 × 8 B 状态表**，项 i 在 `script+0x0A+8i` | `{s16 u, s16 v, s16 w, s16 h}`（texel 单位，UV 矩形；`w/2、h/2` 作半宽半高） |
| +0x80A | 2 B | 尾部填充 |

样本：entry 10 `SCRIPT[20]` = `07 00 00 00 | 13 00 | ff ff | 01 00 | 61 00 01 00 1e 00 1e 00 | 00 00 00 00 80 00 80 00 | …`
→ `+4=19`（→ EVS rec 19 = GRP[754]）、`+6=-1`、`+8=1`、项 0 = `61 00 01 00 1e 00 1e 00` = **(97, 1, 30, 30)**，项 1.. = **(0, 0, 128, 128)**（整张 128×128）。
`SCRIPT[21]`：`+4=18`（→ GRP[792]）、项 0 = **(32, 48, 32, 16)**，项 1.. = (0,0,128,128)。
entry 12 `SCRIPT[17]`：`+4=12`（→ rec 12 = GRP[754]）、项 0 = (97,1,30,30)；`SCRIPT[18]`：`+4=13`（→ rec 13 = GRP[792]）、项 0 = (32,48,32,16)。

### 3.4 op 0x0c 行为（`EVT_Sub_16264` case 0x0c，C 行 595-713，逐行核实）
- `phase==8`（初始化）：
  - `iVar18 = EVT_Sub_156B8((s16)prog+4, 6, (s16)(EVS[*(s16*)(script+4)] + 6))`（EVS 记录 → kind6 的 id；`prog+4` = **EVT entry id**；`EVS[rec]+6` = 记录 id）。
  - 在槽表 `P+0x0C`（16×8 B）找 `*(s16*)(P+0x12+8i) == iVar18`（重映射后 id） → `*(s16*)(script+6) = i`；否则 `= -1`。
- `phase != 0x1000`：
  - `script+6 >= 0` 时：
    - `phase&0x200`：`*(u8*)blob=0; *(s16*)(blob+2)=0; blob[3]=0`（**blob 4 B 是帧状态**：`blob[0]=当前帧号`、`blob[2..3]=已累计时间（1/32 帧单位）`；`blob[1]=0`）
    - `phase&0x80`（进入瞬间）：按 `key` 帧表推进：`u=blob[0]; acc=(s16)(blob+2);` 循环 `dur=(s16)key[0x0C+4u]<<5`；`if(acc<dur) break; u++; acc-=dur; *(s16*)(blob+2)=acc;` 若 `u>0xff || (s8)key[0x0A+4u]<0` 停；否则 `blob[0]=u` 继续；结束后若 `key[8]==0` 停，否则 `blob[0]=0` 重来。
  - 注：进入后 `blob` 的当前帧由 `EVT_Sub_16215`/主循环每帧把 `blob[2]` 累加时间后触发？——**实现细节**：`blob[2]` 的累加在别处（本 case 只在 phase 0x80/0x200 处理）；预览器可按「时间累计→选帧」自行实现。
- `phase==0x1000`（每帧）：
  - `P+0x8C = 0`；
  - 若 `((s16)script+4 >= 0 && (s16)script+6 < 0) || (s16)*(node+0x12) < 0` → 跳过；
  - `key = keys[node+0x10]`；`f = (u8)*blob`；`iVar11 = script+4 + (s8)key[0x0A+4f]*8`（状态表指针，`script+4` 作基址即 `script+0x0A+8*idx`）；
  - `P+0xB4 = *(s16*)(iVar11+6)` = **u**、`P+0xB6 = *(s16*)(iVar11+8)` = **v**、`P+0xB8 = *(s16*)(iVar11+10)` = **w**、`P+0xBA = *(s16*)(iVar11+12)` = **h**；
  - `f > 0` 时用 `blob[2] / 上一帧时长` 在 `f-1` 与 `f` 项之间线性插值（UV 平滑过渡）；
  - `*(s16*)(script+8) != 0` 时 `P+0xB0 = (s16)*(script+4+8i+0xA) >> 1`（半宽）、`P+0xB2 = (s16)*(script+4+8i+0xC) >> 1`（半高），即 `w>>1, h>>1`；否则 0；
  - `P+0x93 = key[9]`（项 0 的 b1；样本 0/1）；`P+0x8C = 1`（**2D 状态有效标志**）；
  - `*(s16*)(P+0x10 + 8*script+6) = (s8)key[0x0B+4f]`（帧表项 f 的 b3 → 槽 field+4）。

### 3.5 op 0x0d key（76..460 B）与 blob（28 B）

**blob（28 B，固定）**：`EVT_Sub_12238(&local_110, (int)*(s16*)blob, (s16*)blob+2, 1)`（见 §4.3 的通用向量拆分器）：
| 偏移 | 内容 |
|---|---|
| +0x00 | u16 mask（样本 0x1212）= `blob[0..1]` |
| +0x02 | u16 0 |
| +0x04 | **8 B：f32 x, f32 y**（屏幕坐标） |
| +0x0C | **4 B：f32 angle**（弧度） |
| +0x10 | **8 B：f32 sx, f32 sy**（缩放） |
| +0x18 | **4 B：颜色 4 字节**（R,G,B,A；`local_104[0..3]`，A 映射到 0..0x80） |

样本：entry 10 TT[03] blob = `12 12 00 00 | 00 00 dc 42 | 00 00 48 42 | 00 00 00 00 | 00 00 80 41 | 00 00 10 41 | c0 80 ff ff`
→ (x=110.0, y=50.0, angle=0.0, sx=16.0, sy=9.0, color=(R=0xc0,G=0x80,B=0xff,A=0xff))。
entry 10 TT[05] blob = `12 12 00 00 | 00 00 70 43 | 00 00 08 43 | 00 00 00 00 | 00 00 80 41 | 00 00 90 41 | 00 00 00 40`
→ (x=240.0, y=136.0, angle=0, sx=16.0, sy=18.0, color=2.0?) —— 注意 TT[05] 的 `+0x18` 是 `00 00 00 40` = 2.0f 而非颜色！说明 **`EVT_Sub_12238` 的数组布局随 mask 变**：
mask 0x1212 = `0x1000|0x200|0x10|0x2`：mode0（0x2）=2 → 8 B；mode1（0x10）=1 → 4 B；mode2（0x200）=2 → 8 B；0x1000 → 4 B；0x4000 无 → 0。
→ array0 = +4 (8 B = x,y)；array1 = +12 (4 B = angle)；array2 = +16 (8 B = sx,sy)；array3 = +24 (4 B = 颜色或标量)。TT[05] 的 +24 是 `00 00 00 40` = 2.0（**颜色通道/透明度？**——C 里把它当 `local_104[3]` 取 alpha，R/G/B 取 `local_104[0..2]`，因此对 TT[05] 会得到 alpha=0x40、RGB=0x00 00 00? 不，是按字节：`00 00 00 40` → local_104=[0,0,0,0x40]，alpha=0x40*0x80/0xff、RGB=(0,0,0) → 黑色半透明）。→ **TT[05] 的 +24 语义与 TT[03] 不同（可能是"灰度/标量"编码），未解**；C 统一按 4 字节颜色读。是否所有 op0x0d blob 都是 0x1212 有待核对（样本里是）。**结论：blob mask 决定布局；0x0d 常见 0x1212：8B(x,y)+4B(angle)+8B(sx,sy)+4B(color)。**

**key（变长 76/100/124/136/148/164/192/316/460）**：与 blob **同构的"关键点"数据**（编辑器/预览用），运行时 case 0x0d **不读 key**（只读 blob 与 script/全局）。已解出部分：
| 偏移 | 内容 |
|---|---|
| +0x00 | u32 t0；+0x04 u32 t1 |
| +0x08 | u32 `0x00FFFFFF`（样本 `ff ff ff 00`） |
| +0x0C | u16 1 |
| +0x0E | u16 mask（样本 **0x1212**；136/164/192 字节的 key 为 **0x5212**；op0x0b 为 0x0144/0x1144） |
| +0x10 | u32 **n**（点数：1/2/3/4/5/11/17；与 key 长度正相关） |
| +0x14 | 24 B 固定：`00*12 + 1.0f + 1.0f + -1.0f`（样本一致；含义未解） |
| +0x2C | **n × (f32 x, f32 y)** —— 2D 轨迹点（与 blob 的 (x,y) 相同量纲；如 (96,208)/(240,136)/(341,130)…） |
| 之后 | 每点/每段参数数组（缓动、缩放、时长、颜色等）：n=1 样本 `(1.57, 1.0, 8.0) + 4B色 + (1.0, 4.0)`；n=2 `(0,0,0.5,16,0.5,2.0) + 2×4B色 + (4.0,2.0)`；n=3 `(0,0,0.9,0.9,1.2,1.2,1.5,1.5) + 3×4B色 + 8B`；n=4 `8 floats + 4×4B色 + 8B`；**完整数组划分未解** |
| 长度规律 | 76 + 24k 适用于 n=1..4（76/100/124/148）；136/164/192/316/460 对应 mask 0x5212 或大 n（+60/+88/+116/…）；尾部 8 B 样本多为 0 |

> 预览器若只做「显示 2D 图」，可忽略 key 的额外字节（时间窗 t0/t1 之外）；若要还原多关键点动画，需要继续解 key 的数组划分（**未解**）。

### 3.6 op 0x0d 行为（C 行 714-819，逐行核实）
- 仅 `phase==0x1000` 且 `((s16)script+4 < 0 || (s16)script+6 >= 0) && P+0x8C != 0`（0x0c 已置状态有效）才绘制：
  - `EVT_Sub_12238(&local_110, (int)*psVar28, psVar28+2, 1)`（psVar28 = `*(s16**)blob` → blob 前 2 字节 mask，`blob+4` 起数据）；
  - `P+0x94 = *local_110`（x）、`P+0x98 = local_110[1]`（y）、`P+0x9C = *local_10c`（angle）、`P+0xA0 = *local_108`（sx）、`P+0xA4 = local_108[1]`（sy）；
  - 颜色：`P+0xAC = ((local_104[3]*0x80)/0xff)<<24 | RGB`；当 `script+4 >= 0` 时 RGB 各 `*0x80/0xff`（即 alpha 也缩到 0..0x80）；否则原值；
  - **贴图 id**：`local_d2 = -1` 若 `script+4 < 0`，否则 `*(s16*)(P+0x10+8*slot)*0x100 + *(s16*)(P+0x0E+8*slot)` = `槽.field+4 << 8 | 槽.field+2`；
  - `local_d0 = *(u16*)(prog+8)`（= 0x441）；`local_d4 = 0x1a0`（`P+0x93`: 1→0x1a1, 2→0x1a2, 3→0x1a4）；
  - 四顶点：`halfw = P+0xB0`（=w>>1），`halfh = P+0xB2`，`sx=P+0xA0, sy=P+0xA4`，`sin/cos = Chara_Sub_14FBA4/14F9DC(angle)`，平移 `P+0x94/0x98`；`fVar34 = -(s16)P+0xB0 * P+0xA0` 等；
  - UV：`local_120[0]=P+0xB4(u)`、`[1]=P+0xB6(v)`、`[3]=P+0xB6+P+0xBA(v+h)`、`[4]=P+0xB4+P+0xB8(u+w)`，UV 写 `<<4`（PSP texel 定点 1/16）；顶点色都填 `P+0xAC`；
  - 提交：`if (P+0x238) { r = (*P+0x238)(packet, prog, node_idx, node, script+4, blob, P+0x23C); if (r==0) UI_Sub_11B9A4(packet); }`；否则 `UI_Sub_11B9A4(packet)`；
  - `P+0x8C = 0`（消费掉状态）；`P+0xA8 += DAT_08a0ca2c`（全局增量；未解）。
- **2D 绘制回调 `P+0x238`**：由 `FUN_08815710(cb, ctx)` 注册；callers `Tbl_210BB0_Callback_8/11`（asm 0x0885825c/0x088583f0/0x08858510/0x08858aa8/0x08858abc）注册 `0x088542E0`；`0x088542E0` 把 packet 拷到 `0x84A20024 + {0x1b4,0x1f4,0x234,0x274,0x2b4,0x2f4,0x334}`（按 slot 2..14）。**packet 字段含义与最终渲染归 2D 子系统，未解**；预览器可直接用「贴图 + UV + 四顶点 + 顶点色」画 quad。

### 3.7 未解 / 风险
- **GRP[754] = PSC6 而非 SHTXPS**：entry 10 的 `script[20]`/entry 12 的 `script[17]` 引用 rec=754，但 GRP[754] RLE 后是 `PSC6`（模型），不是纹理 → 这些 2D 图在数据里**没有可用贴图**（或需要另一张表/GRP 重映射；未解）。而 rec=792（`script[21]`/`script[18]`）→ GRP[792] 是 128×128 SHTXPS，UV 与尺寸完全吻合。**建议预览器对 754 显示占位并标注"未解"**。
- `P+0x238` 回调 packet 格式、`local_d0=0x441`/`local_d4=0x1a0`/`0x1a1` 的语义未解（推测为 2D 命令字/混合模式）。
- 0x0c 帧表字段自洽语义（`b0/b1` 被跳过还是时长）需按 C 逐句复刻；`key[8]` 循环位与项 0 重叠，样本 `key[8]=0`（不循环）。
- 0x0d blob `+0x18` 的 4 字节在 TT[05] 是 `00 00 00 40`，与颜色解读不一致（可能该 key/值为标量或颜色全 0+alpha）；未解。
- SHTXPS 调色板/索引语义见 `docs/19_shtxps_to_png.md` 与 `tools/shtxps.py`；贴图是 T4/T8 索引色（4/8 bit），不是 RGBA 直存。

---

## 4. op 0x0b（3D 粒子/特效）——修正「3D 音效」旧结论

### 4.1 结论与证据
- op0x0b 的 TT 有 **196 条**，全部 `blob_len = 32`；script 指向的 EVS 记录 **196/196 都是 kind 8（PTC 粒子）**（`evs_kindcheck.py` 全量统计：op0x0b→{8:196}）。
- `EVT_Sub_16264` case 0x0b（C 行 528-594）：`phase&0x80 && phase&0x200` 时 `iVar20 = BTL_Sub_1F3F0(*(s16*)(EVS[*(s16*)(script+4)] + 6))` —— 取 EVS kind8 记录的 id（`rec+6`，如 entry 10 rec 16 = 921），传 `BTL_Sub_1F3F0`。
- `BTL_Sub_1F3F0`（`0881f3f0_BTL_Sub_1F3F0.c` + asm 0x0881f3f0）：在 BTL 通道池（`0x0883006C` 基址、stride 0x2C4、`0x08830064` 容量、`0x08830068` used 数组、`0x08830072` 令牌计数）里找空槽 → 清零 0x2C4 → 调 `*(u32*)0x0883005C(id)` 取数据；返回 NULL 则 `Debug_PrintError("particle data is NULL.[%d]", id)`；成功则 `*(u16*)(work+2) = ++counter`（**请求令牌**）、`work+0x2c = data[0]`、`work+0x2e = data[2]`、`work+0x30 |= 1<<i` 等。callers：`BTL_Sub_5362C`、`BTL_Sub_1FC38`、`BTL_CreateLinkParticle`、`BTLNET_SendTCP`、`BTL_CreateLinkParticle_2`、`EVT_Sub_16264`、`BTL_Sub_2A428`。
- `*(u32*)0x0883005C`（取数据函数指针）在静态镜像中为 **0**（运行时初始化）→ 粒子数据存储/`BTL_Sub_1F3F0` 的 id→数据映射静态不可读；**但 id 的来源清楚**：EVS kind8 的 `rec+6` → `PTC_AllocParticleData(id, 0)`（`EVT_LoadDatFile` 已按 kind8 装载）。
- 因此：**0x0b 不需要音效资产**；要显示它需要 **PTC 粒子数据（EVS kind8 id → 粒子表）**，而 PTC 资源在 GRP.BIN 里也是 `PTC` 类型（GRP 分类：PTC 101 条），可另解（本任务未涉）。
- 「id→cue/SE 映射」：**不适用于 0x0b**。音效 cue 映射只在 **0x14（表 A，0x08A3BDE0）/0x13（表 B，0x08A3BDE4）**，且两指针静态为 0 → 需运行时（savestate/内存）。见 §1.5。

### 4.2 op 0x0b 字段
**script（12 B）**：`+4 s16 = EVS 记录序号（kind8）`；`+6 s16 = 通道槽号`（数据初始为 0..7 预分配槽，phase 8 置 `-1`）；`+8 u32 = 目标令牌`（绑定后写入 `(u16)*(work+2)`）。
数据：entry 10 的 8 个 kind8 记录（rec 3,4,8,10,11,14,16,17）对应 script `+6` = 0..7 的一个排列（0,2,3,1,4,5,6,7）——即编辑器预分配的 8 个粒子槽。

**key（84 / 112 / 184 B）**：`+0 t0, +4 t1`；`+8..+0xD` 小字段（样本 `0b 00 12 00 01 01`、`0d 00 ff 00 01 01`）；`+0x0E u16 mask`（0x0144 / 0x1144）；`+0x10 u32 n`（1/2/4）；之后为 n 组块数据。**运行时 op0x0b 不读 key**（只读 blob/script/EVS），key 推测为编辑器关键帧参数（未解）。

**blob（32 B，固定）**：`mask = blob[0..1]`（样本 **0x0144**），`EVT_Sub_12238` 拆分：
mask 0x0144 = `0x100|0x40|0x4` → array0：mode 3（12 B = **3×f32**）@+4；array1：mode 3（12 B）@+16；array2：mode 1（4 B）@+28；array3/4 无。
代码读取：
- `BTL_Sub_1FC24(ch, local_110, 0)` → **array0[0..2] = 3D 坐标 (x,y,z)**（`BTL_Sub_1FB94(x,y,z,ch,p3)`）；
- `BTL_Sub_1FC94(local_10c[2], ch)` → **array1[2]**（`local_10c = out[1]`）→ `work+0x24`；
- `EVT_Sub_1FCA4(*local_108, ch)` → **array2[0]** → `work+0x28`。
样本：entry 10 TT[16] blob `44 01 00 00 | 00 00 00 00 00 00 00 00 00 00 00 00 | cd cc 4c 3f 00 00 00 80 00 00 00 80 | 00 00 00 00 00 00 80 3f` → 等等：按 mask 0x0144 拆分：array0 @+4 = **(0, 0, 0.8)**？——重算：+4..+15 = `00 00 00 00 00 00 00 00 00 00 00 00`（12 B = 0,0,0）；+16..+27 = `00 00 00 80 00 00 00 80 00 00 00 00` = (-0.0, -0.0, 0.0)；+28..+31 = `00 00 80 3f` = 1.0。**更正**：拆分顺序为 array0@+4、array1@+16、array2@+28。TT[16] → array0=(0,0,0), array1=(-0,-0,0), array2=1.0（`cd cc 4c 3f` 在 +0x0C 是上一字节？——TT[16] raw：`44 01 00 00 00 00 00 00 00 00 00 00 cd cc 4c 3f 00 00 00 80 00 00 00 80 00 00 00 00 00 00 80 3f`：+4..15 = `00*8 + cd cc 4c 3f` = **(0, 0, 0.8)**（+4=0,+8=0,+12=0.8）✓；+16..27 = `00 00 00 80 | 00 00 00 80 | 00 00 00 00` = (-0, -0, 0)；+28..31 = `00 00 80 3f` = **1.0**。→ array0=(0,0,0.8)，array1=(-0,-0,0)，array2=(1.0)。
TT[17] blob `44 01 00 00 | 5c af 90 c1 35 36 85 be a1 66 58 3f | 00 00 00 80 00 00 00 80 00 00 00 00 | 00 00 80 3f` → array0 = (-18.086, -0.260, 0.845)，array1 = (-0,-0,0)，array2 = 1.0。
TT[30] → array0 = (-17.95, 0.249, 0.1047)；TT[35] → array0 = (-18.0, 0, 0)；TT[40] → array0 = (-1.5, 0, 0.2)（`00 00 c0 bf 00 00 00 00 cd cc 4c 3e` → (-1.5, 0, 0.2)）✓。
→ **3D 坐标就是 array0（3 个 f32，世界坐标）**；array1[2] 与 array2[0] 为额外参数（推测为旋转/角度与尺寸/速度；未解）。

### 4.3 `EVT_Sub_12238` 通用向量拆分器（op0x0b/0x0d/0x08/0x0e?/0x05/0x06 共用）
签名：`int EVT_Sub_12238(int* out, uint mask, int ptr, int count)`（`08812238_EVT_Sub_12238.c`）。
- `count==0` → out[0..4]=0，`out+0x14=0`，返回 ptr。
- 否则 `out[0]=ptr`（数据基址 = 调用者传的 ptr，如 blob+4）；`out+0x14`(u8) = `mask&1?1 : mask&2?2 : mask&4?3 : 0`；`out+0x15` = `mask&0x10?1 : &0x20?2 : &0x40?3 : 0`；`out+0x16` = `mask&0x100?1 : &0x200?2 : &0x400?3 : 0`；然后：
  `ptr += out[0x14]*count*4; out[1]=ptr; ptr += out[0x15]*count*4; out[2]=ptr; ptr += out[0x16]*count*4;`
  `if(mask&0x1000){out[3]=ptr; ptr+=count*4;} else out[3]=0;`
  `if(mask&0x4000){out[4]=ptr; ptr+=count*4;} else out[4]=0; return ptr;`
- 即：`out[i]` = 第 i 个数组指针，元素大小 = mode×4 字节；**mask 必须按位解析**（0x1000/0x4000 各多一个 4B 数组）。`out+0x14..16` 保存三个 mode。
- 参数 `count` 对 op0x0b/0x0d 恒为 1；op0x08 用 `(s16)*(script+8)` 作子粒子数。

### 4.4 op 0x0b 行为（C 行 528-594 摘要）
- `phase==8`：`*(s16*)(script+6) = -1`（清通道槽）。
- `phase==0x10`（停止）：若 `script+6 >= 0`：`EVT_Sub_1F73C(EVT_Sub_1F798(0), *(u32*)(script+8)) == 1` → `EVT_Sub_1F6DC(EVT_Sub_1F798(*(s16*)(script+6)))`（把通道置停止态：`work+0x5a|=2; work+0x30=0; work+4=0x1900` 等）。
- `phase==0x2000`（更新）：若 `script+6 < 0` return；`EVT_Sub_1F73C(EVT_Sub_1F798(0), *(u32*)(script+8)) == 1` 时：`EVT_Sub_12238` 拆 blob → 位置/参数写入通道（`BTL_Sub_1FC24` / `BTL_Sub_1FC94` / `EVT_Sub_1FCA4`）。
- `phase&0x80 && phase&0x200`（进入+生效）：先清旧槽（若 `script+6>=0`）；再 `iVar20 = BTL_Sub_1F3F0(*(s16*)(EVS[*(s16*)(script+4)] + 6))`；若非 0：`*(u32*)(script+8) = *(u16*)(iVar20+2)`（令牌）并 `*(s16*)(script+6) = (short)((iVar20 - EVT_Sub_1F798(0)) >> 2) * 0x4851`（通道号换算式存疑，**未解**）；否则忽略。
- `phase&0x100`（离开）：若 `script+6>=0` 清槽（同上）。
- 辅助：`EVT_Sub_1F798(i)` = 通道 i 工作区指针（`i*0x2C4 + base`）；`EVT_Sub_1F73C(ch, id)`：`ch!=0 && id>=0 && id != *(u16*)(ch+2)` 时返回 used 标志；`EVT_Sub_1F6DC(ch)`：停止；`BTL_Sub_1FC24/BTL_Sub_1FC94/EVT_Sub_1FCA4`：写位置/参数。

---

## 5. op 0x10（宿主回调）

### 5.1 语义（`EVT_Sub_16264` case 0x10，C 行 864-880，逐行核实）
```c
iVar18 = (s16)*(node+0x10);          // 当前 key 索引（不是回调号！）
iVar19 = keys[iVar18];               // 当前 key 数据
if (phase & 0x200) {
    if (!(phase & 0x80)) {
        if (phase & 0x100)
            if (*(int*)(prog+0x4C)) (*(code**)(prog+0x4C))(iVar18, iVar19 + 0x1C);   // 离开：payload = key+0x1C
    } else if (*(int*)(prog+0x48))
        (*(code**)(prog+0x48))(iVar18, iVar19 + 0x0A);                                // 进入：payload = key+0x0A
}
```
- 回调在 **`prog+0x48`（enter）/ `prog+0x4C`（leave）**；`op0x10` 的 mask 是 `0xFFFFFFFF`（收到所有 phase），但只有 `phase&0x200` 才触发；enter 用 `phase&0x80`、leave 用 `phase&0x100`（互斥）。
- 回调签名：`void cb(int key_idx, void* payload)`；`key_idx` = 当前 key 索引（`node+0x10`，只在 `keys[]` 里取 payload，**不是**「回调号」）。
- 回调是**按 EVT entry 绑定**的：唯一写入者 `EVT_ExecEvsScript(entry_id, a1, enter_cb, leave_cb)`（`08815fb0_EVT_ExecEvsScript.c` L62-63/L70-71：`prog+0x4c = a3; prog+0x48 = a2`；`EVT_Sub_10E60` 清零）。调用点（`jal 0x08815fb0`）：
  | 调用点 asm | entry | enter/leave 回调 |
  |---|---|---|
  | 0x08854f5c | 5 | `0x08858C44` (`UI_Handler_UI_BTL_ENTER_READY_ANI`) |
  | 0x08854ffc | `*(s4)`（表驱动） | `0x08858C44` |
  | 0x08856d54 | `*(s3+8)`（表驱动） | `0x08858200` (`sub_8858200`) |
  | 0x08856f08 | 6 | `0x08857BF8` (`UI_Sub_57BF8`) |
  | 0x08858b10 / 0x08858bf0 | 9 / 10（0xa） | `0x08858200` (`sub_8858200`) |
  | 0x08859cf0 | 6 | `0x08857BF8` (`UI_Sub_57BF8`) |
  | 0x0885bd90 | `CGuide` 表（`*0x54(v0)`） | `0x08857FB0` (`Chara_Sub_57FB0`) |
  - 其它调用者：`Tbl_210BB0_Callback_8/11/16/1/25`、`CGuide__ctor_dtor_5BA64`（注册/重绑）。
  - entry 0/1/2/3/4/7/8/11..60 的绑定未逐一确认：0/1/2/3 用 `UI_Handler_UI_BTL_ENTER_READY_ANI` 或表驱动；6..8、38..60 的 callers 可能走 `CGuide`/`Tbl_210BB0`（**未解**）。从数据看 entry 38..60 的 payload 是 `(1,0,0,0)`/`(2,0,0,0)`，与 `sub_8858200` 的命令 1/2 完全吻合 → 38..60 应绑 `sub_8858200`；entry 6..9 的 `(1,0,0,0)`/`(3,2,0,0)` 对应 `UI_Sub_57BF8`/`Chara_Sub_57FB0` 类。

### 5.2 key（44 B）字段
| 偏移 | 类型 | 字段 |
|---|---|---|
| +0x00 | u32 | t0；+0x04 u32 t1 |
| +0x08 | u32 | 样本恒 `01 00 00 00`（=1；可能是"启用/版本"标志；**未解**） |
| **+0x0A** | **s16[] payload（进入时传）**：`[0]=命令号`，`[1..]=参数`；容器 18 B（+0x0A..+0x1B，最多 9 个 s16，实际用到 +0x14） | |
| **+0x1C** | **s16[] payload（离开时传）**：`[0]=命令号`，`[1..]=参数`；容器 16 B（+0x1C..+0x2B，8 个 s16） | |

数据样本（entry 10 TT[25]）：`00 00 00 00 | 3f 68 00 00 | 01 00 00 00 | 05 00 02 00 01 00 00 00 00*24`
→ 进入 payload（+0x0A）= `{0, 5, 2, 1, 0, 0, 0, 0, 0}`（命令 0、子命令 5、参数 2、参数 1）；离开 payload（+0x1C）= 全 0。
entry 10 TT[26]：K0 `… 01 00 00 00 | 04 00 00 00 01 00 00 00 00*24` → 进入 (0,4,0,1)；K1 → 进入 (0,4,0,0)。
entry 10 TT[27]：K0 进入 (0,9,0,1)；K1 进入 (0,9,0,0)。
entry 10 TT[10] 等（这些是 op0x07，不是 0x10）。entry 10 TT[25..27] 全部是 op0x10。
entry 2：keys 含 (3,0,0,0)、(0,1,0,0)、(10..13,0,0,0)；entry 4/5：(0,2,0,0)/(0,3,0,1)、(1,0,0,0)、(2,0,0,0)、(10,0,0,0)；entry 6..9：(1,0,0,0)、(3,2,0,0)；entry 38..60：(1,0,0,0)、(2,0,0,0)。

**分布统计**（203 keys / 143 TT / 44 B；按 `(s16@+0x0A, s16@+0x0C, s16@+0x0E, s16@+0x10)` 计数前 24）：`(0,4,0,1):30, (0,4,0,0):30, (1,0,0,0):29, (2,0,0,0):27, (0,5,2,1):26, (0,5,2,0):24, (0,7,0,0):6, (3,2,0,0):4, (0,9,0,1):4, (10,0,0,0):3, (0,3,2,3):2, (0,9,0,0):2, (0,7,255,255):2, (0,5,0,2):2, (0,8,0,5):2, (0,5,0,1):2, (3,0,0,0):1, (0,1,0,0):1, (11,0,0,0):1, (12,0,0,0):1, (13,0,0,0):1, (0,6,150,0):1, (0,2,0,0):1, (0,3,0,1):1`。

### 5.3 回调语义（已读到的）
- `sub_8858200`（entry 9/10 等）：`sVar1 = payload[0]`：
  - `1` → `*(u16*)(_DAT_84a20024 + 0x1aa) |= 0x8000`（置 UI 状态位）；
  - `2` → 清该位并重置 `_DAT_24E7024C/_DAT_24E70248`；
  - `3` → `*(int*)(_DAT_84a20024 + 0x1b0) = payload[1] << 5`；
  - 其它 → `uRam0883FF28 = 0xE7B50054`（错误码）；
  - `0` → 走后续分支（**未逐行展开**；entry 10 的 payload 多为 (0,4/5/7/8/9,…)）。
- `UI_Sub_57BF8`（entry 6）：要求 `payload[0] == 0`；`switch(payload[1])` case 1..5：1 → `UI_Sub_161F4(payload[2], DAT_08a0cf50)`；2/3 → `UI_Sub_54A24(payload[2])`（角色/位置/动画）；4/5 → 角色 flags/动画参数（**未展开**）。
- `Chara_Sub_57FB0`（CGuide 表）：`sVar1 = payload[0]`；`if (sVar1 == 1) …`（角色状态/换装；**未展开**）。
- `UI_Handler_UI_BTL_ENTER_READY_ANI`（entry 5 等）：`switch(payload[0])` 分派 UI 战斗入场动画（**未逐 case 展开**）。
- 结论：**能确定的是「回调触发时机 + payload 结构 + 回调函数归属」；各命令号的业务语义只解到上述程度**。预览器可把 payload 原样显示（命令号/参数），不需要执行它们。

---

## 6. op 0x07 及其它 op

### 6.1 op 0x07（PWM 特效）——简要字段表（复述 `evtops.md`）+ blob 状态布局
- 数据：374 TT / 1284 keys，key 恒 36 B；blob 恒 4 B；script 类型 `04`（20 B：`+4 s16 EVS 记录索引（kind 3）`、`+6 s16 PWM 槽号（初始 0..9）`、`+0x10 f32 1.0`）。
- key 36 B（按 `evtops.md`）：`+0x00 t0, +0x04 t1`；`+0x08 s16 alpha%（样本 100/60/40/…）`；`+0x0A s16`（样本恒 0）；`+0x0C..+0x16 motion 槽`（样本：`00 00`、`01 00`、`6e 00`(110)、`2b 01`(299)、`2c 01`(300)、`2d 01`(301)、`2e 01`(302)、`2f 01`(303) + 大量 `ff ff`；**−1 = 空槽**）；`+0x18..+0x22` 属性/标志位（样本 `ff…`/`00…`/`10 00 00 00`/`04 00 40 00` 等）。
- **blob 布局（本次补齐）**：`EVT_Sub_16264` case 7（C 行 92-245）把 `node+0xC`（blob）当 **`ushort*`** 用：`puVar24 = *(ushort**)(node+0xC)`：
  - `*puVar24 = 0`（进入时，行 125）；`*puVar24 = 0xffff`（结束/停止，行 184）；`*puVar24 = iVar7`（推进后的条目索引，行 189）；`*puVar24 = 0`（行 191）；
  - `uVar17 = *(u16*)((s16)*puVar24 * 2 + iVar11 + 0x10)`（行 159，按 `*puVar24` 索引读表）。
  → **blob 4 B = `{s16 当前状态/条目索引 @+0（初始 0 或 1，运行期写 0/0xffff/递增索引）；s16 保留 @+2}`**；**用 blob[0..1]（即 `*(s16*)blob`），不是 blob[2]**。EVS 记录索引来自 **script+4**（不是 blob）。数据样本：entry 10 TT[06] blob `00 00 00 00`；TT[18] blob `01 00 00 00`；entry 12 TT[05] `00 00 00 00`。
- case 7 行为概要：`phase==8`：`iVar18 = *(s16*)(EVS[script+4]+6)`（PWM 数据 id）；`PWMng_SubAlloc(0, iVar18, 1)` 分配槽，成功则 `flags |= 0x302`、对象 `+2 |= 0x40`、`+0x6C |= 0x8200`、`+0x90 = _DAT_24E70260`；`*(s16*)(script+6) = -1`；之后按 phase 更新/释放（`0x300` 等为对象 flags，不是 phase）。mask = 0x0298（0x200|0x80|0x10|0x08 位）。
- 依赖资产：EVS kind3 → `MDL_LoadByKindNo(id, 0)`（模型/特效数据）。**本数据中 op0x07/0x08 共享 kind3 记录**（entry 10 的 rec 0/1/2/5/6/7/9/12/13/15 等）；kind3 表本身是 `DAT_...` 运行时结构，id→GRP 的映射未解（模型/特效数据在 GRP 里可能是 PSC/PTC 等类型）。

### 6.2 op 0x08 / 0x09（2D/3D 精灵）与 op 0x05 / 0x06、op 0x01、op 0x11、op 0x0f
- **0x08 / 0x09**（374/… TT；共用 handler `0x08813EC0`；mask 0x3188；script 类型 `04` 同 op0x07；EVS kind 3）：`EVT_Sub_16264` case 8/9（C 行 246-527）：`obj = 槽表[script+6].field+0x10`；`phase&0x180` → 归还/入队；`phase==0x2000` → `EVT_Sub_12238` + 位置 `obj+8/+0xC/+0x10`、`+0x14`、op8 角度 `+0x60/+0x64`、缩放 `+0x58/+0x5C`、颜色 `+0x90`（ARGB，`_DAT_24E70260` 透明度因子）；op9 写 `+0x58/+0x5C` 缩放；子粒子（blob 中 stride 0x1C 记录，数量 `*(s16*)(script+8)`，`PWMng_SubAlloc` 子槽、`EVT_Sub_1125E8` 局部→世界）。blob 样本 entry 10 TT[07]：`44 11 00 00 …`（mask 0x1144 = 0x1000|0x100|0x40|0x4，与 `EVT_Sub_12238` 的 out[3]=0x1000 数组对应）。
- **0x05 / 0x06**（entry 10/12 各有 1 对；handler 0x08813A70/0x08813CBC，mask 0x2180；script 指向 `script[2]`（4 B `03 00 00 00`，无 EVS））：blob 用 `EVT_Sub_12238` 向量格式（op05 mask 0x0214：array0 3×f32@+4、array1 1×f32@+16、array2 2×f32@+20；op06 mask 0x0004：array0 3×f32）；key 与 op0x0d 同构（header 20 B + 24 B + n×参数；op05 n=1→76 B、n=2→100 B）。**语义未解**（样本：op05 (5,0,1)/(0.35)/(1,35) 或 (-17,0.65,0.3)/(0)/(1,60)；op06 (2.2,0,1) 或 (4,0,0.6)）——疑为场景/镜头/光照参数，预览器可先忽略或原样展示。
- **0x01**（61 TT，handler 0x08813760，mask 0x0903）：key 8 B 仅时间窗（如 entry 10 TT[00] `0..26687` 覆盖整条时间轴；entry 12 TT[00] 8 个 key 铺满）；blob 空。语义未解（疑时间轴根/场景标记，预览器可忽略）。
- **0x11**（9 TT / 18 keys；handler 0x08814200，mask 0x0083；key 12 B，blob 空）：`+0 t0, +4 t1, +8 s16, +0xA s16`。样本 entry 10 TT[01]：K0 `c0 17 00 00 ff 18 00 00 64 00 1e 00` → t 6080..6399, (100, 30)；K1 `00 19 00 00 7f 19 00 00 1e 00 1e 00` → (30, 30)。语义未解（疑短音效/音量淡入；**未解**）。
- **0x0f**（28 TT / 184 keys；handler 0x088141B0，mask 0x0280；key 16 B）：`+0 t0, +4 t1, +8 u32, +0xC u32`；见 §6.3。
- 其它 op 数量：op0x02/03/04/0A/12/15/16/17/18 本数据 0 条（handler 表有，未触发）。

### 6.3 op 0x0f（C 行 852-863）
```c
if (!(phase & 0x200)) return;
key = keys[node+0x10];
if (phase & 0x80) {
    uRam0883FF0C = *(u32*)(key+0xC);
    sRam0883FF10 = (s16)*(u32*)(key+4) - (s16)*(u32*)(prog+0x18);   // 相对当前时间
    uRam0883FF08 = *(u32*)(key+8);
}
```
→ 进入时把 `key+8`、`key+0xC` 和「t1 − 当前时间」写入全局 `0x08A50508/0x08A5050C/0x08A50510`（旧 C 的 0x0883FF08/0C/10）。数据样本 entry 10 TT[15]：key+8 = float 0.02 / 0.03 / 0.07 / 0.001…（`0a d7 a3 3c`=0.02, `8f c2 f5 3c`=0.03, `6f 12 03 3c`=0.008, `29 5c 8f 3d`=0.07, `6f 12 83 3b`=0.004）；key+0xC = float 1.0/2.0/1.0…。**全局消费方未解**（可能是镜头/屏幕震动/时间缩放参数）。

---

## 7. 总结表：预览器「能显示/能播放什么」+ 所需资产

| op | 预览器能显示 | 能播放 | 需要的外部资产 | 就绪度 |
|---|---|---|---|---|
| 0x01 | 时间轴标记（可忽略） | — | 无 | 低（语义未解） |
| 0x05/0x06 | 原样参数（场景参数未解） | — | 无（script 无 EVS） | 未解 |
| 0x07 | PWM 特效条目/时间窗；alpha%、motion 槽、属性位 | 动画状态（需 PWM 子系统） | EVS kind3 → MDL/特效数据（`MDL_LoadByKindNo`）；GRP 对应模型/粒子 | 字段高 / 渲染未解 |
| 0x08/0x09 | 精灵位置/角度/缩放/颜色（blob 向量） | 2D/3D 公告板 | EVS kind3 | 中 |
| **0x0b** | 3D 粒子位置 (x,y,z)（blob array0）、时间窗 | 粒子特效（BTL 通道） | EVS kind8 → PTC 粒子（`PTC_AllocParticleData(id)`）；`BTL_Sub_1F3F0` 的取数指针静态为 0 | 字段高 / 渲染未解 |
| **0x0c** | 2D 状态/关键帧：UV 矩形、半宽半高、贴图 id、帧表 | 帧动画（状态表 256 项） | EVS kind6 → **GRP.BIN[792] 等 SHTXPS 贴图**（`shtxps.py` 可解码；754 例外为 PSC6） | **高（可画出）** |
| **0x0d** | 2D 贴图：位置(x,y)、旋转、缩放(sx,sy)、颜色 RGBA、UV | 2D sprite 绘制 | 同 0x0c（贴图槽 + UV） | **高（可画出）** |
| 0x0e | 全屏纯色 fade（480×272，模式 0/1/2） | 淡入淡出（色1→色2） | 无 | **高（可画出）** |
| 0x0f | 3 个全局参数（未解） | — | 无 | 低 |
| **0x10** | 回调 payload（命令号+参数）、时间窗 | —（宿主逻辑；预览器只需列出） | 无（回调在引擎里；可按 entry 归属显示） | 高（触发/结构） |
| 0x11 | 2 个数值（未解） | 疑音效/淡入 | 无 | 未解 |
| 0x13 | BGM 表索引/阈值（本数据 0 条） | BGM | 2File44 BGM 表（静态 0） | 未解 |
| **0x14** | **音效/语音：表A 索引、音量%、声像%** | SE/语音（需 2File44 表 A + SE/VO 数据） | 2File44 表 A / 语音表（`0x08A3BDE0` 静态 0）；SE/VO 文件在 2File44 等归档 | 字段高 / id→cue 未解 |

**可离线还原的显示内容（建议预览器优先级）**：0x0e（fade）、0x0c+0x0d（2D 图，792 可显示、754 占位）、0x14（音效列表/时间窗，标注索引与 vol/pan）、0x10（回调列表）、0x0b（3D 粒子位置/时间窗）、0x07/0x08（参数列表）。

---

## 8. 未解问题清单（供后续）

1. **2File44 表 A/B**（`*(u32*)0x08A3BDE0/0x08A3BDE4`）：静态为 0；0x14 的 `+8` 索引→真实 SE/VO cue 的映射未解。建议运行时（savestate/内存）读这两个指针；同时可看 `SND_Sub_E3C0/SND_Sub_F648` 的语音/SE 判定表。
2. **0x0c 帧表自洽语义**（`b0/b1` 跳过 vs 时长、`key[8]` 循环位）与 blob 时间累加位置（`blob[2]` 在哪个函数递增）——本文按 C 的索引方式给语义，需照 C 复刻。
3. **op0x0d key 的数组划分**（n 个点后的 easing/时长/颜色数组）与 **op0x0b key** 的额外块；运行时都不读 key，仅影响编辑器级还原。
4. **GRP[754] = PSC6**：0x0c/0x0d 引用的贴图 754 不是 SHTXPS；是否另有贴图来源/重映射未解。
5. **2D 绘制回调** `0x088542E0` 的 packet 格式与 `0x441`/`0x1a0` 语义归 2D 子系统。
6. **op0x10 回调命令号语义**（`sub_8858200` 命令 0、`UI_Handler_UI_BTL_ENTER_READY_ANI`、`Chara_Sub_57FB0` 各 case）与 entry 0..4/6..8/11..60 的回调归属。
7. **op0x07 的 PWM 子系统**（`PWMng_SubAlloc`、对象结构 0x0882F6F0 槽表）与 **PTC 粒子数据**（`*(u32*)0x0883005C` 取数函数）。
8. **op0x05/0x06/0x11/0x0f/0x01** 的语义（样本已在 §6）。
9. **kind3 模型表**（`MDL_LoadByKindNo`）与 GRP 的映射；`EVT_Sub_156B8` 重映射表在本数据为空（恒等）。

---

## 附录 A：entry 10 与 entry 12 样例

> 完整 dump（全部 scripts、TT、key 头）在 `_research\out\dump10_12_b.txt`（由 `_research\dump10_12.py` 生成）；`out\tt_10_12.txt` 为 `sum_evt.py tt 10 12` 的紧凑 TT 表；`out\entry10.txt` / `out\entry12.txt` 为完整打印。
> entry 10：`n_scripts 27, n_tt 46, n_evs 2`。entry 12：`n_scripts 33, n_tt 56, n_evs 2`。

### A.1 entry 10 的 TT 一览（op/script/blob/keys）
| TT | op | script | blob | keys |
|---|---|---|---|---|
| 00 | 01 | 0 | — | 1 个 8 B（0..26687） |
| 01 | 11 | 0 | — | 5 个 12 B |
| **02** | **0c** | **20** | `00 00 00 00` | 1 个 1036 B（10112..13439） |
| **03** | **0d** | **20** | `12 12 00 00 00 00 dc 42 00 00 48 42 00 00 00 00 00 00 80 41 00 00 10 41 c0 80 ff ff` | 1 个 76 B（10112..13439） |
| **04** | **0c** | **21** | `00 00 00 00` | 1 个 1036 B（0..26687） |
| **05** | **0d** | **21** | `12 12 00 00 00 00 70 43 00 00 08 43 00 00 00 00 00 00 80 41 00 00 90 41 00 00 00 40` | 1 个 76 B（0..26687） |
| 06 | 07 | 1 | `00 00 00 00` | 1 个 36 B |
| 07 | 08 | 1 | `44 11 00 00 …` | 11 个（124/92/…） |
| 08 | 05 | 2 | `14 02 00 00 00 00 88 c1 66 66 26 3f 9a 99 99 3e 00 00 00 00 00 00 80 3f 00 00 70 42` | 20 个（100/76） |
| 09 | 06 | 2 | `04 00 00 00 00 00 8e c1 cd cc 4c bf cd cc 4c be` | 19 个（64/76） |
| 10 | 07 | 3 | `00 00 00 00` | 5 个 36 B |
| 11 | 08 | 3 | … | |
| 12 | 07 | 4 | `00 00 00 00` | 7 个 36 B |
| 13 | 08 | 4 | … | |
| **14** | **0e** | −1 | — | 10 个 20 B（见 §2.3） |
| 15 | 0f | −1 | — | 8 个 16 B |
| **16** | **0b** | **5** | `44 01 00 00 00 00 00 00 00 00 00 00 cd cc 4c 3f 00 00 00 80 00 00 00 80 00 00 00 00 00 00 80 3f` | 1 个 84 B（14336..15295） |
| **17** | **0b** | **12** | `44 01 00 00 5c af 90 c1 35 36 85 be a1 66 58 3f 00 00 00 80 00 00 00 80 00 00 00 00 00 00 80 3f` | 1 个 84 B（15040..16959） |
| 18 | 07 | 6 | `01 00 00 00` | 1 个 36 B |
| … | 08/07 交替（script 6..8/10/13/14/17） | | | |
| **24** | **0b** | **9** | `44 01 00 00 5c af 90 c1 …` | 1 个 84 B（14208..18047） |
| **25** | **10** | −1 | — | 1 个 44 B：`00 00 00 00 3f 68 00 00 01 00 00 00 05 00 02 00 01 00 00 00 00…` |
| **26** | **10** | −1 | — | 2 个 44 B：K0 `80 1f 00 00 7f 42 00 00 01 00 00 00 04 00 00 00 01 00 00 00 00…`；K1 `80 42 00 00 3f 68 00 00 01 00 00 00 04 00 00 00 00…` |
| **27** | **10** | −1 | — | 2 个 44 B：K0 `00 00 00 00 ff 4a 00 00 01 00 00 00 09 00 00 00 01 00 00 00 00…`；K1 `00 4b 00 00 3f 68 00 00 01 00 00 00 09 00 00 00 00…` |
| 28/29 | 07/08 | 10 | | |
| **30** | **0b** | **11** | `44 01 00 00 6f a3 8f c1 3b da 7e 3e 88 43 d6 3d …` | 5 个 84 B |
| 31/32 | 07/08 | 13 | | |
| 33/34 | 07/08 | 14 | | |
| **35** | **0b** | **15** | `44 01 00 00 00 00 90 c1 00 00 00 00 00 00 00 00 …` | 1 个 84 B |
| **36** | **0b** | **16** | `44 01 00 00 5c af 90 c1 35 36 85 be a1 66 58 3f …` | 1 个 84 B（9984..12671） |
| **37** | **0b** | **18** | 同上 | 1 个 84 B（10816..13567） |
| 38 | 07 | 17 | `00 00 00 00` | 1 个 36 B（13440..14719） |
| 39 | 08 | 17 | `44 11 00 00 …` | 1 个 92 B |
| **40** | **0b** | **19** | `44 01 00 00 00 00 c0 bf 00 00 00 00 cd cc 4c 3e …` | 1 个 84 B（6016..7999） |
| **41..45** | **14** | 22..26 | — | 16 B（见 §1.4） |

（省略的 18..23、28、29、31..34 为 07/08 对与 0b；详见 dump 文件。）

### A.2 entry 12 的 TT 样例
| TT | op | script | blob / keys |
|---|---|---|---|
| 00 | 01 | 0 | 8 个 8 B（0..28799 铺满） |
| **01** | **0c** | **17** | blob `00 00 00 00`；3 个 1036 B（1920..5631 / 12800..17279 / 19168..28447），key 帧表 `00 02 00 00 01 00 ff 00 …` |
| **02** | **0d** | **17** | blob `12 12 00 00 00 00 70 43 00 00 08 43 00 00 00 00 00 00 80 41 00 00 10 41 e0 ff ff 80` → (240,136),0,(16,16),色 e0 ff ff 80；7 个 key（76/76/100/76/100/76/100） |
| **03** | **0c** | **18** | blob `00 00 80 1e`；1 个 1036 B（0..28799），帧表 `00 01 00 00 01 00 ff 00 …` |
| **04** | **0d** | **18** | blob `12 12 00 00 00 00 70 43 00 00 08 43 00 00 00 00 00 00 80 41 00 00 90 41 00 00 00 40` → (240,136),0,(16,18),+0x18=`00 00 00 40`（2.0，见 §3.7 未解）；1 个 76 B（0..28799） |
| 05 | 07 | 1 | blob `00 00 00 00`；1 个 36 B |
| 06 | 08 | 1 | blob `44 11 00 00 …`；2 个（124/92） |
| **07** | **0e** | −1 | 10 个 20 B（见 §2.3） |
| 08 | 05 | 2 | blob `14 02 00 00 00 00 a0 40 00 00 00 00 00 00 80 3f c4 b8 b2 3e 00 00 80 3f 00 00 0c 42`；20 个 key（100 B / …） |
| 09 | 06 | 2 | blob `04 00 00 00 cd cc 0c 40 00 00 00 00 00 00 80 3f`；20 个 key（64/76 B） |
| 10 | 07 | 3 | blob `00 00 00 00`；9 个 36 B |
| … | （10..49：07/08/0b/0c/0d/0e/0f/10 混合） | | |
| **50..55** | **14** | 26,27,29,30,31,32 | 12/15/7/6/2/1 个 16 B；idx 样本 46,49,48,48,48,48（见 §1.4） |

### A.3 关键样例解码汇总
- **TT02/03（entry 10）**：0x0c（script20 → EVS rec19 → GRP[754]，项 0 UV=(97,1,30,30)，w/2=h/2=15）→ 0x0d blob：(110,50), angle 0, scale (16,9), color=(R c0,G 80,B ff,A ff→alpha 0x80，且 script+4≥0 使 RGB×0x80/0xff=(0x60,0x40,0x80))。
- **TT04/05**：0x0c（script21 → rec18 → GRP[792]，UV=(32,48,32,16)，w/2=16,h/2=8）→ 0x0d blob：(240,136), angle 0, scale (16,18), +0x18 标量 2.0（未解）。
- **entry 12 TT01/02**：script17 → rec12（GRP[754]）；0x0d blob：(240,136),0,(16,16), 色 (e0,ff,ff,80)。
- **entry 12 TT03/04**：script18 → rec13（GRP[792]）；0x0d blob：(240,136),0,(16,18), 2.0。
- **fade**：entry 10 TT14 / entry 12 TT07（见 §2.3）。
- **粒子**：TT16/17/24/30/35/36/37/40 的 array0 = 3D 位置（如 (-18.086,-0.260,0.845)）。
- **回调**：entry 10 TT25..27（payload 命令 0，子命令 4/5/9 等）；entry 38..60（命令 1/2）。

---

## 附录 B：复现脚本与产物（`D:\DSHWorkplace\EVTStudio\_research\`）

| 文件 | 作用 |
|---|---|
| `dump_evt.py` | 读 EVT.BIN 的通用 dump（EvtEntry） |
| `sum_evt.py` | `tt`/`scripts`/`op` 子命令：TT 统计、op 直方图、脚本↔TT 归属；`tt 10 12` → `out\tt_10_12.txt` |
| `dump10_12.py` | entry 10/12 详细 dump（scripts 全 hex、TT 表、key 内容）→ `out\dump10_12_b.txt` |
| `evs_dump.py` | 导出各 entry 的 EVS[0] 资源声明表（kind/id） |
| `evs6.py` / `evs_kindcheck.py` | op→EVS kind 引用统计、kind6 记录核对 |
| `keys_extra.py` | op0x0d/op0x0b 变长 key 统计与样本 |
| `stats_all.py` | 各 op key/blob 长度分布、0x14/0x10/0x0e 等字段统计 |
| `out\dump10_12_b.txt` | entry 10/12 完整 dump（102 KB，412 行） |
| `out\tt_10_12.txt` | entry 10/12 紧凑 TT 表 |
| `out\grp792.png` | **证据**：GRP.BIN[792] 解码出的 128×128 SHTXPS 贴图（`shtxps.py dump 792`） |
| `out\entry10.txt` / `out\entry12.txt` | 完整原始打印 |

常用命令（PowerShell）：
```powershell
& "C:\Program Files\Python313\python.exe" D:\DSHWorkplace\EVTStudio\_research\sum_evt.py tt 10 12
& "C:\Program Files\Python313\python.exe" D:\DSHWorkplace\EVTStudio\_research\dump10_12.py > D:\DSHWorkplace\EVTStudio\_research\out\dump10_12_b.txt
& "C:\Program Files\Python313\python.exe" D:\DSHWorkplace\eboot-re\tools\shtxps.py dump 792 D:\DSHWorkplace\EVTStudio\_research\out\grp792.png
& "C:\Program Files\Python313\python.exe" D:\DSHWorkplace\eboot-re\tools\shtxps.py header 792
```

---

## 附录 C：关键证据索引（文件:行 / 函数）

- `08816264_EVT_Sub_16264.c`：case 0x07 行 92-245；0x08/09 行 246-527；**0x0b 行 528-594**；**0x0c 行 595-713**；**0x0d 行 714-819**；**0x0e 行 820-851**；0x0f 行 852-863；**0x10 行 864-880**；0x13 行 881-921；**0x14 行 922-949**；0x17 行 950+；node 结构见该文件开头 & `08810f48_EVT_Sub_10F48.c`。
- `08817ea0_SND_Sub_17EA0.c` + asm 0x08817ea0：表 A/B 指针 `0x0882B7E0/0x0882B7E4`（= label `0x08A3BDE0/4`）；`SND_PlaySe(id, key[0xA]*10, key[0xB]*10)`。
- `0881f3f0_BTL_Sub_1F3F0.c` + asm：0x0883005C（取数函数指针，静态 0）、0x08830064/68/6C/72；错误串 `"particle data is NULL.[%d]"`。
- `08812238_EVT_Sub_12238.c`：通用向量拆分器（§4.3）。
- `088157f0_EVT_LoadDatFile.c`：EVS[0] 装载（kind 1/3/6/8；重映射；槽表 P+0x0C）。
- `0880b584_TEX_RegistGrpAsset.c`、`0880b3c4_TEX_LoadSHTXPS.c`、`fsys.py`：kind6 → `FSYS_SafeReadFile(0, id)` = **GRP.BIN[id]**。
- `08815fb0_EVT_ExecEvsScript.c`：prog+0x48/4C 写入（op0x10 回调绑定）。
- `08810d74`（EVT_Sub_10D74）、`0x08A1099C` handler 表、`0x08A3B724` mask 表（`evtops_verify.py handler` 实测）。
- 相位调用点：`FUN_08815374`(0x20)、`EvtMapPrg_Sub_154F8`(0x1000)、`EvtMapPrg_Sub_15B88`(0x20)、`Tbl_Sub_15E9C`(0x10)、`EVT_Sub_10E60`(8)。
- 2D 绘制回调：`FUN_08815710`（P+0x238）、`0x088542E0`（存包到 0x84A20024+…）、`Tbl_210BB0_Callback_8/11`。
- `evtops.md`：op0x07/0x0b/0x0c/0x0d/0x0e/0x0f/0x10/0x11 的静态契约（本文大部分已与 C/asm 复核；**0x0b「3D 音效」旧结论已按 §4 修正**）。
