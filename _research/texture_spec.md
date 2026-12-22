# 贴图资产加载原型 + EVT 2D 特效贴图映射（texture_spec）

> 范围：GRP.BIN 容器 / Shade-RLE / SHTXPS / 手写 PNG 的原型实现（`texture_proto.py`），以及 **EVT 2D 特效（op 0x0c / 0x0d）→ GRP 条目号** 的逆向结论与证据。
> 约束：纯 Python 3.13 标准库、自包含；只写 `D:\DSHWorkplace\EVTStudio\_research\` 下文件。
> 数据：CN 版 `E:\PPSSPP\魔法禁书目录系列\魔禁PSP解包\GRP\GRP.BIN`（27,811,840 B；与 `UJS00329\PSP_GAME\USRDIR\GRP.BIN` 逐字节相同）。
> 日期：2026-12-15/16。EVT 字段的完整规范以同目录 `op_spec.md` 为准；本文只保留“贴图侧”证据链。

---

## 0. 结论速览（TL;DR）

1. **GRP.BIN**：index-only 容器（**没有名字表**），1271 条目，`offset=(word>>16)*0x800`、`size=(word&0xffff)*0x10`；条目内容**先做 Shade-RLE 解压**再看 magic。分类：**SHTXPS 贴图 847**（T8 538 / T4 309）、PSC6 模型 207、PTC 粒子 101、SSAD 29、PSM0 10、other 75、empty 2。与 `tools/shtxps.py` 参考实现逐条比对：**1271/1271 一致，0 偏差**。
2. **SHTXPS**：20B 头（`SHTX`+`PS`，pal_count、w、h、log2w/h、pix_bytes=w*h）；调色板 RGBA 各 1B；像素 **1 字节/索引、逐行、T4 也是展开的**；`to_rgba` = 查表展开。
3. **EVT 2D 特效贴图映射（已确认、可直接用于预览）**：

   ```
   EVT 条目 (eid)
     └─ TT 节点 (op=0x0c/0x0d).script ──► EVT.scripts[script] = 运行时状态块
            ├─ 状态块 +4 (s16) = EVS[0] 资源记录下标 rec
            ├─ 状态块 +8 (s16) = 居中标志：1→c0=c8/2,c2=ca/2；0→c0=c2=0（左上锚定）
            ├─ 状态块 +0xa+8*frame (4×s16) = UV 矩形 (u,v,w,h)
            └─ key 数据 +8 起：frame 下标 = data[10+4f]，tile_hi = data[11+4f]（EVT 数据里恒 0）
     EVS[0]（EVT 条目内资源表）: +0 u32 count；记录 i 位于 +4+12*i：{+0 s16 type, +2 s16 id, +4 u32, +8 u32}
            └─ type == 6 (TEX) 的 id ──► 即 GRP 条目号 ──► SHTXPS（RLE 解压后）
     EVT_LoadDatFile: EVT_Sub_156B8(eid, 6, id) 重映射（仅战斗舞台会写 type=3 行；EVT 场景恒为 0 → 原样）
            └─ TEX_RegistGrpAsset(id, 0, 0x8f) → TEX_LoadSHTXPS → FSYS_SafeReadFile(pkg=0=GRP.BIN, fid=id)
     op 0x0c: 取帧 rect + key 的 frame/tile_hi/type，写 2D 状态全局
     op 0x0d: tile = (tile_hi<<8) | tex_slot；UV=rect；quad=rect 尺寸×scale 旋转；prim 按 type；→ UI_Sub_11B9A4
   ```

   - 全 EVT 63 个条目里，op 0x0c/0x0d 共 **386 个 TT（193 对，op0x0c 与 op0x0d 成对、同 script）**，type-6 引用的 GRP id 只有 6 个：**14、17、541、792、891（真实 SHTXPS）+ 754（PSC6，异常，见 §8.7）**；另有 12 对 `EVS=-1` 的**无贴图**特效（全屏/条带覆盖层，tile=-1）。
   - **可预览结论**：`eid/script → rid → GRP[rid]`，UV 矩形取 `scripts[script]` 的 frame 0（或 key 的 frame 下标，均为 0）。已验证 541、891 的 rect 与图像内容完全吻合（541 覆盖链条；891 覆盖左上光团+星形）。
- **数据异常（未解，需在预览里标注而非静默）**：① **754** 在 GRP 里是 PSC6 模型（内含字符串 `EF03_MAELSTROM_M00`），并非贴图，却在 56 个 EVT 条目里被引用 113 对；② **792** 的 rect (32,48,32,16) 落在其全透明区（内容仅 y=0..42）；③ **14** 在 eid 8/9 的 rect (0,64,256,64) 超出 256×64；④ **17** 的 rect (0,0,256,64) 只覆盖立绘顶部头发。详见 §8.7。
4. **样例 PNG**：`out/evt_tex_0014/0017/0541/0792/0891.png`（EVT 全量引用到的 5 张真实贴图）、`out/grp_0000..`（自测）、`out/grp_0754.psc6`（754 解压证据）；全量映射表 `out/evt_2d_effects.tsv`（386 行）。

---

## 1. 交付物与用法

| 文件 | 说明 |
|---|---|
| `_research\texture_proto.py` | 纯标准库原型（729 行）：RLE、SHTXPS、PNG、`GrpArchive`、自测、CLI |
| `_research\texture_spec.md` | 本文 |
| `_research\out\grp_*.png` | 自测导出的 10 张 PNG（前 5 条 + 随机 5 条） |
| `_research\out\evt_tex_0014/0017/0541/0792/0891.png` | EVT 2D 特效实际引用的 5 张贴图（PNG 证据） |
| `_research\out\grp_0754.psc6` | GRP[754] 解压后的原始 PSC6 字节（1168 B，含 `EF03_MAELSTROM_M00`） |
| `_research\out\evt_2d_effects.tsv` | 全 EVT op0x0c/op0x0d → 贴图映射表（386 行，Tab 分隔，UTF-8；列见 §8.6） |
| `_research\_probe13..22.py` | 一次性探测脚本（EVT 贴图映射、PSC6、RGBA 统计、script 布局等），非必需 |

```powershell
# 自测（前 5 条 + 5 条随机/指定 id；默认 CN GRP 路径；不传 GRP 时用内置候选路径）
& 'C:\Program Files\Python313\python.exe' D:\DSHWorkplace\EVTStudio\_research\texture_proto.py selftest
& 'C:\Program Files\Python313\python.exe' D:\DSHWorkplace\EVTStudio\_research\texture_proto.py selftest --ids 754,792 --out out

# 全量分类统计（--verify 会全量 RLE 解压 + SHTXPS 解析校验）
& 'C:\Program Files\Python313\python.exe' D:\DSHWorkplace\EVTStudio\_research\texture_proto.py stats --verify

