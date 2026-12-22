# EVTStudio 音频资产解析规格（audio_spec.md）

> 适用游戏：《魔法禁书目录》PSP 汉化版 `UJS00329`（日版 `toaruPSP` 同构）。
> 配套原型：`D:\DSHWorkplace\EVTStudio\_research\audio_proto.py`（纯 Python 3.13 标准库，自包含，2,201 行）。
> 自测状态：`113 项通过 / 0 项失败`（结果日志：`_research\out\selftest_result.txt`）。
> 本文档所有偏移、数值均为实测；「0 基/1 基」均按文中说明。

---

## 1. 输入资产清单

| 资产 | 路径 | 大小 | 说明 |
|---|---|---|---|
| DAT.BIN（CN） | `E:\PPSSPP\魔法禁书目录系列\魔法禁书目录[苏帕尔莎汉化组]\UJS00329\UJS00329\PSP_GAME\USRDIR\DAT.BIN` | 595,968 B | 60 个成员，Shade LZ/RLE 压缩；成员 m ↔ 解包 `2File(m-1)` |
| DAT.BIN（JP） | `E:\PPSSPP\魔法禁书目录系列\toaruPSP\PSP_GAME\USRDIR\DAT.BIN` | 591,872 B | 容器头 block/unit 不同（`2048/32`）；57/60 成员与 CN 逐字节一致，差异成员 `[15, 29, 39]`（文本/资源） |
| 解包 DAT 目录 | `E:\PPSSPP\魔法禁书目录系列\魔禁PSP解包\DAT\2File0(UNKNOWN).bin` … `2File59(UNKNOWN).bin` | — | 仅用于自测逐字节对照；运行时不需要 |
| PSPSND（修复版） | `E:\PPSSPP\魔法禁书目录系列\魔禁PSP解包\PSPSND\PSPSND_mod_fixed.BIN` | 149,809,152 B | **运行时推荐**：修了 section 0/19/21/25 的 23 个坏样本（见 §11.2） |
| PSPSND（原版） | `E:\PPSSPP\魔法禁书目录系列\魔禁PSP解包\PSPSND\PSPSND.BIN` | 149,792,768 B | CSV 对照基准 |
| PSPBGM | `E:\PPSSPP\魔法禁书目录系列\魔禁PSP解包\PSPBGM\PSPBGM.BIN` | 22,953,984 B | 40 轨 ATRAC3（AT3），44100 Hz/2ch |
| at3tool | `D:\DSHWorkplace\bgm_work\at3tool.exe` | — | 外部 ATRAC3 编解码器（BGM 解码用，非纯 Python） |
| 对照 CSV | `D:\DSHWorkplace\IndexPSPSNDEditor\docs\dat12\DAT12_to_PSPSND.csv` / `DAT12_to_PSPBGM.csv` | 3026+1 行 / 40+1 行 | 仅自测用（`sndnames` 反推结果）；PSPSND CSV 由**原版**生成 |