# 单条：元信息 / 导出 PNG（注意 png 的参数顺序是 <id> <out.png>，out 为位置参数）
& 'C:\Program Files\Python313\python.exe' D:\DSHWorkplace\EVTStudio\_research\texture_proto.py info 792
& 'C:\Program Files\Python313\python.exe' D:\DSHWorkplace\EVTStudio\_research\texture_proto.py png 792 out\grp_0792.png
```

CLI 子命令（按 `main()` 实际解析）：
- `stats [--verify] [GRP]`
- `list [--limit N] [GRP]`（**没有 `--kind`**；要按类型筛选请直接用 `GrpArchive.kind(i)` / `stats()`）
- `info <id> [GRP]`
- `png <id> <out.png> [GRP]`（**out 是位置参数，没有 `--out`**；写错会生成名为 `--out` 的文件）
- `selftest [--out DIR] [--ids 1,2,..] [GRP]`

`GRP` 位置参数（结尾须为 `GRP.BIN`）可省略 → `default_grp_path()` 依次尝试内置候选（CN 解包、UJS00329、JP 等）。`selftest` 默认输出到 `out\`；`png`/`selftest` 没有目录参数时请用绝对路径或先在 `_research` 下执行。

---

## 2. GRP.BIN 容器

### 2.1 头部（实测，两份文件一致）

```
0x00  u32 count        = 1271
0x04  u32 off_unit     = 0x800   (2048)
0x08  u32 size_unit    = 0x10    (16)
0x0c  u32 shift        = 16
0x10  u32 mask         = 0xffff
0x14  u32 magic        = 0x000302fb
0x18  u32 unk18        = 0x000902d0
0x1c  u32 entry[0]     … 共 count 个 u32（index-only，无名字表、无字符串表）
0x1800 起为数据区（= 3 × off_unit）
```

### 2.2 条目定位

```python
off  = (word >> 16) * 0x800
size = (word & 0xffff) * 0x10
```

- `word` = 索引表 `0x1c + 4*i` 处的 u32。
- 条目的“off 单位” = 2048 B；“size 单位” = 16 B。
- 文件长度 27,811,840 B；数据区 0x1800；条目尾部有对齐/空洞，属正常。
- **没有名字表**：`GrpArchive.list_names()` 返回 `[]`；`find_entry_by_name()` 只接受 int 或纯数字字符串（作为条目号），其它字符串返回 `None`（不猜测）。名字/语义只能来自上层映射（EVT EVS 表、模型表、PTC 表等）。

### 2.3 条目内容

容器条目 **本身通常是 Shade-RLE 压缩流**（不是裸 SHTXPS）。正确流程：

```
GRP[index] 原始字节 = read(i)
  ├─ 若开头直接是 "SHTX"（极少数/理论情况）→ 直接当 SHTXPS
  └─ 否则 Shade-RLE 解压 → bitstream(i)
        ├─ b"SHTXPS" → SHTXPS 贴图
        ├─ b"SHTX..."（其它子类型）→ 当前 GRP 无样本，抛不支持
        ├─ b"PSC6"    → 模型（207 条）
        ├─ b"PTC\x00" → 粒子（101 条）
        ├─ b"SSAD"    → 音频/脚本数据（29 条）
        ├─ b"PSM0"    → 10 条
        └─ 其它/空   → other 75 + empty 2
```

> 注意：`tools/fsys.py` 的 `Archive.read(i)` 返回的也是**压缩原样**，需 `tools.bytecode.rle_decode` 后才可交给 `EvtEntry`/`SHTXPS` 解析；原型已把这一步封装进 `GrpArchive.bitstream()/decompress()`，`GrpArchive.read()` 保持“容器原样”。

### 2.4 全量统计（`texture_proto.py stats --verify` / selftest 输出）

```
count=1271  file=27,811,840 B  data_area=0x1800
kinds: SHTXPS 847, model(PSC6) 207, particle(PTC) 101, other 75, SSAD 29, PSM0 10, empty 2
SHTXPS fmt: T8 538, T4 309
```

- 853 个贴图 id 分布：0..340 连续 TEX；418..902 区段 PSC6 与 PSM0/TEX 交错；903..1003 PTC/SSAD；1035..1268 TEX；1269..1270 空条目。
- `entry_info(i)["kind"]` 标签：`SHTXPS` / `model(PSC6)` / `particle(PTC)` / `SSAD` / `PSM0` / `other` / `empty`。
- 参考 `tools/shtxps.py` 逐条（1271 条）比对：**SHTXPS 集合、解码后尺寸/RGBA 全部一致，0 mismatch**。

---

## 3. Shade-RLE（`tools/shtxps.py:rle_decode` 语义）

字节流 token（`b` = 当前字节）：

| 条件 | 语义 |
|---|---|
| `b == 0x00` | 结束 |
| `b & 0x80` | **LZ77 匹配**：`ln = ((b & 0x7f) >> 5) + 4`（4..7）；`off = next | ((b & 0x1f) << 8)`；从已输出数据的 `out[-off]` 顺序复制 `ln` 字节；随后若下一字节 `(c & 0xE0) == 0x60`：`cnt = c & 0x1f`，从同一源位置继续复制 `cnt` 字节（可连续多个 0x60）。 |
| `b & 0x40` | **填充**：`cnt = b & 0x0f`；若 `b & 0x10`：`cnt = next | ((b & 0x0f) << 8)`，再读 1 字节 `v`；否则 `v = next`；输出 `cnt + 4` 个 `v`。 |
| `b & 0x20` | **长字面量**：`cnt = next | ((b & 0x1f) << 8)`；复制 `cnt` 字节（`cnt` 可为 0）。 |
| 其它 | **短字面量**：`cnt = b & 0x1f`；复制 `cnt` 字节。 |

- 首 token 必须是字面量（`0x00` 结束 / 短字面量 / `0x20` 长字面量）；LZ 回溯要求 `off <= len(out)`。
- 解包结束校验：`expect`（SHTXPS 时 = `0x14 + pal_count*4 + w*h`）必须与解压长度相等，否则抛 `TextureError`。
- 原型另有 `rle_encode(data)`（literal-only，长字面量优先）用于往返自测；`rle_sniff(src, limit=128)` 做“只看头部”的快速嗅探。
- **嗅探坑（已修）**：早期 `rle_sniff` 在解前 128 字节抛异常时返回 `b""`，导致 80 条 SHTXPS（RLE 头很长、前 128B 内出现不完整 token）被误判成 `other`（SHTXPS 767→847）。修法：`TextureError` 携带已解出的部分输出（`exc.partial`），`rle_sniff` 异常时返回部分输出，`_sniff_bytes` 同时看 `probe` 与 `raw`。

---

## 4. SHTXPS 格式（20B 头 + 调色板 + 索引像素）

> 文档：`docs/assets_shtxps.md`、`docs/19_shtxps_to_png.md`；参考实现 `tools/shtxps.py`。GRP 内 847 条全部通过校验。

```
0x00  char[4]  "SHTX"
0x04  char[2]  "PS"          （GRP 内全部为 PS；PD/mip/ST 变体无样本）
0x06  u16      pal_count     （T8=256 / T4=16）
0x08  u16      pal_bytes_per_entry = 1
0x0a  u16      width
0x0c  u16      height
0x0e  u8       log2w         （= width 的 log2，如 7→128）
0x0f  u8       log2h
0x10  u32      pix_bytes     （= w*h）
0x14  u8[pal_count*4]  palette：每项 R,G,B,A（**文件字节序即 RGBA**）
0x14+pal*4  u8[w*h]    indices：每像素 1 字节，逐行（row-major），T4 也按 1 字节/像素展开（值 0..15）
```

- 格式由 `pal_count` 决定：`16 → T4`、`256 → T8`；其它值 → `TextureError`。
- `pix_bytes` 必须等于 `w*h`；`pal_count*4` 后必须正好剩 `w*h` 字节（允许尾部多余？原型按 `expect` 严格校验，实际 847 条全通过）。
- 解码：`rgba[k*4:(k+1)*4] = palette[indices[k]*4 : ...]`；索引越界（`>= pal_count`）抛 `TextureError`。
- 透明/混合：**调色板 alpha 直接生效**；T4 效果图里大量 `80 80 80 00` 透明项、以及 `80 80 80 xx` 的“纯 alpha 形状”（RGB 恒定、alpha 渐变），见 §8.7。
- 尺寸样本：`2` = 256×256 T8；`14` = 256×64 T4；`17` = 512×512 T8；`541/792/891` = 128×128 T4；`1195` = 256×128 T8；`693` = 128×64 T4。

### 4.1 格式族：T4 / T8 / T32 / F32

| 名称 | 本作 GRP 样本 | pal_count | 文件内像素 | 调色板 | 原型支持 |
|---|---|---|---|---|---|
| **T4**（4bpp 索引，GU `PSM_T4`） | **309 条** | 16 | **1 字节/像素（未打包）**，值 0..15 | 16×4 B RGBA | ✅ 查表展开 |
| **T8**（8bpp 索引，GU `PSM_T8`） | **538 条** | 256 | 1 字节/像素，值 0..255 | 256×4 B RGBA | ✅ 查表展开 |
| T32 / F32（32bpp 直存/浮点真彩） | **0 条** | —（无调色板） | — | — | ❌ 不实现（遇到即报 unsupported） |
| T16（16bpp 调色板/直存）/ 16-bit 调色板 | **0 条** | — | — | `pal_bytes_per_entry=2` 变体被明确拒绝 | ❌ |

- 本作 GRP 的 847 条 SHTXPS **全部是调色板型**：T4 309 + T8 538（`docs/assets_shtxps.md:19` 亦确认“没有 4444/8888 直存样本”）。
- T4/T8 的“4bpp/8bpp”是 **GU 显存格式**：`TEX_SHTXPSParser` 上传时才做 16×8 tile swizzle 和（T4 的）4bpp 打包；**文件里 T4 也按 1 字节/索引展开存**（所以 `pix_bytes == w*h`，不是 `w*h/2`）。不要按 packed 4bpp 去读文件。
- **T32 / F32 在本作不存在**：`tools/shtxps.py`、`docs/assets_shtxps.md` 与 847 条实测均无样本。SHTXPS 是调色板容器，没有 `pal_count` 变体可表达 32bpp 直存/浮点；原型与 `tools/shtxps.py` 对 `pal_count ∉ {16,256}`、`pal_bytes_per_entry != 1`、`sub != "PS"` **一律抛 `TextureError`（unsupported）**，不猜测、不静默降级。若未来在别的游戏/版本遇到 T32/F32（或 T16/16-bit 调色板）SHTXPS，需要另立解码器（不能用本原型的 RGBA 查表路径），并在 `kind()`/`parse_shtxps` 层显式报“未知变体”。

---

## 5. 手写 PNG（`save_png`）

- 输出 8-bit **RGBA（color type 6）**、无隔行、filter 0。
- 结构：签名 `\x89PNG\r\n\x1a\n` → `IHDR`(w,h,8,6,0,0,0) → `IDAT`(zlib.compress(scanlines)) → `IEND`。
- 每行：`b'\x00' + rgba[y*w*4:(y+1)*w*4]`；`IDAT` 单块（数据 < 4GB 无需分块）；chunk 长度/类型/数据/CRC32 均大端。
- `save_png(path, w, h, rgba, compress_level=6)` → 返回 path；`rgba` 长度必须 `w*h*4`。
- 已用 Pillow 之外的方式验证：Pillow 可读（见 `out/grp_*.png`、`out/evt_tex_*.png`）；GUI 可直接加载。

---

## 6. API 参考（`texture_proto.py`）

```python
# 常量
SHTXPS_MAGIC = b"SHTX"; SHTXPS_SUB_PS = b"PS"; SHTXPS_HDR_SIZE = 20
SHTXPS_FMT_T4 = 16; SHTXPS_FMT_T8 = 256
DEFAULT_GRP_PATHS = (...);  EXTRA_MAGICS = ((b"PSC6","model(PSC6)"), (b"PTC\x00","particle(PTC)"), (b"SSAD","SSAD"), (b"PSM0","PSM0"))

class TextureError(Exception): ...        # 解码/越界/格式错误；rle_sniff 失败时带 .partial

# --- RLE ---
rle_decode(src: bytes, expect: int | None = None) -> bytes
rle_encode(data: bytes, literal_max: int = RLE_LITERAL_MAX) -> bytes   # literal-only，往返用
rle_sniff(src: bytes, limit: int = 128) -> bytes                        # 头部快速解压；失败给部分结果

# --- SHTXPS ---
class TexInfo:
    entry; sub; pal_count; pal_bytes_per_entry; w; h; log2w; log2h; pix_bytes; fmt; palette; indices; used; header
    to_rgba() -> (w, h, rgba_bytes)      # 查表展开；索引越界抛 TextureError
    colors_used() -> int                 # 实际被索引到的调色板项数（含 alpha=0 项）
parse_shtxps(data: bytes, entry: int = -1) -> TexInfo      # 输入【已解压】SHTXPS 字节
decode_shtxps(data: bytes, entry: int = -1) -> (w, h, rgba_bytes)   # parse + to_rgba

# --- PNG ---
save_png(path: str, w: int, h: int, rgba: bytes, compress_level: int = 6) -> str

# --- GRP ---
default_grp_path() -> str | None

class GrpArchive:
    __init__(path: str)
    # 属性：path, blob, count, off_unit, size_unit, shift, mask, magic, unk18, data_area, _entries
    __len__() -> int
    entry_info(i) -> dict        # {index, offset, size, raw, raw_word, word, offset_units, size_units, kind, magic, shtxps}
                                 #   shtxps: None | {w,h,fmt,pal_count,pix_bytes,log2w,log2h,colors_used} | {error}
    read(i) -> bytes             # 容器原样（通常 RLE 压缩流）
    bitstream(i) -> bytes        # RLE 解压（别名 decompress）
    kind(i) -> str               # SHTXPS / model(PSC6) / particle(PTC) / SSAD / PSM0 / other / empty
    texinfo(i) -> TexInfo        # RLE + SHTXPS 解析（非贴图抛 TextureError）
    decode(i) -> (w, h, rgba_bytes)
    extract_png(i, out_path) -> dict   # {index,path,w,h,fmt,pal_count,colors_used,colors,pix_bytes,size,offset}
    list_names() -> []           # GRP 无名字表
    find_entry_by_name(name) -> int | None   # int/纯数字字符串→条目号；其它→None
    stats(verify=False) -> dict  # {count, data_area, kinds, shtxps_fmt, tex_ok, tex_bad, file_size, header}

selftest(grp_path=None, out_dir=None, ids=None) -> int
main(argv=None) -> int           # CLI（stats/list/info/png/selftest）
```

设计要点：
- 只读、可重复调用；`entry_info` 不缓存（1271 条很小）；`TexInfo.to_rgba()` 按需展开（256×256 约 256 KB）。
- 越界 `IndexError`（条目号）；格式错误 `TextureError`；非贴图 `TextureError("entry N is not a SHTXPS texture ...")`。
- `read()` 与 `bitstream()` 分离，便于 GUI 同时看原始/解码头部。

### 6.1 与正式模块 `evt_grp.py` 的 API 对照

主程序已把本原型**逐字节复制**为 `D:\DSHWorkplace\EVTStudio\evt_grp.py`（729 行；`sha256` 前 12 位 `cb34a7682a38` 与 `texture_proto.py` 相同，`difflib` 0 差异）。因此 **API 完全一致**：`import evt_grp as grp` 后按上表调用即可；`texture_proto.py` 继续作为原型/测试脚本保留（后续改动请同步两份，或让正式模块只 re-export）。

| 功能 | 符号（两份文件同名） | 说明 |
|---|---|---|
| 打开 GRP | `GrpArchive(path)`；`len(ga)` / `ga.count` | 解析头 + 索引；1271 条；无名字表 |
| 条目元信息 | `entry_info(i)` | 不加载像素；含 `kind`、`shtxps` 头、offset/size/units |
| 原始字节 | `read(i)` | 容器原样（通常 RLE 压缩流） |
| RLE 解压 | `bitstream(i)` / `decompress(i)`；`rle_decode/rle_encode/rle_sniff` | 独立函数可处理任意 EVT/GRP 压缩流 |
| 类型识别 | `kind(i)` | `SHTXPS` / `model(PSC6)` / `particle(PTC)` / `SSAD` / `PSM0` / `other` / `empty` |
| 解析贴图 | `texinfo(i)`；`parse_shtxps(data)` | `TexInfo`：w/h/fmt/palette/indices/`to_rgba()`/`colors_used()` |
| 取 RGBA | `decode(i)`；`decode_shtxps(data)` | `(w, h, rgba_bytes)`；T4/T8 查表 |
| 导出 PNG | `extract_png(i, out_path)`；`save_png(path,w,h,rgba)` | 手写 PNG；`extract_png` 返回 `colors`（去重 RGBA 数）、`colors_used` 等 |
| 全量统计 | `stats(verify=False)` | `kinds` / `shtxps_fmt` / `tex_ok/tex_bad` / header |
| 名字 | `list_names() → []`；`find_entry_by_name()` | 无名字表；仅接受 int/纯数字字符串 |
| 错误 | `TextureError`（`rle_sniff` 失败时带 `.partial`） | 非贴图/越界/未知变体/坏索引 |

> GUI 的“2D 特效贴图预览 + 棋盘底合成”是在 `evt_grp.py` 的 `decode()/extract_png()/save_png()` 之上自行做的裁剪与合成，不依赖 `texture_proto.py` 里没有的新函数；§9 的伪代码即该流程的规格化描述。

---

## 7. 测试结果

### 7.1 `selftest`（前 5 条 + 5 条随机/指定；输出 `out\grp_*.png`）

```
GRP: E:\PPSSPP\魔法禁书目录系列\魔禁PSP解包\GRP\GRP.BIN
  file=27811840 B count=1271 data_area=0x1800
  header: count=1271 off_unit=0x800 size_unit=0x10 shift=16 mask=0xffff magic=0x000302fb unk18=0x902d0
  kinds: {'SHTXPS': 847, 'model(PSC6)': 207, 'particle(PTC)': 101, 'other': 75, 'SSAD': 29, 'PSM0': 10, 'empty': 2}
  SHTXPS fmt: {'T8': 538, 'T4': 309}