自测输出目录：`D:\DSHWorkplace\EVTStudio\_research\out\`（`cue_*.wav`、`bgm_00.at3/.wav`、`bgm_11.at3/.wav`、`selftest_result.txt`）。

---

## 2. 通用容器：「5×u32 头 + 条目表 @0x14」

DAT / PSPSND / PSPBGM（以及同族 GRP/FARC/ADV/EVT.BIN）统一为：

```
0x00 u32 count      条目数
0x04 u32 block      偏移对齐单位（字节）
0x08 u32 unit       大小对齐单位（字节）
0x0C u32 shift      偏移右移位
0x10 u32 mask       大小掩码
0x14 u32 entry[0]   （第 i 个条目在 0x14 + 4*i；i 为 0 基）
...
offset = (entry >> shift) * block
raw_size = (entry & mask) * unit
```

**重要勘误**：多份旧资料/旧工具（`eboot-re/tools/psnd.py`、`bgm.py`、`fsys.py`、`eboot-re/docs/10_data_files.md`、`15_assets_full.md`、`18_evt_deep_dive.md`、`16_...` 等）把条目表写成 `@0x1C`，并把 `@0x14/@0x18` 当成额外头字段 —— 这是**错的**：`@0x14` 就是条目 0。`psnd.py` 还把条目读成 u64（`<Q`）导致全表错位。`psnd.cpp`（IndexPSPSNDEditor）与 `audio_proto.py` 的 `@0x14`/u32 才是正解，已用 `indexpspaudio.exe list --seg` 逐项验证。

各文件实测头：

| 文件 | count | block | unit | shift | mask | 文件大小 | 备注 |
|---|---|---|---|---|---|---|---|
| DAT.BIN CN | 60 | 0x800 | 8 | 17 | 0x1FFFF | 595,968 | 成员 1 基：`e=u32@(0x14+4*(m-1))` |
| DAT.BIN JP | 60 | 0x800 | 32 | 17 | 0x1FFFF | 591,872 | |
| PSPSND（原版） | 2125 | 0x800 | 64 | 15 | 0x7FFF | 149,792,768 | section 0 基 = 条目 i；条目 2124 为 PPEF 尾标记 |
| PSPSND（修复版） | 2125 | 0x800 | 64 | 15 | 0x7FFF | 149,809,152 | 同头；section 19 起偏移 +0x4000 |
| PSPBGM | 40 | 0x800 | 16 | 18 | 0x3FFFF | 22,953,984 | track i 0 基 = 条目 i（0..39） |
| （参照）EVT.BIN | 63 | 0x800 | 8 | 17 | 0x1FFFF | — | 同族，仅供后续 EVT 解析参考 |

> 说明：所谓「header 7×u32 / 5×u32」的差异只是把条目 0/1/2 误当成了头字段。真正的头只有 5 个 u32。

---

## 3. DAT.BIN 容器与 Shade LZ/RLE 编解码

### 3.1 容器
- 头 5×u32（CN：`(60, 0x800, 8, 17, 0x1ffff)`）；条目 1 基：`e = u32@(0x14 + 4*(m-1))`。
- `off = (e >> 17) * 0x800`，`raw_size = (e & 0x1FFFF) * 8`；成员数据为 `data[off:off+raw_size]`，经 Shade 解压得到成员。
- 实测：成员 1 @0x800（raw 336 → 28 B）、成员 2 @0x1000（raw 336 → 28 B）、成员 3 @0x1800（raw 272 → 14,908 B）；成员 45 = 540 B（EVT 声音表）、成员 11 = 48,896 B（DAT10 cue 表）；60 个成员解压后合计 1,080,184 B。
- **成员 m ↔ 解包 `2File(m-1)` 逐字节一致（60/60）**：m45↔2File44、m11↔2File10、m1↔2File0。

### 3.2 Shade codec（`shade_decode` / `shade_encode`）
参考 `D:\DSHWorkplace\_scratch\newmap\codec.py` 的 `decode`/`encode`；`audio_proto.py` 用纯 Python 重写（无第三方依赖、无 16 MiB 硬上限之外的假设，`limit=1<<24` 可调）。

解码 token（`src[pos]` 为 `c`）：
| 条件 | 含义 |
|---|---|
| `c == 0` | 结束（返回已解数据） |
| `c & 0x80` | **LZ 回引**：`dist = ((c & 0x1F) << 8) | next`；`len = ((c >> 5) & 3) + 4`；随后当下一字节 `b` 满足 `(b & 0xE0) == 0x60` 时，`len += b & 0x1F`（可连续多个扩展字节，每个 +1..31）；从 `out[-dist]` 逐字节复制 `len` 次（可重叠） |
| `c & 0x40` | **RLE**：`len = (c & 0x0F) + 4`；若 `c & 0x10` 则 `len = (((c & 0x0F) << 8) | next) + 4`；重复 `next` 字节 `len` 次 |
| `c & 0x20` | **长字面量**：`len = ((c & 0x1F) << 8) | next`；复制随后 `len` 字节 |
| 否则 | **短字面量**：`len = c & 0x1F`（1..31）；复制随后 `len` 字节 |

- `shade_decode(src, *, limit=1<<24) -> bytes`：越界/非法 token 抛 `ValueError`；对 60 个真实成员、codec.py 生成的流均正确。
- `shade_encode(data, *, max_window=256, min_match=4, max_match=131) -> bytes`：**贪心、非最优、与官方编码器不逐字节一致**，只保证 `shade_decode(shade_encode(x)) == x`。只输出 LZ 回引（len 4..131；base 4..7 + 扩展 0x60|1..31）与短字面量（1..31），不产生 RLE/长字面量 token；结尾补 `0`。
- 实测：`2File45` 540→527 B；`2File10` 48,896→15,195 B（0.07 s，31.1%）；全 0 4096→192 B；0x11×5000→234 B；伪随机 2000→2066 B（略膨胀）；8 组合成数据往返全过。
- 参考 `codec.py` 的 `encode` 用 7B 基础 + 0x60 扩展 + RLE，输出 15,310 B（48,896 B）；两者生成的流本解码器都能解。

---

## 4. EVT 声音表（DAT 成员 45 = 2File44，540 B）

### 4.1 Shade 表结构（DAT 2File 家族通用）
```
+0x00 u32 n_sections
+0x04 u32 reloc_off        # 重定位表偏移（本表为空：count=0，仅 4 字节 0）
+0x08 u32 hdr_size = 0x0C + 8*n_sections
+0x0C     n_sections × { u32 off, u32 count }   # off 为相对文件/自身起始的字节偏移
```
EVT 表：`n_sections=2, reloc_off=0x218, hdr_size=0x1C`；sections = `[(0x1C, 4), (0x24, 250)]`；reloc 表 @0x218 仅 4 字节 0（文件总长 0x21C = 540）。

### 4.2 内容
- `+0x1C`：**table0 = 4×i16 BGM 槽位** = `[11, 13, 12, 0]`。
  对照 `DAT12_to_PSPBGM.csv`（track 0 基）：`11=BGM_INDEX_FINISH`、`13=BGM_INDEX_BTLLOST`、`12=BGM_INDEX_BTLWON`、`0=BGM_INDEX_TITLE`（槽位语义：终结技 / 战败 / 胜利 / 标题）。
- `+0x24`：**table1 = 250×i16 SE/语音索引表**（`idx → cue id`；值 `0` 为末尾哨兵（1 个：idx249），值 `1` 为占位/静音项（30 个）；不同取值 221 种）：

```
idx  0.. 19:  59   60   61   63   64   65   66   67   68   69   70   71   72   73   74   76   77   78   79   80
idx 20.. 39:  81   82   83   84   85   86  178   58   62    1 1129 1130 1131  201  202  547  194  195  203  204
idx 40.. 59: 1139 1140 1141  217  218  219  213  214  215  216 1149 1150 1151 1152  313  309  312  317  318  319
idx 60.. 79: 1160 1161 1162 1163  244  247  248  251  252  246 1171 1172 1173    1  233  232  228  236  230    1
idx 80.. 99: 1181 1182 1183  260  261  262  271  272  273  274 1191 1192 1193 1194    1  280  281  282  283  284
idx100..119: 1202 1203 1204  863  292  293  295  296  297    1 1212  901    1  327  328  330  331  332  333  334
idx120..139: 1220 1221  924  925  930  916  349  352    1    1 1229 1230    1    1  363  364    1    1    1    1
idx140..159: 1238 1239 1007  379  374  378  383  382 1006    1 1247 1248 1249 1250  386  393  394  395  385    1
idx160..179: 1258 1259 1260 1261  401  402  411  410  412    1  388  387  392 1029 1021 1030 1031  633  634  960
idx180..199:  961  962  963  964  965  966  967    1    1    1    1    1    1    1    1    1    1    1    1    1
idx200..219: 2889 2890 2891 2892 2893 2894 2895 2896 2897 2898 2899 2900 2901 2902 2903 2904 2905 2906 2907 2908
idx220..239: 2909 2910 2911 2912 2913 2914 2915 2916 2917 2918 2919 2920 2921 2922 2923 2924 2925 2926 2927 2928
idx240..249: 2929 2930 2931 2932 2933 2934 2935 2936 2937    0
```

- 关键项：`idx15→76`、`idx165→402`、`idx30..32→1129..1131`、`idx40..42→1139..1141`、`idx26..29→178,58,62,1`、`idx33..35→201,202,547`、`idx249=0`（哨兵）、`idx246..248→2935..2937`。
- 交叉验证：`idx15→cue 76→sec 11 rec 0`（SE_HIT_ELECTRIC_A）；`idx165→cue 402→sec 46 rec 1`（SE_MUGI_ATK_LASER_MONO）；`idx30→cue 1129→sec 241 rec 0`（VCE_TOMA_FIN_0）；`idx33→cue 201→sec 21 rec 6`。
- **运行时语义**：EVT 脚本的「播放 SE/语音(idx)」即 `cue = table1[idx]`（用 cue→音频解析取音频；`1` 视为占位静音，`0` 为越界哨兵）；BGM 槽位 `table0[slot]` 为 PSPBGM track 索引（0 基）。`table1` 长度 250 是硬编码槽位数（`0x24 + 250*2 = 0x218 = reloc_off`）。
- 注意：本表**不是** 1 基；`idx` 直接就是数组下标。EVT 脚本中若出现 `>=250` 的索引应视为非法。

---

## 5. DAT10 cue 表（DAT 成员 11 = 2File10，48,896 B）

### 5.1 头部 7×u32（`parse_shade_table`）
```
0x00 u32 n_sections = 2
0x04 u32 reloc_off  = 0xBEFC      # 重定位表：u32 count = 0（+4 字节 0，文件末尾）
0x08 u32 hdr_size   = 0x1C
0x0C u32 sec0_off   = 0xBC6C ; 0x10 u32 sec0_count = 41   # BGM 属性表
0x14 u32 sec1_off   = 0x1C   ; 0x18 u32 sec1_count = 3013 # cue 表
```
（文件长 0xBEFC + 4 = 48,896 B，与 `0xBC6C + 41*16 = 0xBEFC` 吻合。）

### 5.2 cue（`@0x1C`，3013 条，每条 16 B = 8×u16）
| 偏移 | 字段 | 说明 |
|---|---|---|
| +0 | `section_id` u16 | PSPSND section 号，**1 基**（`0xFFFF` = 无 section 哨兵） |
| +2 | `kind` u16 | `0` = SE/环境音（509 条）；`1` = 语音（2504 条） |
| +4 | `prgno` u16 | 程序号；全表恒 0（本作每 section 只有 1 个程序） |
| +6 | `note` u16 | SE：音符值（匹配 tone 的 note 区间）；语音：**直接是 PPVA 记录号** |
| +8 | `unk8` u16 | 恒 0 |
| +10 | `volume` u16 | 100（2068 条）/ 200（944 条）/ 0（1 条：无 section 哨兵那条） |
| +12 | `pitch` u16 | 127 = 原速（1321 条）；110（1561）、0（59）、1（30）、50（20）、125（7）、115（6）、120（2） |
| +14 | `unk14` u16 | 恒 0 |

示例：`cue[0]=(1,0,0,36,0,100,120,0)` SE_SYS_CMN_CURSOR；`cue[1]=(1,0,0,37,0,100,102,0)`；`cue[2]=(1,0,0,38,0,100,85,0)`；`cue[60]=(7,0,0,38,0,100,127,0)` SE_HIT_BLOW_C；`cue[76]=(12,0,0,36,0,100,127,0)` SE_HIT_ELECTRIC_A；`cue[201]=(22,0,0,39,0,200,127,0)` SE_TOMA_ATK_IMGBRK_PUNCH；`cue[402]=(47,0,0,37,0,100,127,0)` SE_MUGI_ATK_LASER_MONO；`cue[546]=(54,1,0,20,0,200,127,0)` VCE_CHRSEL_ACEL2；`cue[1129]=(242,1,0,0,0,100,127,0)` VCE_TOMA_FIN_0。
- 语音 cue 的 note（记录号）分布：`{0:1896, 1:132, 2:48, 3:48, 4:34, 5:34, 6:34, 10:18, 11:18, 12:18, …}`。
- SE cue 的 `section_id` 范围 1..233（缺 [51..63] 等）；语音 cue 的 `section_id` 范围 53..2124。
- `section_id=0xFFFF` 的 cue 仅 `[3012]`（kind 0，名字为控制字符 `\x02`；解析为「无 section」）。
- 注意：cue 表**没有**「cue id → 名称」字段；名称由 `2File12`（成员 13，78,704 B）+ 语音/SE 名称表与 `DAT12_to_PSPSND.csv` 提供（见 `indexpspaudio sndnames`）。EVT 只按 `idx→cue id` 直接引用。

### 5.3 BGM 属性表（`@0xBC6C`，41 条 × 16 B = 8×u16）
- 第 i 条（i=0..39）= `(i+1, 0, 0, 455, 0, 0, 0, 0)`，即 `{bgm_id=1..40, kind=0, prg=0, note=455, 0,0,0,0}`；第 41 条（i=40）= `(0xFFFF, 0, 0, 0, 0, 0, 0, 0)` 结束哨兵。
- 与 SND_Init 的 BGM 属性表结构一致（记录号 0 基、0x10 步长、0xFFFF 终止）。
- BGM 名称/轨道：`DAT12_to_PSPBGM.csv`（track 0..39 0 基）：`0 TITLE, 1 MENU, 2 CHRSEL, 3..9 BTL01..07, 10 TRAINING, 11 FINISH, 12 BTLWON, 13 BTLLOST, 14 VS, 15 LOADEND, 16 ENDING, 17..34 ADV01..16(部分编号), 35..39 DUMMY`；EVT `table0=[11,13,12,0]` 即 FINISH/BTLLOST/BTLWON/TITLE。

---

## 6. PSPSND.BIN 容器与 section 结构

### 6.1 容器
- 头 = `(2125, 0x800, 64, 15, 0x7FFF)`；条目表 `@0x14`；`entry(i) = u32@(0x14 + 4*i)`，i=0..2124（0 基）；`start = (e>>15)*0x800`，`raw_size = (e&0x7FFF)*0x40`。
- **PSPSND 条目 index = section_id − 1**（0 基）。`indexpspaudio` 的 `--seg N` 即此 0 基 index；`sndnames` 打印的 `section N` 也是 0 基。
- 有效 section 数 = **2124**（条目 0..2123）；末尾条目 2124（@0x8EDE000，raw=64 B）为 `PPEF` 尾标记（magic `b"PPEF\x00\x00\x00"`，无 PPHD），必须跳过。
- 条目内布局（`start` 为条目偏移）：
  - `entry[0x00..0x20]` 条目头：`+0 nblk=2`、`+4 desc1 u32`、`+8 desc2 u32`。
  - `reg_off = (desc1 >> 16) * 0x20`（本作恒 0x20）、`reg_len = (desc1 & 0xFFFF) * 0x20`；`reg = entry[reg_off : reg_off+reg_len]`，以 `PPHD` 开头。
  - `audio_base = start + (desc2 >> 16) * 0x20`；`desc2_len = (desc2 & 0xFFFF) * 0x20`。本作 2124 个 section 的 desc2 全部有效（`desc2_ok=True`，未触发 tail 回退）。
  - section 结束位置 = 下一条目 `start`（最后一条为容器末尾/文件尾）。
- `psnd.cpp` 的原则（已验证与本实现一致）：`desc2_ok = d2off>=0x20 && d2off<clen && d2len>=0x20 && d2off+d2len<=clen && max_end<=d2len`；否则音频基址回退为 `start + (clen - max_end)`（本作未用到）。仅接受 `start+0x20` 处 magic 为 `PPHD`（或 PPEF 跳过）的条目。

### 6.2 节点头（全部偏移相对 `PPHD` = `start+0x20`）
```
PPHD @+0x00: magic "PPHD"; +0x04 = 0x38; +0x08 = 0x00010000; +0x0C = -1
     +0x10 = pppg_off（相对 PPHD）; +0x14 = pptn_off; +0x18 = ppva_off