id     size     dims        fmt  pal   used   colors png
0      1056     256x16      T8   256   1      1      out\grp_0000.png
1      1152     256x16      T8   256   2      2      out\grp_0001.png
2      5632     256x256     T8   256   255    255    out\grp_0002.png
3      10848    256x256     T8   256   252    252    out\grp_0003.png
4      1056     256x16      T8   256   1      1      out\grp_0004.png
83     2912     256x16      T8   256   40     40     out\grp_0083.png
546    3104     128x128     T4   16    16     16     out\grp_0546.png
214    36832    256x256     T8   256   256    256    out\grp_0214.png
1195   14064    256x128     T8   256   256    256    out\grp_1195.png
693    2992     128x64      T4   16    16     16     out\grp_0693.png

selftest ok: 10 PNG -> D:\DSHWorkplace\EVTStudio\_research\out
```

（`size` = 容器内压缩字节数；`used` = 被索引到的调色板项数；`colors` = 输出 RGBA 中不同颜色数。前 5 条是极小/近空贴图（1–2 色），属正常数据。）

### 7.2 其它校验

- 全量 847 条 SHTXPS：RLE 解压 + 解析 + `to_rgba` 全部成功；与参考 `tools/shtxps.py` 输出逐条一致（0 mismatch）。
- `rle_encode`/`rle_decode` 往返：对全部 847 条解压结果 re-encode/decode 一致。
- 1271 条 `kind` 分类与参考 `rle_sniff`（修后）一致：SHTXPS 847、PSC6 207、PTC 101、SSAD 29、PSM0 10、other 75、empty 2。
- **754 证据**：`GrpArchive.bitstream(754)` = 1168 B PSC6，含 ASCII `EF03_MAELSTROM_M00`；已落盘 `out\grp_0754.psc6`。
- EVT 5 张贴图（`out\evt_tex_*.png`）：全部为真实 SHTXPS；统计见 §8.7。
- 全 EVT 扫描（63 条）：193 对 op0x0c/op0x0d 中 **181 对 type-6**（754: 113 对/56 eid；792: 28；17: 28；14: 8；541: 2；891: 2）+ **12 对 `EVS=-1`**，type-6 仅 6 个 id（见 §8.6）；映射表 TSV 386 行。

---

## 8. EVT 2D 特效贴图映射 —— 结论

### 8.1 可操作规则（给预览器）

对每个 EVT 条目 `eid` 的每个 TT 节点（`op ∈ {0x0c, 0x0d}`）：

1. `script = TT.script`（s16；-1 表示无脚本 → 跳过）；取 `EVT.scripts[script]` 的**脚本数据块**。
2. `evs_rec = s16(script + 4)`。
3. 若 `evs_rec < 0`：**该特效无贴图**（`tile = -1`；全屏/条带叠加层，仅用 quad 大小/颜色/UV，不采样贴图）。
4. 否则读 `EVS[0]`（`EVT.evs[0]`）：`count = u32(EVS[0] + 0)`；记录 `i` 位于 `EVS[0] + 4 + 12*i`：`type = s16(+0)`、`id = s16(+2)`。取 `rec = evs_rec`（越界则跳过）。
5. 若 `type == 6`（TEX）：`rid = id` 即 **GRP 条目号**。`TEX_RegistGrpAsset(rid) → TEX_LoadSHTXPS → FSYS_SafeReadFile(pkg=0 = GRP.BIN, fid=rid)` → `GRP[rid]` 应解码为 SHTXPS。
   - 重映射：`EVT_Sub_156B8(eid, 6, rid)` 仅在“战斗舞台 remap 表”里有 type=3 行，EVT 场景返回 0 → 原样。**不要**对 type 6 做别的 id 变换。
6. 若 `type != 6`：该 EVS 记录不是贴图（type 1=MAP、3=MDL、8=PTC）；op0x0c 仍会用其 `rec` 做槽位匹配，但 EVS[0] 里实际只有 type 6/8/0/3；type 6 分支是唯一贴图路径。实测 op0x0c/op0x0d 引用的 EVS 记录除 type 6 外只剩 EVS=-1。
7. 帧/UV：对**当前生效的 key**（`keys[j]`，按时间窗选，见 §8.5）取 `frame = s8(key_data[10 + 4*f])`（`f=0`；193 个 `keys[0]` 全为 0；304 个 key 里 281 个 `frame=0`、23 个 `frame=1`——后者全是 eid 38–60 的 s5 第 2 个 key，使用 script f1=(8,4,8,8)）；`rect = 4×s16(script + 0xa + 8*frame)` = `(u, v, w, h)`；`tile_hi = s8(key_data[11 + 4*f])`（全 304 个 key 恒 0）。
8. `st8 = s16(script + 8)`：`1` → 居中（`c0=w/2, c2=h/2`）；`0` → 左上锚定（`c0=c2=0`）。
9. 绘制参数（op 0x0d 的 blob，供预览定位/着色，详见 `op_spec.md`）：`flags = u16(blob+0)`（0x1212），其后依次为 `pos(x,y)`、`angle`、`scale(x,y)`、`color(R,G,B,A)`；`tile = (tile_hi << 8) | tex_slot`；`prim` 由 `s8(key_data[9])`（1→0x1a1，2→0x1a2，3→0x1a4，其它→0x1a0）；颜色 = `A*0x80/0xff<<24 | (R,G,B)*0x80/0xff`（`evs_rec>=0` 时）。
10. **预览**：把 `GRP[rid]` 解码成 RGBA；用 `rect` 裁剪出区域作为特效图块；`st8`/`scale` 决定 quad 尺寸与锚点。`rid=754` 无法解码为贴图 → 占位；`rect` 越界 → clamp 并在 UI 标注。

### 8.2 调用链证据（反编译 / asm）

| 环节 | 证据 |
|---|---|
| 分发 | 处理函数表 `0x08A1099C`（25×{fn,mask}）：op 0x0c→`0x08814498`（mask 0x1288）；op 0x0d→`0x0881412C`（mask 0x1180）；`0x08814498` 是 `j 0x08816264` 跳板（也服务 0x0e/0x13/0x14/0x16/0x17/0x18）。`EVT_Sub_1412C`：`phase & 0x180` 时 `EVT_AllocWorkBuffer` + `EVT_Sub_123A8(evsidx,0)`（音效入队），再 `EVT_Sub_16264`。 |
| case 0x0c | `08816264_EVT_Sub_16264.c:595-713`（asm 表 `0x089877e8`：op 0x0c→`0x088168C4`；phase 0x1000 体 `0x08816E50..0x08816F98`）。`iVar19 = *(node+4)`（状态块/脚本副本），`iVar18 = iVar19+4`（帧表基址）。phase 8：`EVS0 = **(prog+0x14)`；`raw = s16(EVS0 + rec*0xc + 6)`；`resolved = EVT_Sub_156B8(s16(prog+4), 6, raw)`，0 则 raw；在 16×8 槽表里按 `state+0x12+8i == resolved` 找槽 → `state+6 = slot`（找不到 `-1`）。phase 0x1000：`c4/c6/c8/ca = s16(state+0xa+8*frame + {0,2,4,6})`；`type = s8(key_data+9)`；`tile_hi = s8(key_data+8+4*frame+3)` 写 `state+0x10+8*slot`；`state+0x8c=1`；`st8==0 → c0=c2=0`，否则 `c0=c8>>1`、`c2=ca>>1`。 |
| case 0x0d | `08816264_EVT_Sub_16264.c:714-...`（asm 0x088169B4 守卫；绘制体 `0x08817598..0x088178B8`）。`phase==0x1000` 且 `(evs<0 || slot>=0) && active`：`EVT_Sub_12238(&local, blob[0], blob+4, 1)` 解析 pos/angle/scale/color；写 `state+0x94..`；`tile = evs<0 ? -1 : (s16(state+0x10+8*slot)*0x100 + s16(state+0xe+8*slot))`；`prim` 按 `state+0x93`；UV 角 `(c4,c6),(c4,c6+ca),(c4+c8,c6+ca),(c4+c8,c6)`；quad 局部角 `(-c0*sx,-c2*sy)` 起、宽 `f(c8)*sx` 高 `f(ca)*sy`（`st8=1` 时对称 `±w/2*sx, ±h/2*sy`；`st8=0` 时 `(0,0)..(w*sx,h*sy)`）；按 `angle` 用 `Chara_Sub_14FBA4/14F9DC`（sin/cos）旋转并加 `pos`，取整写屏幕坐标；UV `<<4`；组结构体调 `state+0x238` 回调或 `UI_Sub_11B9A4`；末尾 `state+0x8c=0; state+0xa8 += DAT_08a0ca2c`。 |
| 资源加载 | `088157f0_EVT_LoadDatFile.c:74-99,152-167`：type 6 分支 `EVT_Sub_156B8(s16(prog+4),6,id)` → 0 则原 id → 查 16 槽表（`state+0x12+8i == resolved` 则跳过；空槽 = `s16(state+0xc+8i)<0`）→ 写 `orig=state+0xc+8i`、`slot=TEX_RegistGrpAsset(resolved,0,0x8f,0,0,0)` 到 `state+0xe+8i`、`resolved` 到 `state+0x12+8i`、`BTLNET_Sub_11A5E4(slot,0,1)`。 |
| 贴图加载 | `0880b584_TEX_RegistGrpAsset`：`0x8828cf4` 描述表（stride 0x18：+0 flags、+4 fid）；先 dedup 返回已有槽，否则找空槽 → `TEX_LoadSHTXPS(fid, slot, …, 0)`；`0880b3c4_TEX_LoadSHTXPS`：槽上限 292（`u16@0x08840808`，错误串 `"tex page over"`）→ `FSYS_SafeReadFile(0, fid, 0x8fc7008c, 0x80000)` → `Shade_DecodeRLE` → `TEX_SHTXPSParser`。 |
| FSYS | `088049e4_FSYS_Init`: `FSYS_Sub_107584(&PTR_aGrpBin_08987478, &PTR_DAT_089874b4, 7)`；归档名（image 字符串 `0x08a01afc..`）：`GRP.BIN, DAT.BIN, EVT.BIN, ADV.BIN, FARC.BIN, PSPSND.BIN, PSPBGM.BIN` → **TEX 读 pkg 0 = GRP.BIN**（EVT 读 pkg 2 = EVT.BIN，印证 `BtlStagePrg_Sub_15108` 里 `FSYS_SafeReadFile(2, param_1, …)`）。`FSYS_ReadFile` 与 §2 同一公式（`fid = idx % 10000`）。 |
| 重映射表 | `088156b8_EVT_Sub_156B8(progId,type,id)`：表在 `*(u32*)0x0882B794 + 0x136`，32×8B `{s16 progId,+2 type,+4 id,+6 mapped}`，命中返回 mapped，否则 0。唯一 writer `088155ac_BtlStagePrg_Sub_155AC`；其唯一调用者 `BtlStagePrg__vfunc_4@08859fc0` 3 处全是 type=3 → **EVT 场景无 type-6 重映射**。 |
| 2D 状态全局 | `state = *(u32*)0x0882B794`（asm `lui 0x883; lw -0x486c`；旧反编译 `_DAT_24e700xx` = state+xx）。旧标签→真实偏移：`9c→8c`(active)、`a3→93`(type)、`a4/a8→94/98`(pos)、`ac→9c`(angle)、`b0/b4→a0/a4`(scale)、`b8→a8`(acc)、`bc→ac`(color)、`c0/c2→b0/b2`、`c4/c6/c8/ca→b4/b6/b8/ba`、`148/14c`?（回调 `238/23c`，另一组 `240/244`）。16 槽表在 **state+0xc..+0x8b**，每条 8B（`+0` 原始 EVS id、`+2` tex_slot、`+4` tile_hi、`+6` resolved id）。 |

### 8.3 EVS[0]（EVT 条目资源表）

- 位置：`EVS[0]` = 每个 EVT 条目 EVS 数组第 0 项；`EVT.evs[0]` 原始字节。
- 布局（`088157f0` 实测 + 全 EVT 校验）：`+0 u32 count`；记录 `i` 于 `+4 + 12*i`：`{+0 s16 type, +2 s16 id, +4 u32, +8 u32}`。`EVS[0]` 长度 = `4 + 12*count`（如 eid12：count=15，len=184 ✓）。
- 实测记录（eid12）：`0..9`：type 3 id 705,515,525,742,743,745,738,741,744,746；`10`：type 8 id 911；`11`：type 0 id -1；`12`：**type 6 id 754**；`13`：**type 6 id 792**；`14`：type 8 id 932。
- **type 语义**（`088157f0` 分支）：`1`=MAP（查 `&DAT_a6000002` 表 → `MAP_LoadByKindNo_2`）；`3`=MDL（查模型表 → `MDL_LoadByKindNo`，回写 resolved 到 `rec+6`）；`6`=TEX（见上，不回写）；`8`=PTC（查 `&DAT_8fb10004` → `PTC_AllocParticleData`，回写 `rec+6`）；其它忽略。
- **各 type 有各自命名空间**：type 3 的 id 落在 GRP 时既有 PSC6（742..746）也有 SHTXPS（705,515,525…），证明 type 3 的 id 是“模型表索引”而非 GRP 号；**只有 type 6 实测 id = GRP 条目号**（5 张 SHTXPS 与 rect 内容吻合）。
- 全 EVT EVS[0] 的 type-6 引用：按**引用它的 EVT 条目数**计 `{14: 4, 17: 2, 541: 2, 754: 56, 792: 28, 891: 2}`；按 `(eid, script)` 对计 `{14: 8, 17: 28, 541: 2, 754: 113, 792: 28, 891: 2}`（见 §8.6）；除 754 外全部是 SHTXPS。

### 8.4 脚本状态块（`EVT.scripts[script]`，2060 B）

```
+0x00  u32   0x00000007（常量/标志；所有 2D 特效脚本均 7）
+0x04  s16   EVS 记录下标（eid12 s17→12, s18→13；与 EVS[0] rec 对应）
+0x06  s16   运行时槽位（初值 -1；op0x0c phase8 写入）
+0x08  s16   居中标志（1：c0=w/2,c2=h/2；0：c0=c2=0 左上锚定）
+0x0a  帧表：每帧 8B = 4×s16 {u, v, w, h}；共 256 帧（0x0a..0x80a 内）＋尾部 2B
```

- 帧表验证（eid12）：s17 `…6100 0100 1e00 1e00…` → f0=(97,1,30,30)，f1=(0,0,128,128)；s18 `…2000 3000 2000 1000…` → f0=(32,48,32,16)，f1=(0,0,128,128)。其余帧为补齐值；`17` 的脚本 f0=f1=f2=(0,0,256,64)；`541`/`891` 的 f0 与图像内容吻合。
- `op0x0c` 的 key 数据在载入时被 `EVT_Sub_10F48` 特判裁剪到有效帧前缀（`*pcVar7 == 0x0c` 分支），所以 key 数据的有效长度 ≠ EVT 原表长度；实际绘制只用 frame 0。

### 8.5 op0x0c key 数据与帧选择（实测 + 反编译）

- key 数据布局（`EVT` 中 `key.data`）：`+0 u32 t0`、`+4 u32 t1`（时间窗）、`+8` 起为帧记录（4B/条）：
  - `rec[f]` 位于 `data + 8 + 4*f`：`+0 s16 hold/word`、`+2 s8 frame_idx`、`+3 s8 tile_hi`；
  - frame `f` 的保持时长 = `s16(data + 12 + 4*f) << 5`（= `rec[f+1].+0`）；`frame_idx` 高字节置位（`0xff`）为结束哨兵。
- 游标推进/混合（`16264.c:631-649, 678-698`）：`cursor = blob[0]`；`elapsed = s16(blob+2)`；`hold = rec[cursor+1].+0 << 5`；到点则 `cursor++`（遇哨兵/越界停止）；`cursor>=1` 时若 `rec[cursor].+0 > 0` 直接 snap，否则若 `rec[cursor+1].+0 >= 1` 则在 `rec[cursor-1]` 与 `rec[cursor]` 间按 `elapsed/hold` 线性混合 rect（`DAT_08a0ca1c/24`），否则 snap。
- **多 key 时间窗**：193 个 op0x0c TT 共 **304 个 key**（每 TT：1 个 98、2 个 85、3 个 6、4 个 2、5 个 2）。每个 key 是一个时间窗 `[t0,t1]`（毫秒量级）；`keys[0]` 通常从 0 或特效起点开始，后续 key 是同一特效的其它时间窗/阶段。**op0x0c 与 op0x0d 的 key 数不必相等**（193 对中：107 对完全一致；166 对时间窗并集一致；27 对 op0x0d 有段内空隙/并集不等，如 eid12 s17：op0x0c 3 段 (1920–5631)(12800–17279)(19168–28447)，op0x0d 7 段只覆盖 (1920–5631) 与 (19168–28447)）。→ 预览/回放时**按时间 t 各自取生效 key**：`t ∈ [key.t0, key.t1]`（op0x0c 定 frame/type；op0x0d 定 pos/angle/scale/color）；某时刻无 op0x0d key 时的行为属运行时调度，不在贴图映射范围内。
- **实测（全 304 个 op0x0c key）**：每个 key 仍为**单帧**（`rec[1].+2 = 0xff` 哨兵；`rec[0].+0 = 0x100*type`），**不存在多帧翻页动画**；`type ∈ {1,2}`：type1 220 个（其中 23 个 `frame=1`，全是 **eid 38–60 的 script 5 的 key1**，t0≈9600–12480，rect 由 f0 `(0,4,8,8)` 变为 f1 `(8,4,8,8)`）、type2 84 个；`tile_hi` 恒 0；`keys[0]` 193 个全部 `frame=0`（type1 143、type2 50）。
- `t0/t1` 与 op0x0d blob 的 flags（0x1212 恒）给出特效时间窗/绘制参数，见 TSV 与 §8.8。

### 8.6 全量映射（386 TT / 193 对）

`out/evt_2d_effects.tsv` 列：`eid, tt, op, script, keys, evs_rec, evs_type, rid, grp_kind, dims, rect_used, frame_idx, tile_hi, type(data9), st0, st6, st8, k0_t0, k0_t1, op0d_blob0`。

计数口径：**193 对 = 181 对 type-6 + 12 对 `EVS=-1`**，覆盖 **56 个 EVT 条目（eid 2、6–60）**；按 `(eid, script)` 去重后各 rid：**754 = 113 对 / 56 个 eid；792 = 28 对 / 28 个 eid；17 = 28 对 / 2 个 eid；14 = 8 对 / 4 个 eid；541 = 2 对 / 2 个 eid；891 = 2 对 / 2 个 eid**（TSV 每对占 2 行：op=12 与 op=13）。

按 (rid, rect, st8, type) 汇总（`eid/script` 为只出现一次的“有效 mapping”；op0x0c 与 op0x0d 成对、同 script）：

| rid | GRP 类型 | 尺寸 | rect (u,v,w,h) | st8 | type9 | 出现的 eid / script |
|---|---|---|---|---|---|---|
| — | 无贴图（EVS=-1） | — | (0,0,128,272) | 1 | 1 | eid 6,8（各 1 个 script） |
| — | 无贴图 | — | (0,0,128,512) | 1 | 1 | eid 7,9（各 1 个 script） |
| — | 无贴图 | — | (0,0,480,48) | 1 | 1 | eid 6,7,8,9（各 1 个 script） |
| — | 无贴图 | — | (0,0,512,512) | 0 | 1 | eid 6,7,8,9（各 1 个 script，全屏） |
| **14** | SHTXPS | 256×64 T4 | (0,0,256,64) | 1 | 1/2 | eid 6（s4,s5）、eid 7（s5,s6）；共 4 对 |
| **14** | SHTXPS | 256×64 T4 | **(0,64,256,64)** ⚠ 越界 | 1 | 1/2 | eid 8（s4,s5）、eid 9（s5,s6）；共 4 对 |
| **17** | SHTXPS | 512×512 T8 | (0,0,256,64) | 0 | 1 | eid 18,19（每 eid 14 个 script：s6–9、s12–21）；共 28 对 |
| **541** | SHTXPS | 128×128 T4 | (1,1,44,62) | 1 | 1 | eid 14,15（各 s7）；共 2 对 |
| **754** | **PSC6 模型** ⚠ | — | (97,1,30,30) | 1 | 2 | eid 10–37（28 个 eid，34 对；eid 18/19 为 s42；eid 26/27 各 3 个 script） |
| **754** | PSC6 ⚠ | — | (0,56,64,8) | 1 | 2 | eid 2（s2）、6（s6,s7）、7（s3,s7）、8（s6,s7）、9（s3,s7）；共 9 对 |
| **754** | PSC6 ⚠ | — | (96,0,32,32) | 1 | 2 | eid 2（s3）；1 对 |
| **754** | PSC6 ⚠ | — | (96,96,32,32) | 1 | 1 | eid 38–60（23 个 eid，各 s3）；23 对 |
| **754** | PSC6 ⚠ | — | (4,16,24,32) | 1 | 1 | eid 38–60（各 s4）；23 对 |
| **754** | PSC6 ⚠ | — | (0,4,8,8) | 1 | 1 | eid 38–60（各 s5）；23 对 |
| **792** | SHTXPS | 128×128 T4 | (32,48,32,16) ⚠ 透明区 | 1 | 1 | eid 10–37（28 个 eid，各 1 个 script）；共 28 对 |
| **891** | SHTXPS | 128×128 T4 | (1,1,62,62) | 1 | 2 | eid 34,35（各 s25）；共 2 对 |

- 每个 `(eid, script)` 对应一对 op0x0c（tt 奇数附近）+ op0x0d（tt+1）；eid 10–37 全是“754 + 792 成对”，eid 38–60 只引 754（3 对/条），eid 18/19 额外有 14 对 17 + 1 对 754。
- 各 eid 的完整列表见 TSV（`eid` 列）；`keys` 为 op0x0c key 数；`k0_t0/k0_t1` 为 key0 时间窗（毫秒量级）。**TSV 的 `rect_used/frame_idx/type(data9)/k0_t0/k0_t1` 均取 `keys[0]`**；多 key 细节见 §8.5（唯一影响 rect 的是 eid 38–60 的 s5 key1 → f1=(8,4,8,8)，该 rid=754 为 PSC6 占位）。

### 8.7 与贴图内容对照、UV 异常

5 张真实贴图的 RGBA 统计（`probe21`）：

| rid | 格式 | 调色板/颜色 | 非透明像素 | alpha>0 范围 | 内容 | rect 覆盖 |
|---|---|---|---|---|---|---|
| 14 | 256×64 T4 | RGB 恒 `0x20`，16 级 alpha（0..254） | 13462/16384 | x0..252, y0..62 | **深色 alpha 渐变笔刷/擦除遮罩**（右端有飞白） | (0,0,256,64)：16 色全，82.2% 不透明，✓；**(0,64,256,64)：越界，0 像素** ⚠ |
| 17 | 512×512 T8 | 256 色全彩 | 118719/262144 | x8..511, y0..463 | **角色立绘/表情图集**（Index 全身 + 表情格 + 面部动画格） | (0,0,256,64)：107 色，9.0% 非透明，仅顶部头发 ⚠（偏空但可能是有意取景） |
| 541 | 128×128 T4 | alpha 仅 0/255，暗红底 | 16239/16384 | 全 | 链条（x≈20..35, y0..90）+ 右上纹章 + 底部红色枝状 | (1,1,44,62)：100% 不透明（2728 像素），覆盖链条，✓ |
| 792 | 128×128 T4 | RGB 恒 `0x808080`（含 1 色 `e0e1e5ff`），alpha 渐变 | 3375/16384 | x1..127, **y0..42** | **纯 alpha 形状图**：顶部柔光竖纹/亮点（y0..31），y≥43 全透明 | (32,48,32,16)：**512 像素全为 `80808000`（alpha=0）**，0% 覆盖 ⚠ |
| 891 | 128×128 T4 | RGB `0x808080` + alpha 渐变 | 8368/16384 | 全 | **效果图集**：左上柔光团、上中 8 角星、右上柔块/模糊方块、竖条/波浪条、左下圆环、右下 4×4 小形状格 | (1,1,62,62)：47.2% 非透明，覆盖柔光团+星形，✓ |

**异常与未解点**：

1. **754（最大未解）**：EVS type-6 引用 **113 对（56 个 eid）**，但 `GRP[754]` = PSC6 模型，解压 1168 B，内含字符串 **`EF03_MAELSTROM_M00`**（还有 `0x3f...` 浮点/顶点/索引表；`out/grp_0754.psc6`）。旁证：同一 EVT 集合里其它 PSC6（742..746 等）为 5–40 KB 的模型；754 很可能是“2D/3D 特效模型”，却被 EVS 当作 type 6（TEX）引用。**已排除**：FSYS 包映射（pkg0=GRP 铁证）、`EVT_Sub_156B8` 重映射（唯一 writer 只写 type 3）、EVS 记录偏移（type/id 字段经 157f0 反编译 + EVS 长度公式双重确认）。**可能解释**（未证实）：(a) 数据把“特效模型/占位”误标成 type 6；(b) 旧版本里 754 曾是 128×128 贴图图集（其 rect 都在 128×128 内），此版本 GRP 换成了 PSC6，EVT 数据未同步；(c) 存在我们未发现的运行时替换。**预览建议**：754 显示占位（“PSC6 模型 EF03_MAELSTROM_M00，非贴图”）；若游戏内对应特效确实出现，需另行定位其真正贴图来源。
2. **792 的 UV 全透明**：rect (32,48,32,16) 落在 y=48..64（内容仅到 y=42）。可能是：UV 系/偏移约定不同、该图集与脚本不匹配、或 792 的“可见内容”被其它层叠加（如 754 的模型/粒子参与合成）。eid 10–37 的 792 特效在 eid12 里的 op0x0d 参数是 **pos=(240,136)、angle=0、scale=(16,18)、color=(0,0,0,0x40)（黑 25%）**——32×16 的 rect 被放大到 **512×288 覆盖全屏**，即“全屏暗化”；同条目 754（s17）为 pos=(240,136)、scale=(16,9)、color=(0xe0,0xff,0xff,0x80)。从 alpha 图看 792 的亮纹只在 y0..42；若想预览到纹理本身，应取整图或顶部区域（如 rect (0,0,32,16)），而非 (32,48,32,16)。**预览建议**：792 显示整图 + rect 框叠加，并标注“rect 区域透明，实际效果为全屏暗化”。
3. **14 第二 rect 越界**：eid 8/9 的 (0,64,256,64) 超出 256×64 高度（若贴图是 256×128 则恰为下半幅）。**预览建议**：clamp 到 (0,64,256,0) 即空；提示“越界”。
4. **17 的取景偏空**：rect (0,0,256,64) 只覆盖立绘顶部头发（9% 非透明）。可能是“角色出现闪光/顶部裁切”类效果（eid18/19，时间窗 t0≈13760–14016..16383，接近条目末尾），也可能同属数据/版本问题。
5. **54 号 op0x0d 的 `blob+4` 字段**（pos/angle/scale/color）由 `EVT_Sub_12238` 按 `flags` 位解析（0x1/2/4→字段1 1/2/3 分量；0x10/20/40→字段2；0x100/200/400→字段3；0x1000→字段4；0x4000→字段5；每分量 4B）；EVT 里 flags 恒 0x1212 → 字段1=pos(2f)、字段2=angle(1f)、字段3=scale(2f)、字段4=color(RGBA 4B)。**注意**：`blob[0..1]=0x1212` 是 `EVT_Sub_12238` 的 flags，**不是贴图 id**（早期线索里的 `0x1212` 即此）。
6. `st8` 的语义按 asm（`state+8==0 → c0=c2=0`；否则 `c0=c8>>1,c2=ca>>1`）与 `op0x0d` 的 `f(c8)/f(ca)` 组合为“居中/左上锚定”；对 `st8=0` 的 17（rect 256×64）实际 quad 从 pos 起向右下铺 256×64*scale；对 `st8=1` 的 541/891/792/754 为以 pos 为中心的 quad。预览时按此还原位置。
7. 未验证：`prog+8`（`op0x0d` 的 `local_d0`，进 `UI_Sub_11AFD4`）、`state+0x238/0x23c` 回调（非空时替代 UI 队列）、队列消费者/最终渲染参数（位于 2D 绘制队列 `UI_Sub_11B9A4 → UI_Sub_11B120/11B620 → UI_Sub_117A2C`；未逐条追到 GPU 命令）。这些不影响“贴图/rect 属于哪张 GRP 贴图”的判定。

### 8.8 EVT 引用的 5 张贴图清单与用途（结合 op0x0d 绘制参数）

由全 EVT 的 op0x0d blob 解析（`EVT_Sub_12238`：flags=0x1212 → pos(2f)、angle(1f)、scale(2f)、color(RGBA 4B)）汇总；屏幕 480×272，中心约 (240,136)。`pos/scale/angle/color` 为原始值（渲染时 color 的 RGB/A 会再 ×0x80/0xff）。

| rid | 贴图 | 内容（实测） | 引用条目 / 时间窗 / 尺寸/姿态（op0x0d） | 用途（推断） | 预览注意 |
|---|---|---|---|---|---|
| **14** | 256×64 T4 | 深色（RGB 0x20）**alpha 渐变笔刷**，16 级 alpha，右端飞白 | eid 6–9；时间窗 0–2047（op0x0c k0 0–1343 type2，k1 1344–2047 type1）；pos y=208、x∈{136,200,280,344}；scale 0.9–1.5（含 (1.18, 7.15) 拉伸）；angle 0/±0.1/±0.31；color 白 alpha 0x00/0x0c/0x17/0xff；eid6/7 rect=(0,0,256,64)，eid8/9 rect=(0,64,256,64) | **画面切换/标题的横向擦除·淡入遮罩**（alpha 由 0→0xff 渐显，位置沿屏幕下方横扫） | eid8/9 rect 越界（y=64，0 像素）→ clamp+标注 |
| **17** | 512×512 T8 | 全彩角色立绘/表情图集（Index 全身 + 表情格 + 面部动画格） | eid 18/19；`t0≈13760–14016..16383`（接近条目末尾）；每 eid 14 个 script；pos 散布屏幕内外 (-60,280)..(570,0)；scale 0.5–3.0；angle 多值；color 灰/黑/白 alpha 0xff；rect=(0,0,256,64) | **角色立绘顶部发丝切片作残影/飞散/旋转切片特效**（同一 256×64 切片多份，不同位置/旋转/缩放；st8=0 左上锚定） | rect 只覆盖顶部发丝（9% 非透明），整图其余为立绘/表情格；预览按整图+rect 框 |
| **541** | 128×128 T4 | 暗红底 + 左侧**链条**（x≈20..35,y0..90）+ 右上纹章 + 底部枝状 | eid 14/15；`t0=3200..3775`；pos=(250,150)；scale=(5,5)；angle=1.0472 rad(60°)；color 白；rect=(1,1,44,62) | **居中放大的链条/锁链竖幅特效**（44×62→220×310，旋转 60°） | rect 与内容吻合 ✓ |
| **792** | 128×128 T4 | 纯 alpha 形状：RGB 恒 0x808080，顶部柔光竖纹/亮点（y0..42），y≥43 全透明 | eid 10–37（28 条）；`t0` 0..26687 不等；pos=(240,136) 屏幕中心；scale=(16,18)；angle=0；color=0x00000040（黑，alpha 64）；rect=(32,48,32,16) | **全屏暗色遮罩/闪暗叠加**（32×16→512×288 覆盖整屏，约 25% 黑；与 754 成对，可能用于“暗化+漩涡”组合） | **rect 区域全透明**（内容在 y0..42）→ 按整图 + 全屏暗化/rect 框标注 |
| **891** | 128×128 T4 | 效果图集：柔光团、8 角星、柔块/模糊方块、竖条/波浪条、圆环、4×4 小形状格 | eid 34/35；两段窗口 8640–9087 与 11008–11455；pos=(270,220)；scale=(15,15)；angle=0；color=0x1020ffff（偏蓝白）；rect=(1,1,62,62) | **大范围蓝白色爆发/闪光**（62×62→930×930 覆盖全屏，星形/柔光/圆环图集，st8=1 居中） | rect 覆盖左上柔光团+星形（47% 非透明），✓ |
| **754** | **PSC6 模型**（1168 B，含 `EF03_MAELSTROM_M00`） | 非贴图；EVS type-6 引用 **113 对 / 56 个 eid** | eid 2,6–37,38–60；rect=(97,1,30,30)（eid10–37，34 对）/ (0,56,64,8)（eid2,6–9，9 对）/ (96,0,32,32)（eid2，1 对）/ (96,96,32,32),(4,16,24,32),(0,4,8,8)（eid38–60，各 23 对）；op0x0d 参数丰富（pos 覆盖中心/四周，scale 0.25..80，angle 0/π/2/其他，color 多种） | **未解**：GRP[754] 是特效模型（MAELSTROM=漩涡）；其 rect 全在 128×128 内，暗示原数据里可能对应过 128×128 图集/特效；与 792 在 eid10–37 成对，可能为“全屏暗化 + 漩涡”特效的模型/贴图组合（推断） | 占位显示“PSC6 模型，非贴图”；eid38–60 可折叠 |

- 5 张真实贴图的 PNG：`out/evt_tex_0014.png`、`out/evt_tex_0017.png`、`out/evt_tex_0541.png`、`out/evt_tex_0792.png`、`out/evt_tex_0891.png`；754 的 PSC6：`out/grp_0754.psc6`。
- 用途为结合内容、rect、op0x0d 位置/旋转/缩放/颜色与时间窗的**推断**，用于预览时的标注与排序；不是运行时语义的硬结论。

---

## 9. 预览配方（给 GUI / 正式模块）

```python
# 伪代码：按 eid 列出可见的 2D 特效贴图
grp = GrpArchive(GRP_PATH)
evt = ...  # 解析 EVT.BIN[eid]（见 op_spec.md / tools/bytecode.py）：evs[], scripts[], tts[]
EVS0 = evt.evs[0]
for tt in evt.tts:
    if tt.op not in (0x0c, 0x0d) or tt.script is None: continue
    # 成对去重：对每个 (script) 只处理一次（op0x0c 取帧/类型，op0x0d 取绘制参数）
    st = evt.scripts[tt.script]            # 状态块
    rec = s16(st, 4)
    st8 = s16(st, 8)
    rid = None; kind = None; rect = None; t9 = None; frame = 0; tile_hi = 0
    if rec >= 0:
        typ, rid = s16(EVS0, 4+12*rec), s16(EVS0, 6+12*rec)
        if typ != 6: continue
        kind = grp.kind(rid)
        if kind != "SHTXPS":
            emit_placeholder(eid, rid, kind)      # 754 → PSC6 占位
            continue
        key = tt_key_at_current_cursor(tt, st)   # 或直接取 keys[0]（本作 op0x0c 全部单帧）
        frame  = s8(key, 10)                      # 实测 0
        tile_hi= s8(key, 11)                      # 实测 0
        t9     = s8(key, 9)                       # 1 或 2
        rect   = s16x4(st, 0xa + 8*frame)         # (u,v,w,h)
    else:
        # 无贴图叠加层：rect = s16x4(st, 0xa+8*frame)，tile=-1
        rect = s16x4(st, 0xa + 8*frame)
    # 预览：整图 + rect 高亮；越界/透明区给出提示
    w, h, rgba = grp.decode(rid)
    crop = crop_rgba(rgba, w, h, *rect)           # clamp；若 rect 覆盖 0 个非透明像素 → 标注
    emit(eid, tt.script, rid, kind, rect, crop, st8=st8, type9=t9,
         tile_hi=tile_hi, tile=(tile_hi<<8) | tex_slot)