```
- `PPPG`（程序组，通常 `@PPHD+0x40`）：`+0x20` 起 128 个 u32 槽位（`0xFFFFFFFF` 空）；槽 0 → 程序记录偏移（相对 PPHD，通常 `0x260`）。
  - 程序记录：`+0x00 u32 n_tones`；`+0x04..0x0C = -1`；`+0x10` 起 `n_tones × u32 tone 索引`（**绝对 tone 号** = `tbase + 槽内序号`）。解析为 `Program(slot, pphd_offset, tone_ids)`。
  - **2124 个 section 全部有且仅有 1 个程序（槽 0）**；`prgno` 全 0。cue 解析以「全部 PPTN tone 区间匹配」为准（与 `snd_cues.cpp` 一致）；程序表仅用于把 tone 号映射到记录——本作全量 tone 列表与程序 tone 列表对 3013 条 cue 的结果 0 差异。
- `PPTN`（tone 表）：`{magic "PPTN", size, recsz=0x60, -1, tbase@+0x10, tlast@+0x14, -1, -1}`；tone 记录在 `PPTN + 0x20 + 0x60*(k - tbase)`，`k = tbase..tlast`；**`tbase` 非 0 仅 3 个 section：26（=2）、41（=1）、42（=1）**；`tlast` 为该 section 最后 tone 号。
  - `Tone` 记录字段（实测）：`+0x00 u32 record`（PPVA 绝对记录号；`0xFFFFFFFF` = 占位/无效，高 16 位也是 0xFFFF）、`+0x04 u16 volume`（100/64/0，占位 0xFFFF）、`+0x10 u16 note_lo`、`+0x14 u16 note_hi`（占位为 0xFFFF）、`+0x20` 附近为 pan/vol 等（4096）、`+0x30` 为 key 等。解析只用 `record`、`note_lo`、`note_hi`。
  - 全库 3514 个 tone（含 16 个占位全 FF 记录）；占位记录所在 section：29(1)、33(4)、34(1)、35(1)、36(2)、42(2)、43(4)、46(1)。
  - 程序 tone 列表 ≠ 全部 tone 的 section（恰好 = 含占位 tone 的 8 个）：29、33、34、35、36、42、43、46，程序表只是跳过占位记录（例：sec29 程序 ids `[0,1,2,3,5]`；sec33 `[0,5,6,7,8]`；sec42 `[1,3,4,6,7,8]`；sec46 `[0,1,2,4,5,6,7]`）。
- `PPVA`（样本记录表，voice 数据索引）：`{magic "PPVA", size=0x18+N*0x10, recsz=0x10, -1, base@+0x10, last@+0x14, -1, -1}`；记录物理槽 `PPVA + 0x20 + 0x10*(k - base)`，`k = base..last`（**记录号绝对，索引要减 base**）。
  - **`base=1` 仅 4 个 section（0 基）：`20 (base=1,last=4)`、`24 (1,6)`、`41 (1,4)`、`42 (1,8)`**；其余 2120 个 `base=0`。`last` 是最大记录号（含空洞记录）：sec0 last=15 只有 9 条有效（缺 1,6..11）；sec24 last=6 有效 `[1,2,3,5,6]`（缺 4）；sec42 last=8 有效 `[1,3,4,6,7,8]`（缺 2,5）；`base=1,last=4` 表示记录号 1..4（4 条）。
  - 每条记录 16 B（4×u32）：`{offset, rate, size, 0xFFFFFFFF}`。`offset` 相对 `audio_base`；`abs = audio_base + offset`；`size` 恒为 16 的倍数且 >0；`rate` 见下。
  - 有效记录判定（与 `psnd.cpp`/`snd_cues.cpp` 对齐）：记录槽存在（`base <= record <= last`）、`offset != 0xFFFFFFFF`、`size != 0`、`abs + size <= section_end`、`rate` 不为 0/0xFFFFFFFF（本作无异常 rate）。`real_index` = 该记录在该 section 有效记录按记录号升序中的序号（0 基）；`indexpspaudio` 的 `--idx` 用记录号 `record`（绝对），如 `--seg 42 --idx 7`、`--seg 20 --idx 2`。
- 样本数据：`audio_base` 起为 PS-ADPCM（VAG）4bit mono 数据；一条记录一块连续区间。

### 6.3 全库统计（已与 `indexpspaudio` / `psnd.cpp` / CSV 对齐）
- 有效样本 **2923** 条；`size` 合计：原版 **145,597,984 B**（9,099,874 个 16B 块），修复版 **145,614,272 B**（9,100,892 块）；名义采样 = 块数×28 ≈ 2.548 亿。
- 采样率分布（修复版）：`32000×1890, 16000×973, 22050×47, 24000×4, 28000×2, 26000×1, 22045×1, 18000×1, 16006×1, 15997×1, 15991×1, 15996×1`。（异常 rate 位于：sec5 rec1=22045、sec46 rec0=16006、sec47 rec1=15997、sec184 rec12=15991、sec206 rec0=15996；解码/时长计算直接用记录里的 rate。）
- 最小样本 64 B（4 块）：`(sec0 rec12), (20,1), (25,4), (27,0), (32,7), (184,0)`。
- 块 flags 语义（**实测**，非 `psnd.cpp` 旧注释）：
  - `0x00` 普通块（多数）；`0x01` 倒数第 2 块标记（每个样本最后完整块的前一块；原版 2,909 个 / 修复版 2,912 个样本各 1 个）；`0x02` 循环体块（`0x06` 之后直到 `0x03` 之前）；`0x06` 循环起点块；`0x03` 循环终点块（样本最后一块，解码后停止）；`0x07` 单次播放终止块（**跳过该块、不输出其 28 采样**）；`0x04` 仅原版 6 个样本的第 2 块出现（非法值，`snd_cues.cpp` 不识别；`mod_fixed` 已清为 0x00）。
  - 原版 flags 全量：`{0x00:9,078,885, 0x01:2,909, 0x02:15,141, 0x03:10, 0x04:6, 0x06:10, 0x07:2,913}`；2913 个 0x07 全部在样本最后一块；0 个提前/中途 0x07；首块 flag 恒 0。
  - 修复版：`{0x00:9,079,906, 0x01:2,912, 0x02:15,141, 0x03:10, 0x06:10, 0x07:2,913}`；`last7=2899`、`early7=14`（重编码样本把 0x07 提前，随后 2 块 0 填充；0x07 之后全 0 块，解码跳过 0x07 即停，结果与 CLI 一致）。
  - 带循环点（`0x06→0x03`）样本 10 个：`(5,1) 22045Hz [1198..2378]`、`(25,7) 16000 [130..694]`、`(28,4) 16000 [772..1093]`、`(33,6) 16000 [392..1116]`、`(46,0) 16006 [513..1335]`、`(47,1) 15997 [513..1334]`、`(47,3) 16000 [880..1819]`、`(184,11) 16000 [1681..3109]`、`(184,12) 15991 [389..1177]`、`(206,0) 15996 [1..1106]`。`loop_start/loop_end` 是**解码后的采样帧号**（0 基；`loop_start` = 0x06 块的首采样；`loop_end` = 0x03 块的末采样，含）。循环播放 `[loop_start..loop_end]` 段。
- desc2/音频基址示例：`sec 241`（0 基）：`start=0xB59800 end=0xB6A800 content_len=0x10D00 desc2_off=0x360 desc2_len=0x109A0 audio_base=0xB59B60`；唯一记录 `rec0 off=0 rate=32000 size=67984 abs=0xB59B60`。`sec 0`：`start=0x2800 end=0x1A800 audio_base=0x3100`，9 条有效样本（记录 0,2,3,4,5,12,13,14,15；`last=15`）：
  | rec | off | rate | size | 备注 |
  |---|---|---|---|---|
  |0|0|22050|528|SE_SYS_CMN_CURSOR|
  |2|528|16000|12224|SE_SYS_CMN_OK（off 528 非对齐！）|
  |3|12752|22050|28528|SE_SYS_CMN_OK2|
  |4|41280|22050|28528|（cue2 第二个命中）|
  |5|69808|16000|3888|SE_SYS_CMN_CANCEL|
  |12|73696|16000|64|SLIDE（4 块，flags 0,0,1,7）|
  |13|73760|26000|3696|WINDOW_OPNE|
  |14|77456|22050|14528|CURSOR_MAIN|
  |15|91984|22050|3520|ERROR|
- 条目偏移示例（mod_fixed）：sec 0 @0x2800、sec 1 @0x1A800、sec 2 @0x1C800、sec 3 @0x32000、sec 241 @0xB59800、sec 242 @0xB66800；原版 sec 241 @0xB55800（section 19 之前一致，19 起 +0x4000）。

---

## 7. cue → 音频 解析语义（`resolve_cue`）

### 7.1 算法（与 `snd_cues.cpp` / `indexpspaudio sndnames` / CSV 完全一致）
```
cue = cue_table.cues[cue_id]            # 0 ≤ cue_id < 3013
if cue.section_id == 0xFFFF: → 无 section（state = no-section）
sec = psnd.sections[cue.section_id - 1] # 0 基 index
if cue.kind == 1 (语音):
    records = [cue.note]                # note 直接是 PPVA 记录号（绝对）
else (kind == 0, SE):
    records = [t.record for t in sec.tones
               if t.record != 0xFFFFFFFF and t.note_lo <= cue.note <= t.note_hi]
    # 全匹配、按 tone 顺序；一个 cue 可命中多条记录（见 §7.3）
```
- 对每个 `record`：取 PPVA 槽 `k=record`（物理位置 `PPVA+0x20+16*(record-base)`）；有效条件见 §6.2；`abs = audio_base + offset`；`sample = data[abs:abs+size]`。
- 返回 `CueResolution` 列表（`resolve_cue(cue_id, cue_table, psnd, *, include_data=True)`；`PspsndArchive.resolve_cue(...)` 为便捷方法；`CueResolver(cue_table, psnd)` 可调用并缓存）。字段：`cue_id, cue, section_id(1 基), section_idx(0 基), kind, note, record, real_index, rate, size, offset, abs_offset, sample_bytes, has_loop, loop_start_frame, loop_end_frame`（另有 `blocks` 属性）。无命中/无 section 时返回 `[]`（对应 CSV state：`note-out-of-range` / `no-section`；本作无 `no-record`）。`include_data=False` 不切片 VAG，仅映射（全量 3013 条约 16 ms）。
- 多命中时返回列表（UI 可逐条列出或取首条；`indexpspaudio sndnames` 对多命中会输出多行）。`real_index` 用于与 CLI 的 `--idx`/`sndnames` 输出对齐（`record` 才是 `--idx` 参数）。

### 7.2 全量验证（3013 条 cue，`DAT12_to_PSPSND.csv`，原版 PSPSND.BIN）
- **3013/3013 完全一致**：`section(0 基)/record/real_index/rate/bytes/dur/state` + `kind/note` 全部一致，0 差异。
- CSV 行状态：`mapped 2997`、`note-out-of-range 28`、`no-section 1`（cue 3012）。
- 未解析 29 条 = 无 section `[3012]`（section_id=0xFFFF，名字 `\x02`）+ SE 音符越界 28 条：`[26, 27, 28, 29, 30, 31, 42, 43, 44, 45, 46, 47, 51, 52, 53, 54, 55, 56, 57, 365, 366, 367, 368, 369, 380, 381, 414, 415]`（`SE_INDEX_RESULT_DUMMY*` 等，note 超出对应 section 的 tone 区间；与 CSV `state=note-out-of-range` 一致）。UI 应显示「无音频」。
- 多命中 cue（13 条）：`[2, 193, 194, 195, 196, 197, 198, 199, 200, 377, 459, 460, 483]`。
  - 例：`cue 2` → sec0 rec 3,4（22050 Hz，28,528 B×2，real 2,3）；`cue 193..200` → sec21 rec 0..5 两两命中（如 cue 193 → rec 0,1，real 0,1）；`cue 377` → sec42 rec 7,8（base=1，16,000 Hz，12,528/14,112 B，real_index 4/5）。
- `base=1` 特例 cue：`cue 202→sec20 rec2`（real 1，16000，42,608 B）；`cue 204→sec20 rec4`（real 3，16000，11,744 B）；`cue 229→sec24 rec3`（real 2，16000，9,824 B）；`cue 361→sec41 rec1`（real 0，16000，7,232 B）；`cue 377→sec42 rec7,8`（real 4,5）。
- `tbase≠0` 特例：sec26（tbase=2，section_id 27，cue 249 起）；sec41（tbase=1，section_id 42，cue 361 起）；sec42（tbase=1，section_id 43，cue 371 起）。
- 已知测试 cue 解析结果（0 基 section/record，原版与修复版一致者）：
  | cue | 名称 | kind | sec(0基) | rec | real | rate | size | 名义时长 |
  |---|---|---|---|---|---|---|---|---|
  | 0 | SE_SYS_CMN_CURSOR | 0 | 0 | 0 | 0 | 22050 | 528 | 0.042 s |
  | 2 | SE_SYS_CMN_OK2 | 0 | 0 | 3,4 | 2,3 | 22050 | 28528×2 | 2.264 s |
  | 60 | SE_HIT_BLOW_C | 0 | 6 | 2 | 2 | 16000 | 5520 | 0.604 s |
  | 76 | SE_HIT_ELECTRIC_A（EVT idx15） | 0 | 11 | 0 | 0 | 16000 | 5344 | 0.585 s |
  | 201 | SE_TOMA_ATK_IMGBRK_PUNCH（EVT idx33） | 0 | 21 | 6 | 6 | 16000 | 12640 | 1.383 s |
  | 202 | SE_TOMA_ATK_DRAGON | 0 | 20 | 2 | 1 | 16000 | 42608 | 4.660 s |
  | 377 | SE_KAZA_ATK_POD_APP | 0 | 42 | 7,8 | 4,5 | 16000 | 12528/14112 | 1.370/1.544 s |
  | 402 | SE_MUGI_ATK_LASER_MONO（EVT idx165） | 0 | 46 | 1 | 1 | 16000 | 15056 | 1.647 s |
  | 546 | VCE_CHRSEL_ACEL2 | 1 | 53 | 20 | 20 | 16000 | 24144 | 2.641 s |
  | 1129 | VCE_TOMA_FIN_0（EVT idx30） | 1 | 241 | 0 | 0 | 32000 | 67984 | 3.718 s |
  | 187 | （原版/修复版差异 cue：rec12 size 32,512 vs 48,800） | 0 | 19 | 12 | 12 | 24000 | 32512 / 48800 | 2.371 / 3.558 s |

### 7.3 语义备注（EVT 侧）
- EVT `idx → cue` 只走 `table1`（§4）；`cue.note` 对 SE 是 note 值、对语音是 PPVA 记录号，二者由 `kind` 区分。
- 全匹配 vs 取最后/首条：`snd_cues.cpp` 是「遍历所有匹配的 tone，全部解析」；CSV 多命中 13 条与之一致。UI 预览建议取列表首条并提示「N 条命中」。本作所有多命中均指向同一 section 内的不同 record。
- `psnd.cpp` 的 tone 循环是按 `PPTN` **记录号**（`tlast+1` 条，忽略 `tbase`）遍历的；因 `PPTN` 按 `tbase..tlast` 紧凑存放，`tlast+1` 与「记录数」恰好相同，且程序表 ids 用绝对 tone 号 `tbase+k` 也能对应上（sec26/41/42 验证）。本实现用 `tbase..tlast` 显式定位（更稳），并额外解析 PPPG 程序表，但 cue 解析用全量 tone（与 `snd_cues.cpp` 一致；若与程序表取交集，全库 3013 条结果 0 差异，说明本作程序表覆盖了全部有效 tone）。
- `0x04` flag 原版 6 个样本：`(sec0 rec2,3,4,5,14)` + `(sec25 rec0)`，位于第 2 块；当普通块解码（PS-ADPCM 数据本身合法）即可，与 CLI `dump` 逐字节一致。`mod_fixed` 已清成 0x00，故正常应优先用修复版。

---

## 8. PS-ADPCM（VAG）解码与 WAV 输出

### 8.1 格式
- 每 16 B 块：`b0 = predictor<<4 | shift`（高 4 位系数号 0..4，低 4 位移位 0..12+）；`b1 = flags`；`b2..b15` = 14 B = 28 个 4bit nibble（**低 nibble 先**，每字节先低后高）。
- 每采样（`decode_vag` 实测写法，与 CLI 逐字节一致）：
  - `s = sign_extend12(nibble << 12) >> shift`（12 位有符号扩展：`nibble >= 8` 时减 `0x10000`；算术右移；`shift=0` 保持原值）；
  - `s += (hist1*c1 + hist2*c2) >> 6`（算术右移，等价 C 的 `>>`；`(c1,c2) = VAG_COEF[predictor]`：`(0,0),(60,0),(115,-52),(98,-55),(122,-60)`）；
  - `s = clamp(s, -32768, 32767)`；`hist2 = hist1; hist1 = s`（跨块延续，初值 0）。
- 每块输出 28 个 `int16`（小端）；`decode_vag` 返回 `array('h').tobytes()`。`flags = data[p+1]`，先判 `0x07` 再读 `head`（跳过块时不解码任何采样）；尾部不足 16 B 的字节忽略。
- **flags 语义（按 `psnd.cpp`、已 20/20 与 CLI 验证）**：
  - `0x07`：终止块，**不输出该块采样**，解到即停；
  - `0x03`：循环终点块，**解码并输出**该块 28 采样后停；
  - 其他（`0x00/0x01/0x02/0x04/0x06`）：正常解码输出。
  - 因此单遍（`-repeat 1`/CLI `dump` 无 `--loop`）输出采样数 = 有效块数×28；遇到 `0x07` 的块不计入。例：cue 1129 共 4,249 块（4229? 不：`4249` 块，最后块 0x07）→ 输出 4,248×28 = 118,944 采样，与 CLI 完全一致。
  - 10 个循环样本（`0x06..0x03`）在 `-repeat 1`/`dump` 下输出到 0x03 块结束（含）；循环播放由调用方按 `loop_start/loop_end` 帧区间重复（`0x06` 块首采样 = `loop_start`，`0x03` 块末采样 = `loop_end`）。`scan_vag_flags(vag)` 返回 `loop_start/loop_end/last_flags/…`。
- `decode_vag(data) -> pcm_s16le bytes`：输出小端 int16 字节流（mono）；`pcm_rms_peak(pcm) -> (rms, peak)`（Rms 为浮点均方根，peak 为 abs 最大）；`to_wav(pcm, rate, channels=1) -> bytes`：标准 44 字节头（RIFF/WAVE/fmt 16 PCM/1ch/16bit/data），`write_wav(path, pcm, rate)` 写文件。
- 时长：名义 `dur = blocks*28/rate`（= `size/16*28/rate`）；解码时长 `decoded_samples/rate`；WAV 大小 `44 + pcm_len`。

### 8.2 与 `indexpspaudio` 的逐字节验证（20/20）
CLI：`indexpspaudio.exe <pspsnd> dump --seg <0基 section> --idx <PPVA 记录号> -o <out.wav>`（`--idx` 是记录号，不是 real_index；base=1 的 section 用 1..4）。对比 PCM、rate、mono/16bit 全部一致：
`mod: (241,0)=118,944; (6,2)=9,632; (21,6)=22,092; (53,20)=42,224; (11,0)=9,324; (0,2)=21,364; (0,3)=49,896; (5,1)=66,612(loop 0x06/0x03); (42,7)=21,896(base=1); (20,2)=74,536(base=1); (26,3)=28,532(tbase=2); (0,12)=84(64B 小样本); (19,12)=85,372(mod 扩长); (19,0)=6,328(0x07 提前+0 填充); (46,0)=37,408(rate 16006 loop); (33,4)=31,024(程序外 tone); (184,12)=32,984(rate 15991 loop); (206,0)=30,996(rate 15996 loop)`；`orig: (0,2)=21,364（0x04 块当普通块）; (19,12)=56,868（32,512 B）`。
`indexpspaudio dump` 输出 WAV 也是 44 字节头 PCM16 mono；cue 1129 → 118,944 采样 / 32000 Hz / 237,932 B。

### 8.3 自测关键 cue 的音频数值（mod_fixed）
| cue | 解析 | blocks | 名义时长 | 解码采样 | 解码时长 | RMS | peak | WAV |
|---|---|---|---|---|---|---|---|---|
| 1129 | sec241 rec0 | 4249 | 3.718 s | 118,944 | 3.717 s | 7033.3 | 29001 | 237,932 B (`cue_1129.wav`) |
| 60 | sec6 rec2 | 345 | 0.604 s | 9,632 | 0.602 s | 6697.8 | 31989 | 19,308 B |
| 201 | sec21 rec6 | 790 | 1.383 s | 22,092 | 1.381 s | 5986.1 | 25783 | 44,228 B |
| 546 | sec53 rec20 | 1509 | 2.641 s | 42,224 | 2.639 s | 5640.5 | 21112 | 84,492 B |
| 76（idx15） | sec11 rec0 | 334 | 0.585 s | 9,324 | 0.583 s | 4281.0 | 24576 | 18,692 B |
| 402（idx165） | sec46 rec1 | 941 | 1.647 s | 26,320 | 1.645 s | 6989.7 | 30422 | 52,684 B |
| 0 | sec0 rec0 | 33 | 0.042 s | 896 | 0.041 s | 4815.0 | 16523 | 1,836 B (`cue_0.wav`) |
| 2（2 条） | sec0 rec3,4 | 1783/1783 | 2.264 s | 49,896×2 | 2.263 s | — | — | 99,836 B ×2 |
| 202 | sec20 rec2（base=1，real 1） | 2663 | 4.660 s | 74,536 | 4.659 s | 6928.6 | 30776 | 149,116 B (`cue_202.wav`) |
| 377（2 条） | sec42 rec7,8（base=1，real 4,5） | 783/882 | 1.370/1.544 s | 21,896/24,668 | 1.369/1.542 s | — | — | 43,836 / 49,380 B |

（RMS/peak 单位 = int16 幅度；RMS≈7000 ≈ -13.4 dBFS，peak 29001 ≈ -1.1 dBFS；所有测试样本非静音。`out\selftest_result.txt` 有全部 113 项 PASS 详情。）

---

## 9. BGM（PSPBGM.BIN，40 轨 AT3）

### 9.1 容器
- 头 `(40, 0x800, 16, 18, 0x3ffff)`；条目表 `@0x14`；`track i`（0 基）= 条目 i；`off=(e>>18)*0x800`，`raw_size=(e&0x3FFFF)*16`。
- 40 条全部非空、全部为合法 RIFF/WAVE ATRAC3；轨道 i ↔ `DAT12_to_PSPBGM.csv` 的 track i（0 基，`0 TITLE … 39 DUMMY10`）。
- 条目末尾有对齐填充：如 track0 @0x800、raw 495,680 B，但 RIFF 有效负载只有 495,668 B（`0x79034`）；track11 @0x8AA000、raw 243,392 B，有效 243,384 B。**提取 `.at3` 时按 RIFF 头裁剪**：`at3 = blob[:data_off + data_size]`（即 `fmt/fact/smpl/data` 到 data 结尾）。
- 轨道偏移样例：0 @0x800、1 @0x7A000、2 @0xEB000、3 @0x15D000、4 @0x249800、5 @0x341800、6 @0x431000、7 @0x523000、8 @0x61F000、9 @0x722000、10 @0x822800、11 @0x8AA000 …（末两条 0x15BC000 / 0x15E4000）。

### 9.2 AT3/RIFF 结构（`parse_at3_info`）
- `RIFF` + size + `WAVE`；chunk：`fmt `（payload 52 B，`0xFFFE` WAVE_FORMAT_EXTENSIBLE，2ch、44100 Hz、avg=16021、block_align=744、bits=0、validbits=2048、chanmask=3、GUID `e923aabf-cb58-4471-a119-fffa01e4ce62`）、`fact`（payload 8 B：`+0 u32 = 样本帧数`，如 track0 = 1,360,799；`+4 u32 = 编码延迟`，如 2,801 = 0x0AF1）、`smpl`（payload 60 B，可选：`+0x08 u32 sample_period=22676 ns`、`+0x0C midi_unity=60`、`+0x1C loops=1`、`+0x20 loop 记录长=24`、`+0x2C u32 loop_start`、`+0x30 u32 loop_end`；track0 loop = 78,389..1,363,599，loop 长 1,285,211）、`data`（`+0 u32 size`，其后为 ATRAC3 帧）。chunk 偏移：track0 `fmt@0xC, fact@0x48, smpl@0x58, data@0x9C（负载@0xA4，495,504 B）`；track11 无 smpl：`fmt@0xC, fact@0x48, data@0x58（负载@0x60，243,288 B）`。
- track0：at3=495,668 B，fact=1,360,799，smpl loop 78,389..1,363,599，data 495,504 B，时长 30.857 s。track11：at3=243,384 B，fact=665,558，无 smpl，时长 15.092 s。
- `indexpspaudio bgmlist` 的 loop 值 = smpl − 2,801（`75,588..1,360,798`；2,801 是编码延迟），loop 长不变；其时长 = fact/44100（如 30.857 s）。
- 提取函数 `extract_bgm_track(bgm, index, out_path) -> int`（返回写出的 .at3 字节数，已裁剪）；`load_bgm(path)` 解析容器与每轨 `At3Info`。

### 9.3 at3tool 解码命令（已验证）
```
"D:\DSHWorkplace\bgm_work\at3tool.exe" -d -repeat 1 <in.at3> <out.wav>
```
- `-d` 解码；`-repeat N` 重复循环体 N 次；**不带 `-repeat` 默认 repeat 2**：track0 输出 2,646,010 帧 = fact 1,360,799 + loop 1,285,211（10,584,084 B WAV，与 `D:\DSHWorkplace\bgm_work\sec00_dec.wav` 一致）；**`-repeat 1` 输出 fact 帧 = 1,360,799（= 30.857 s 单遍/曲长）**。非循环轨（track11）默认输出 fact=665,558 帧（15.092 s）。
- 输出为标准 44 字节头 PCM16 stereo 44100 Hz（track0 WAV 5,443,240 B / 0.11 s 解码；track11 2,662,276 B）。
- `at3tool -h` 其他选项：`-e` 编码、`-br N` 码率、`-loop S E`、`-wholeloop`。at3tool 对非 ASCII 路径可能不友好：`decode_bgm_with_at3tool` 会先把 .at3 复制到 `%TEMP%`（自动建 ASCII 临时目录）再调用、再把 WAV 拷回；支持 `--at3tool` 覆盖路径；缺 at3tool 时自测跳过 BGM 解码（不失败）。
- `indexpspaudio.exe` 也有内建 ATRAC3 解码：`bgmwav --idx N -o OUT.wav [--loop N] [--decoder PATH]`（可作 at3tool 的替代/交叉验证；`bgmlist` 可列出轨道 table）。
- 循环播放：UI 需用外部解码（at3tool `-loop` 或自建循环），或直接以 `bgmwav --loop N`；`-repeat 1` 给单遍曲长，循环区间取 smpl loop（或 CLI 修正后的 75,588..1,360,798）。重复/占位轨（按 CSV 样本数）：12 与 13 相同（579,416 帧，BTLWON/BTLLOST）；15、29、30、35..39 相同（442,986 帧）。本原型仍按 40 条独立解析。

### 9.4 BGM 名称映射（`DAT12_to_PSPBGM.csv`，track 0 基）
`0 TITLE, 1 MENU, 2 CHRSEL, 3..9 BTL01..07, 10 TRAINING, 11 FINISH, 12 BTLWON, 13 BTLLOST, 14 VS, 15 LOADEND, 16 ENDING, 17..34 ADV01..16（含 29 BTL / 30 SONG 占位）, 35..39 DUMMY06..10`。EVT `table0=[11,13,12,0]` = FINISH / BTLLOST / BTLWON / TITLE。

---

## 10. `audio_proto.py` API 列表

模块常量（均可用 CLI 覆盖）：`CN_DAT_PATH, JP_DAT_PATH, UNPACK_DAT_DIR, PSPSND_MOD_PATH, PSPSND_ORIG_PATH, PSPBGM_PATH, AT3TOOL_PATH, DAT12_PSPSND_CSV, DAT12_PSPBGM_CSV, EVT_SOUND_MEMBER=45, CUE_TABLE_MEMBER=11, CUE_KIND_SE=0, CUE_KIND_VOICE=1, VAG_COEF`。

| 分组 | 符号 | 说明 |
|---|---|---|
| 工具 | `read_file(path) -> bytes` | 读文件（大文件一次性读入内存） |
| codec | `shade_decode(src, *, limit=1<<24) -> bytes` | Shade LZ/RLE 解压/解码（见 §3.2） |
| codec | `shade_encode(data, *, max_window=256, min_match=4, max_match=131) -> bytes` | 贪心编码；保证 `decode(encode(x)) == x` |
| 容器 | `ContainerEntry`, `ShadeContainer`, `parse_container(data, name="")`, `load_container(path)` | 「5×u32 头 + @0x14 条目」通用容器（DAT/PSPSND/PSPBGM/GRP/FARC/ADV/EVT） |
| 表 | `ShadeTable`, `parse_shade_table(data)` | DAT 2File 表（`n_sections/reloc_off/sections=(off,count)[]`），EVT/DAT10 通用 |
| DAT | `DatArchive`, `load_dat(path)` | `.count/.entries/.members/.extract(m)`；`load_dat` 解压全部成员 |
| EVT | `EvtSoundTable`, `parse_evt_sound_table(data)`, `load_evt_sound_table(dat, member=45)` | `.table0`(4，BGM 槽位) / `.table1`(250，idx→cue id) / `.bgm`、`.se` 别名 / `.table` / `.raw_size` |
| cue 表 | `Cue`, `BgmAttr`, `CueTable`, `parse_cue_table(data)`, `load_cue_table(dat, member=11)` | `.cues`(3013) / `.bgm_attrs`(41) / `.cue(i)` |
| PSPSND | `SampleRecord`, `Tone`, `Program`, `PsndSection`, `PspsndArchive`, `load_pspsnd(path)` | `PspsndArchive`: `.count/.entries/.sections`(dict idx→section)/`.section_list`/`.section(i)`/`.sample_bytes(sr)`/`.resolve_cue(cue_id, ct, *, include_data=True)`；`PsndSection`: `.index/.start/.end/.content_len/.audio_base/.audio_len/.desc2_off/.desc2_len/.desc2_ok/.pphd/.pppg/.pptn/.ppva/.programs`(list[Program])/`.tones`(list[Tone])/`.tone_map`(dict)/`.tbase/.tlast/.record_base/.record_last/.samples`(dict record→SampleRecord)/`.sample_list`/`.matching_tones(note)`/`.sample(record)`；`Program(slot, pphd_offset, tone_ids)` |
| cue→音频 | `CueResolution`, `resolve_cue(cue_id, cue_table, psnd, *, include_data=True) -> list[CueResolution]`, `CueResolver(cue_table, psnd)` | 见 §7.1；`CueResolver` 可调用（`resolver(cue_id, include_data=True)`），带 LRU 缓存；`CueResolution` 字段：`cue_id, cue, section_id, section_idx, kind, note, record, real_index, rate, size, offset, abs_offset, sample_bytes, has_loop, loop_start_frame, loop_end_frame`；`.blocks` 属性 |
| VAG | `VagFlagScan`, `scan_vag_flags(vag)`, `decode_vag(data) -> bytes`, `pcm_rms_peak(pcm) -> (rms, peak)` | 见 §8；`VagFlagScan`: frames/counts/loop_start_frame/loop_end_frame/has_loop/terminator_frame/has_terminator/last_flag |
| WAV | `to_wav(pcm, rate, channels=1) -> bytes`, `write_wav(path, pcm, rate) -> int` | 标准 PCM16 WAV |
| BGM | `At3Info`, `parse_at3_info(at3) -> At3Info`, `BgmArchive`, `load_bgm(path)`, `extract_bgm_track(bgm, index, out_path) -> int`, `decode_bgm_with_at3tool(at3_path, wav_path, *, at3tool=AT3TOOL_PATH, repeat=1, timeout=300.0)` | `BgmArchive`: `.count/.container/.track_raw(i)/.track_at3(i)/.track_info(i)/.is_empty(i)/.extract(i, out)/.tracks()`（`BgmTrack` 为内部摘要类）；`At3Info`: riff_size/payload_size/format_tag/channels/rate/avg_bytes_per_sec/block_align/valid_bits/channel_mask/guid/sample_count/loop_start/loop_end/data_offset/data_size + `.duration_s` |
| 自测 | `run_selftest(args) -> int`, `main(argv=None) -> int` | 113 项自测；`main` 支持 `--out/--dat/--psnd/--bgm/--at3tool/--unpack/--csv/--no-csv/--skip-bgm` |

**推荐运行时流程**（正式模块 `evt_assets.py` 可照搬）：
1. `dat = load_dat(CN_DAT_PATH)`；`evt = load_evt_sound_table(dat)`；`ct = load_cue_table(dat)`；`psnd = load_pspsnd(PSPSND_MOD_PATH)`；`bgm = load_bgm(PSPBGM_PATH)`（启动时一次性加载；PSPSND 解析实测 ~0.2 s）。
2. 脚本/UI 请求 `EVT_SE(idx)`：`cue_id = evt.table1[idx]` → `resolve_cue(cue_id, ct, psnd)` → `decode_vag(sample_bytes)` → `to_wav(pcm, rate)`（或直接写 `.wav`）。
3. 语音/SE 播放参数用 `cue.volume`（100/200）、`cue.pitch`（127 原速）；循环样本用 `resolution.loop_start/loop_end`（`has_loop`）。
4. BGM：`evt.table0[slot]` → track 索引 → `extract_bgm_track(bgm, idx, tmp.at3)` + `at3tool -d -repeat 1`（缓存 `.wav` 到 `_cache`）；循环播放需按 track 的 `At3Info.loop_start/loop_end`（或 `bgmwav --loop`）。
5. 无 section / note-out-of-range 的 cue：`resolve_cue` 返回空列表，UI 显示「无音频」。

---

## 11. 已知特例 / 坑 / 文档勘误

### 11.1 容器与旧工具勘误
1. **条目表 @0x14（不是 @0x1C）**：`psnd.py`/`bgm.py`/`fsys.py` 与 `eboot-re/docs` 的 5/7 字段头说法错误；`psnd.py` 还把条目读成 u64，全表错位。`psnd.cpp` 正确。
2. **`psnd.py` 的其他问题**：忽略 PPVA `base`（只读 0..last，sec20/24/41/42 会把 0 号空洞当记录）；tone 循环读取 `PPTN+0x20+0x60*(tbase+k)` 时用错字段；`decode` 未跳过 0x07 块（多出 1 块 28 采样）；不识别 `0x03` 终止；不解析 tbase。
3. **`psnd.cpp` 旧注释**：「2088/2923 个样本 0x07 提前 3~4 块出现」在本作不成立：原版 2913 个 0x07 全在末块；修复版 14 个提前（仅重编码样本，0 填充后仍正确）。
4. **bgm.py / fsys.py**：同样 @0x1C 错位；`bgm_work/sec*.at3` 是正确轨道；`bgm.py` 的 `parse_wave` 用 `fmt` 后 `fact` 样本数而非 smpl loop（fine），但入口偏移须用 @0x14。
5. **旧文档 `18_evt_deep_dive.md`** 的 EVT.BIN 容器头描述过时（实际 5×u32：`(63,0x800,8,17,0x1ffff)`，条目 @0x14：`0x2002a,0x4002a,0x60022,…`）。

### 11.2 PSPSND 原版 vs 修复版（重要）
- `PSPSND_mod_fixed.BIN` = 原版 + **重编码修复 23 个样本**（section **0, 19, 21, 25**；其余 2120 个 section 音频逐字节一致）+ section 19 长度 +0x4000（后续条目整体 +0x4000，文件 +16,384 B）：
  - sec0：recs 2,3,4,5,14（清 0x04、修 0x01 位置）；sec19：recs 0..14 全部重编码（0x01/0x07 位置修正，rec12 由 32,512 → 48,800 B、rec13/14 offset 后移 16,288 B）；sec21：recs 2,3；sec25：rec0（清 0x04）。
  - 元数据差异仅 section 19：`content_len 0x34B40 → 0x38AC0`；`rec12 size 32,512→48,800`（offset/abs 不变：164,960 / 0xD3600）；rec13/14 offset +16,288；sec19 start 不变 0xAA800（end 0xDF800 → 0xE3800）。
  - 解码采样数（原版→修复版，实测）：sec0（recs 2,3,4,5,14）、sec21（2,3）、sec25（0）的重编码样本 **size/解码采样数不变**（仅 flag 位置变：第 2 块 0x04→0x00，0x01 移到倒数第 2 块；如 sec0 rec2 764 块→21,364 采样同）；sec19 recs 0..14 各 **少 56 采样**（=2 块：0x01 与 0x07 各提前 2 块，尾部补 2 个 0x00 块，如 rec0 229 块、6,384→6,328 采样）；sec19 rec12：**2032→3050 块、56,868→85,372 采样**（size 32,512→48,800 B）。
  - 逐样本解码采样（原版→修复版）例：sec0 rec2 21,364 同；sec21 rec2 31,920 同；sec25 rec0 33,320 同；sec19 rec0 6,384→6,328；sec19 rec7 60,536→60,480；sec19 rec12 56,868→85,372。其余 2101 个 section 未动。
  - **`DAT12_to_PSPSND.csv` 是原版生成**：cue 187 = sec19 rec12 = 32,512 B；修复版为 48,800 B。故 CSV 全量对照用原版（`audio_proto.py` 自动如此）；运行时推荐修复版（音质/完整性更好、无非法 0x04）。
  - 自测同时验证：全量 cue 对照（原版）0 差异；原版 vs 修复版的 cue 映射差异 **仅 cue 187 一条**（sec19 rec12：24,000 Hz，size 32,512→48,800 B，real_index 12），其余 3012 条一致（实测）。

### 11.3 其他
- `section_id=0xFFFF` → 无 section（cue 3012）；SE note 越界 28 条（cue 26..53）。
- 多命中 13 条（见 §7.2）；`real_index` 与 `record` 不同（`--idx` 用 `record`）。
- PPVA `base=1`：section 20/24/41/42（0 基）；记录号绝对（1..last），物理槽 `PPVA+0x20+16*(record-base)`；空洞记录（`last` 大于有效条数）在 sec0、sec26 等存在。
- PPTN `tbase≠0`：sec26=2、sec41=1、sec42=1；tone 索引绝对（`tbase+k`）；占位 tone `record=0xFFFFFFFF` 需跳过。
- 采样率非标准值：22045（sec5 rec1）、16006（sec46 rec0）、15997（sec47 rec1）、15991（sec184 rec12）、15996（sec206 rec0）——直接用记录 rate，不要归一化。
- `size` 恒 16 的倍数（本作），但记录 `offset` 可非 16 对齐（sec0 rec2 offset=528）。
- 小样本 64 B（4 块，flags `0,0,1,7` → 输出 3 块 = 84 采样；如 sec0 rec12 → CLI 84 采样；0x01 不终止、0x07 跳过）。
- 修复版 14 个 early-0x07 样本：0x07 之后仍有 0 填充块，`decode_vag` 在 0x07 即停（与 CLI 一致，勿按 size 解码全部块）。
- AT3 解码依赖外部 `at3tool.exe`（Windows 二进制）；纯 Python 仅做容器/RIFF 解析与提取。at3tool 对非 ASCII 路径用临时目录规避（`D:\DSHWorkplace\tmp` 为系统 TEMP）。
- BGM 轨道 0..39 全为非空（不存在空轨）；旧文档称 38 轨是错的（40 轨，38 个不同内容？由重复/占位轨导致；本解析按 40 条处理）。

---

## 12. 自测与复现

```
"C:\Program Files\Python313\python.exe" "D:\DSHWorkplace\EVTStudio\_research\audio_proto.py"
# 可选：--out DIR  --no-csv  --skip-bgm  --psnd <原版/修复版>  --at3tool <路径>
```
结果：**113 项 PASS / 0 项 FAIL**，退出码 0；耗时数秒（含 at3tool 两次解码），PSPSND 解析 0.21 s，全量 3013 cue 映射 16 ms；输出文件见 `_research\out\`（`cue_*.wav`、`bgm_00/11.at3/.wav`、`selftest_result.txt`）。
覆盖项：codec 往返 8 组 + 压缩率；DAT 60/60 成员逐字节对照 + 往返；JP/CN 对比；EVT table0/table1 关键项与完整打印；cue 表头/字段/分布；PSPSND 2124 section、2923 样本、base=1、desc2 全有效、flags 全量/循环/小样本/0x04、原版 vs 修复版；cue 1129/60/201/546/76/402/0/2/377/202 全链路（WAV 回读、解码采样数、RMS/peak）；3013 cue vs CSV 全量；BGM 40 轨 RIFF 校验、track0/11 提取与 at3tool 解码及 WAV 校验。

---

## 13. 未解决项 / 后续建议

1. **BGM 全 40 轨未逐轨解码验证**：仅 track0、track11 做了 at3tool 解码与时长/RMS 校验（其余 38 轨只验证 RIFF/AT3 结构）。批量导出可用 `extract_bgm_track` + `at3tool -d -repeat 1`（或 `bgmwav`），建议首次运行时一次性生成缓存并核 `fact` 样本数。
2. **BGM 循环播放**：`-repeat 1` 为单遍；循环需 `-loop`/`bgmwav --loop N` 或解码后按 smpl loop（CLI 修正 −2,801 的 75,588..1,360,798）自建循环；循环次数/淡出策略留给 UI。
3. **voice/SE 的 pitch/volume 应用**：解析出 `cue.volume`（100/200 = 0.5×/1×? 或 ×2?）与 `cue.pitch`（127 原速；110/120/125/50/0/1 等），具体混音/变调/增益语义未在 PSP 引擎外验证，原型只输出原速 PCM；UI 可先直接播放/重采样。
4. **音效名称表**：`resolve_cue` 不返回 `SE_*`/`VCE_*` 名（名称来自成员 13 的 DAT12 名称区，CSV 已给全量映射）。正式模块若需在 UI 显示名字，可加 `parse_dat12_names`（成员 13，78,704 B；头 3013 cue 名 + 41 BGM 名，格式见 `eboot-re/docs`）；原型未实现（CSV/`sndnames` 可替代）。
5. **`mod_fixed` 的来源/修复策略**：重编码是本项目之前生成的（`PSPSND_mod_fixed.BIN`），原版 6 个 0x04 样本在 `psnd.cpp`/CLI 下也能正常解（当普通块），差异主要在 0x01/0x07 位置与 sec19 rec12 加长；若 UI 需要「原版/修复版」切换，已内置两路径与差异统计。
6. **EVT 脚本引用关系**：本原型覆盖音频资产本身；EVT 中 `table1[idx]`/`table0[slot]` 的语义（§4.2）来自数据结构推断与 BGM 名称对齐，未做运行时动态验证（EVT 脚本执行层不在本任务范围）。
7. **大文件内存**：PSPSND 原版/修复版 ~150 MB 一次性读入 + 9,100,892 块解码（最大 cue 1129 约 0.5 s/Qt 需后台线程）；正式 UI 建议按需解码 + WAV 缓存，或 mmap 读取（本原型用 bytes 切片，简单可靠）。