```

- EVT 条目 12 的例子：`op0x0c TT[1]`（key0 `frame=0`, `tile_hi=0`, `type=2`, `t0=1920..5631`）→ `script17` → `EVS rec 12` → **GRP 754（PSC6，占位）**，rect (97,1,30,30)；`op0x0c TT[3]` → `script18` → `rec 13` → **GRP 792**（SHTXPS 128×128），rect (32,48,32,16)，`st8=1`，`type=1`。op0x0d 的 `TT[2]` blob：flags=0x1212、pos=(240,136)、angle=0、scale=(16,8)、color=(224,255,255,128)；`TT[4]` blob：pos=(240,136)、angle=0、scale=(16,18)、color=(0,0,0,64)。
- 建议预览 UI 对每个特效显示：`GRP[rid]` 整图 + rect 框、`st8`（居中/锚定）、`type9`（prim 0x1a0/1a1/1a2/1a4）、以及异常标注（754=PSC6；792 rect 全透明；14 rect 越界；17 取景偏空）。
- 已知 `eid 38–60`（23 个条目）只引 754，可整体折叠显示；`eid 10–37` 为“754 + 792”成对；`eid 6–9` 为“EVS=-1 叠加层 + 14 + 754”；`eid 18/19` 为“17 + 754 + 792”。

---

## 10. 未解点 / 后续建议

1. **754** 的 type-6 引用：建议查 `PSC6` 解析/`EF03_MAELSTROM_M00` 的加载路径（`MDL_LoadByKindNo` 等）以及 EVT 数据版本差异；或按“特效模型”单独渲染。若能在游戏里看到这些特效的实际画面，可反推 754 是否被替换/忽略。
2. **792 / 17 / 14 的 UV 语义**：确认 `rect` 是否直接为像素 UV（本作 code 是 `(u*16, v*16)` 定点写入队列），以及是否有额外的 page 偏移/翻转；可在模拟器里截帧对比 792 亮纹出现的屏幕位置，反推真实区域。
3. 队列消费者到 GPU 的字段（`UI_Sub_11B620` 的 UV 写入/顶点格式）未完全追踪；不影响贴图归属。
4. EVT 条目头/EVS/scripts/TT 容器字段以 `op_spec.md` 为准；本文 §8 只覆盖贴图链。

---

## 11. 参考

- 文档：`D:\DSHWorkplace\eboot-re\docs\19_shtxps_to_png.md`、`docs\assets_shtxps.md`、`docs\15_assets_full.md`、`docs\10_data_files.md`、`docs\06_*.md`、`docs\04_*.md`、`docs\07_*.md`
- 参考实现：`D:\DSHWorkplace\eboot-re\tools\shtxps.py`、`tools\fsys.py`、`tools\bytecode.py`
- 反编译（`D:\DSHWorkplace\eboot-re\decompiled\reloc2\decomp\`）：
  `08816264_EVT_Sub_16264.c`（op0x0c 595-713、op0x0d 714-）、`088157f0_EVT_LoadDatFile.c`（42-169）、`08810F48_EVT_Sub_10F48.c`、`08812238_EVT_Sub_12238.c`、`0880b584_TEX_RegistGrpAsset.c`、`0880b3c4_TEX_LoadSHTXPS.c`、`088043f0_FSYS_SafeReadFile.c`、`0880428c_FSYS_ReadFile.c`、`088049e4_FSYS_Init.c`、`088155ac_BtlStagePrg_Sub_155AC.c`、`088156b8_EVT_Sub_156B8.c`、`08859fc0_BtlStagePrg__vfunc_4.c`
- 兄弟文档：`op_spec.md`、`audio_spec.md`（同目录，其他同事）
